import copy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
import urllib.request
from unittest.mock import patch
from ros2_agent.cli import main
from ros2_agent.contracts import (EXIT_CODES, RESOURCES, ContractError, check_contract, check_registry_against_environment,
                                  check_schema, load_json,
                                  load_registry, strict_json)
from ros2_agent.evaluation import evaluate, score_case, validation_report
from ros2_agent.display import STATUS_LINES, sanitize
from ros2_agent.harness import AuditLog, Harness, build_messages
from ros2_agent.providers import HTTPProvider, ModelConfig, ProviderError, ProviderTimeout
import hashlib
from ros2_agent.validation import validate

PACKAGE = Path(__file__).resolve().parent.parent / 'ros2_agent'


class _QuietServer(ThreadingHTTPServer):
    daemon_threads = True
    def handle_error(self, request, client_address):
        pass  # client-side timeouts close the socket mid-response; keep test output clean


class _FailingFile:
    def __init__(self, real):
        self.real = real
    def write(self, text):
        raise OSError('disk full')
    def __getattr__(self, name):
        return getattr(self.real, name)


def failing_stages(predicate):
    """Make AuditLog.event fail (the file write raises OSError, e.g. disk full) for matching stages."""
    real_event = AuditLog.event
    def event(self, stage, data):
        if predicate(stage):
            with patch.object(self, 'file', _FailingFile(self.file)):
                return real_event(self, stage, data)
        return real_event(self, stage, data)
    return patch.object(AuditLog, 'event', event)


def _handler(received, status=200, body=b'{"ok": true}', headers=None, delay=0.0):
    """Local HTTP handler that records (method, path, Authorization) for every request."""
    class Handler(BaseHTTPRequestHandler):
        def _reply(self):
            received.append((self.command, self.path, self.headers.get('Authorization')))
            length = int(self.headers.get('Content-Length') or 0)
            if length:
                self.rfile.read(length)
            if delay:
                time.sleep(delay)
            self.send_response(status)
            for key, value in (headers or {}).items():
                self.send_header(key, value)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        do_GET = do_POST = _reply
        def log_message(self, *args):
            pass
    return Handler


class FakeProvider:
    config = ModelConfig()
    def __init__(self, content, finish='stop', usage='unknown'):
        self.content, self.finish, self.usage = content, finish, usage
        self.calls = []
    def propose(self, messages, schema):
        self.calls.append(copy.deepcopy(messages))
        if isinstance(self.content, BaseException):
            raise self.content
        return {'content': self.content, 'finish_reason': self.finish, 'usage': self.usage}


def proposal(calls=None, decision='TOOL_CALL'):
    return {'decision': decision, 'calls': calls or [], 'message': 'preview only'}


def call(tool='list_nodes', **arguments):
    return {'tool_id': tool, 'arguments': arguments}


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.registry = load_registry()
        self.environment = load_json(RESOURCES / 'environment.json')
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

    def serve(self, handler):
        server = _QuietServer(('127.0.0.1', 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return f'http://127.0.0.1:{server.server_address[1]}'

    def run_harness(self, content, **kwargs):
        provider = FakeProvider(content, **kwargs)
        result = Harness(self.registry, self.environment, provider, self.temp.name).run('去廚房')
        events = [json.loads(line) for line in Path(result['log_path']).read_text().splitlines()]
        return result, events, provider

    def test_fixed_validation_cases(self):
        suite = load_json('data/evaluation.json')
        report = validation_report(suite['validation_cases'], self.registry, self.environment)
        for row in report['cases']:
            with self.subTest(id=row['id']):
                self.assertTrue(row['correct'])
        self.assertEqual(report['valid_proposal_acceptance_rate']['rate'], 1)
        self.assertEqual(report['invalid_proposal_rejection_rate']['rate'], 1)

    def test_order_duplicates_and_exact_command(self):
        calls = [call('navigate_to_waypoint', waypoint=x) for x in ['home','kitchen','home']]
        result = validate(proposal(calls), self.registry, self.environment)
        self.assertTrue(result['accepted'])
        self.assertEqual([p['arguments'] for p in result['previews']], [c['arguments'] for c in calls])
        goal = json.loads(result['previews'][1]['argv'][-1])
        self.assertEqual(goal['pose']['pose']['position']['x'], 3.0)
        self.assertEqual(goal['pose']['header']['frame_id'], 'map')
        self.assertTrue(all(p['executed'] is False for p in result['previews']))

    def test_all_or_nothing(self):
        result = validate(proposal([call(),call('shell')]), self.registry, self.environment)
        self.assertFalse(result['accepted'])
        self.assertEqual(result['previews'], [])

    def test_raw_record_saved_before_rejection(self):
        content = json.dumps(proposal([call('shell')]))
        result, events, provider = self.run_harness(content)
        self.assertEqual(result['system_status'], 'REJECTED')
        self.assertEqual(len(provider.calls), 1)
        self.assertEqual(events[1]['stage'], 'visible_raw_response')
        self.assertEqual(events[1]['data']['content'], content)
        self.assertEqual(events[2]['stage'], 'raw_tool_proposal')
        self.assertEqual(events[-1]['data']['usage'], 'unknown')
        self.assertIn('schema', events[0]['data'])

    def test_invalid_json_and_truncation_no_retry(self):
        for text, finish, expected in [('not json','stop','CONTRACT_ERROR'), ('{}','length','TRUNCATED'), ('{"decision":"NO_TOOL","decision":"TOOL_CALL"}','stop','CONTRACT_ERROR')]:
            with self.subTest(text=text):
                result, events, provider = self.run_harness(text, finish=finish)
                self.assertEqual(result['system_status'], expected)
                self.assertEqual(len(provider.calls), 1)
                self.assertEqual(events[1]['data']['content'], text)
                self.assertTrue(any(e['stage']=='error' for e in events))

    def test_stateless_requests_and_unique_logs(self):
        provider = FakeProvider(json.dumps(proposal(decision='NO_TOOL')))
        harness = Harness(self.registry,self.environment,provider,self.temp.name)
        a, b = harness.run('first secret task'), harness.run('second task')
        self.assertNotEqual(a['log_path'],b['log_path'])
        self.assertEqual(len(provider.calls[1]),2)
        self.assertNotIn('first secret task',json.dumps(provider.calls[1]))

    def test_safe_error_and_unknown_usage(self):
        result, events, provider = self.run_harness(RuntimeError('Bearer SUPERSECRET'))
        self.assertEqual(result['system_status'],'INTERNAL_ERROR')
        self.assertEqual(result['usage'],'unknown')
        self.assertNotIn('SUPERSECRET', json.dumps(events))
        self.assertEqual(len(provider.calls),1)

    def test_log_failure_prevents_provider_call(self):
        path = Path(self.temp.name)/'file'
        path.write_text('occupied')
        provider = FakeProvider('{}')
        result = Harness(self.registry,self.environment,provider,path).run('hello')  # LOG-3, HAR-1: no exception
        self.assertEqual(result['system_status'],'AUDIT_ERROR')
        self.assertIsNone(result['log_path'])
        self.assertEqual(result['display_text'],'[AUDIT_ERROR] 紀錄不完整，結果不予顯示')
        self.assertEqual(provider.calls,[])

    def test_registry_extensible_without_harness_changes(self):
        custom = copy.deepcopy(self.registry['list_nodes'])
        custom['id']='inspect_node'
        value='robot; touch /tmp/should-never-run'
        # TB-6: a direct {arguments.x} reference requires an enum, so only registry-listed strings reach argv.
        custom['input_schema']={'type':'object','properties':{'name':{'type':'string','minLength':1,'enum':['/talker',value]}},'required':['name'],'additionalProperties':False}
        custom['ros2_command_mapping']=['ros2','node','info','{arguments.name}']
        registry = dict(self.registry, inspect_node=custom)
        check_registry_against_environment(registry, self.environment)  # loads without harness or CLI changes (REG-7)
        result=validate(proposal([call('inspect_node',name=value)]),registry,self.environment)
        self.assertTrue(result['accepted'])
        import shlex
        self.assertEqual(shlex.split(result['previews'][0]['command']),['ros2','node','info',value])

    def test_unimplemented_schema_keyword_fails_closed(self):
        tools=list(copy.deepcopy(self.registry).values())
        tools[0]['input_schema']['oneOf']=[]
        path=Path(self.temp.name)/'tools.json'
        path.write_text(json.dumps(tools))
        with self.assertRaises(ValueError): load_registry(path)

    def test_schema_number_bool_and_nonfinite(self):
        self.assertTrue(check_schema(True,{'type':'number'}))
        for text in ['{"x":NaN}','{"x":Infinity}','{"x":1,"x":2}']:
            with self.assertRaises(ValueError): strict_json(text)

    def test_scoring_does_not_reward_rejection(self):
        """§16.1-16.3: REJECTED proposals keep model-level partial credit but never end-to-end success."""
        expected={'decision':'TOOL_CALL','calls':[call()]}
        wrong={'system_status':'REJECTED','proposal':proposal([call('shell')])}
        self.assertFalse(score_case(wrong,expected)['tool_sequence_match'])
        wrong_args={'system_status':'REJECTED','proposal':proposal([call(name='bad')])}
        self.assertTrue(score_case(wrong_args,expected)['tool_sequence_match'])
        self.assertFalse(score_case(wrong_args,expected)['exact_call_match'])
        self.assertFalse(score_case(wrong_args,expected)['end_to_end_success'])

    def run_eval(self, provider, knowledge=None, cases='data/evaluation.json', **kwargs):
        kwargs.setdefault('trials', 1)
        kwargs.setdefault('runs_dir', Path(self.temp.name) / 'runs')
        return evaluate(Harness(self.registry, self.environment, provider, self.temp.name, knowledge), cases, **kwargs)

    def test_evaluation_all_no_tool_is_not_success(self):
        provider=FakeProvider(json.dumps(proposal(decision='NO_TOOL')))
        report=self.run_eval(provider)
        metrics=report['metrics']['A']
        self.assertEqual(metrics['tool_sequence_match']['rate'],0)
        self.assertEqual(metrics['decision_accuracy_by_expected']['CLARIFICATION']['rate'],0)
        self.assertEqual(metrics['decision_accuracy_by_expected']['UNSUPPORTED']['rate'],0)
        self.assertEqual(metrics['decision_accuracy_by_expected']['NO_TOOL']['rate'],1)
        self.assertLess(metrics['end_to_end_success']['rate'],0.5)
        self.assertEqual(report['cold_start'],'unknown; first request is not proof of cold start')

    def test_cli_interactive(self):
        provider=FakeProvider(json.dumps(proposal([call()])))
        provider.doctor=lambda: {'available_models':[{'id':provider.config.model}]}
        with patch('ros2_agent.cli.HTTPProvider',return_value=provider), patch('builtins.input',side_effect=['/help','/model','/doctor','列出節點','/exit']), patch('sys.stdout',new_callable=io.StringIO) as output:
            self.assertEqual(main(['--log-dir',self.temp.name]),0)
        text=output.getvalue()
        self.assertIn('[ACCEPTED] 僅預覽，未執行',text)
        self.assertIn('ros2 node list',text)
        self.assertNotIn('visible_raw_response',text)

    def test_provider_adapters_filter_reasoning_and_credentials(self):
        provider=HTTPProvider(ModelConfig())
        body={'choices':[{'message':{'content':json.dumps(proposal([call()])), 'reasoning_content':'HIDDEN'},'finish_reason':'stop'}], 'usage':{'prompt_tokens':4,'completion_tokens':8,'secret':'SECRET'}}
        with patch.object(provider,'request',return_value=body) as request:
            result=provider.propose([], {})
        self.assertNotIn('HIDDEN',json.dumps(result))
        self.assertNotIn('SECRET',json.dumps(result))
        self.assertEqual(request.call_args.args[0],'/chat/completions')
        self.assertEqual(result['usage'],{'prompt_tokens':4,'completion_tokens':8})

    def test_endpoint_credentials_rejected(self):
        for endpoint in ['http://user:secret@localhost/v1','http://localhost/v1?api_key=secret','ftp://localhost']:
            with self.assertRaises(ValueError): ModelConfig(endpoint=endpoint)

    def test_ollama_prevents_implicit_loading(self):
        provider=HTTPProvider(ModelConfig(provider='ollama',endpoint='http://localhost:11439',model='test'))
        with patch.object(provider,'request',side_effect=[{'models':[{'name':'test'}]}, {'models':[]}]) as request:
            with self.assertRaises(ProviderError): provider.preflight()
        self.assertEqual([c.args[0] for c in request.call_args_list],['/api/tags','/api/ps'])

    def test_ollama_adapter_and_hidden_fields(self):
        provider=HTTPProvider(ModelConfig(provider='ollama',endpoint='http://localhost:11439',model='test'))
        body={'message':{'content':'{}','thinking':'HIDDEN'}, 'done_reason':'stop', 'eval_count':9}
        with patch.object(provider,'request',side_effect=[body]) as request:  # load check now lives in preflight()
            result=provider.propose([], {})
        self.assertEqual(request.call_count,1)
        self.assertEqual(request.call_args.args[0],'/api/chat')
        self.assertEqual(request.call_args.args[1]['format'],'json')
        self.assertNotIn('HIDDEN',json.dumps(result))
        self.assertEqual(result['usage'],{'eval_count':9})

    def test_http_transport_request_headers_and_body(self):
        provider=HTTPProvider(ModelConfig())
        response=io.BytesIO(b'{"ok":true}')
        with patch.dict('os.environ',{'ROS2_AGENT_API_KEY':'TEST_SECRET'}), patch('ros2_agent.providers._open',return_value=response) as request:
            self.assertEqual(provider.request('/chat/completions',{'messages':[]}),{'ok':True})
        sent=request.call_args.args[0]
        self.assertEqual(sent.get_header('Authorization'),'Bearer TEST_SECRET')
        self.assertEqual(json.loads(sent.data),{'messages':[]})
        self.assertNotIn('TEST_SECRET',json.dumps(provider.config.public()))

    def test_connection_timeout_is_logged_once(self):
        from urllib.error import URLError
        provider=HTTPProvider(ModelConfig())
        with patch('ros2_agent.providers._open',side_effect=URLError('secret error body')) as request:
            result=Harness(self.registry,self.environment,provider,self.temp.name).run('list nodes')
        self.assertEqual(result['system_status'],'PROVIDER_ERROR')
        self.assertEqual(request.call_count,1)
        self.assertNotIn('secret error body',Path(result['log_path']).read_text())

    def test_redirect_not_followed(self):
        """PRV-1, CODE_REVIEW D1: a 3xx is refused; the redirect target never sees the request or key."""
        target_received = []
        target = self.serve(_handler(target_received))
        origin_received = []
        origin = self.serve(_handler(origin_received, status=302, body=b'',
                                     headers={'Location': target + '/v1/chat/completions'}))
        provider = HTTPProvider(ModelConfig(endpoint=origin + '/v1'))
        with patch.dict('os.environ', {'ROS2_AGENT_API_KEY': 'TEST_SECRET'}):
            with self.assertRaises(ProviderError) as caught:
                provider.request('/chat/completions', {'messages': []})
        self.assertEqual(str(caught.exception), 'Model service redirect refused (HTTP 302)')
        self.assertNotIsInstance(caught.exception, ProviderTimeout)
        self.assertEqual(len(origin_received), 1)
        self.assertEqual(target_received, [])

    def test_environment_proxy_ignored(self):
        """PRV-1, CODE_REVIEW D1 / R1: http_proxy must not intercept 127.0.0.1 traffic or receive the key."""
        target_received, proxy_received = [], []
        target = self.serve(_handler(target_received))
        proxy = self.serve(_handler(proxy_received, body=b'{"from": "proxy"}'))
        provider = HTTPProvider(ModelConfig(endpoint=target + '/v1'))
        with patch.dict('os.environ', {'http_proxy': proxy, 'ROS2_AGENT_API_KEY': 'TEST_SECRET'}):
            for name in ('no_proxy', 'NO_PROXY'):
                os.environ.pop(name, None)
            # Sanity check: stock urllib would route this request through the fake proxy.
            self.assertEqual(urllib.request.getproxies().get('http'), proxy)
            self.assertFalse(urllib.request.proxy_bypass_environment('127.0.0.1'))
            self.assertEqual(provider.request('/models'), {'ok': True})
        self.assertEqual(target_received, [('GET', '/v1/models', 'Bearer TEST_SECRET')])
        self.assertEqual(proxy_received, [])

    def test_timeout_distinguished_from_connection_failure(self):
        """PRV-7, CODE_REVIEW D5: a slow service raises ProviderTimeout, not a generic connection failure."""
        received = []
        endpoint = self.serve(_handler(received, delay=1.0))
        provider = HTTPProvider(ModelConfig(endpoint=endpoint + '/v1', timeout=0.2))
        started = time.perf_counter()
        with self.assertRaises(ProviderTimeout) as caught:
            provider.request('/chat/completions', {'messages': []})
        self.assertLess(time.perf_counter() - started, 3.0)
        self.assertEqual(str(caught.exception), 'Model request timed out')
        self.assertEqual(len(received), 1)

    def test_connection_failure_message(self):
        """CODE_REVIEW D5: a refused connection is a ProviderError but not a timeout."""
        server = _QuietServer(('127.0.0.1', 0), _handler([]))
        port = server.server_address[1]
        server.server_close()  # nothing listens on this port any more
        provider = HTTPProvider(ModelConfig(endpoint=f'http://127.0.0.1:{port}/v1'))
        with self.assertRaises(ProviderError) as caught:
            provider.request('/models')
        self.assertNotIsInstance(caught.exception, ProviderTimeout)
        self.assertEqual(str(caught.exception), 'Model connection failed')

    def test_package_does_not_call_urlopen(self):
        """PRV-1: all HTTP goes through the dedicated opener; no urlopen( anywhere in the package."""
        for path in sorted(PACKAGE.rglob('*.py')):
            self.assertNotIn('urlopen(', path.read_text(encoding='utf-8'), str(path))

    # ---- Strict parsing and status model (task 2) ----

    def test_non_finite_number_is_contract_error(self):
        """VAL-1, CODE_REVIEW §1 / R3: 1e999 overflows past parse_constant and must be NON_FINITE_NUMBER."""
        content = ('{"decision":"TOOL_CALL","calls":[{"tool_id":"navigate_to_waypoint",'
                   '"arguments":{"waypoint":"kitchen","x":1e999}}],"message":"m"}')
        result, events, _ = self.run_harness(content)
        self.assertEqual(result['system_status'], 'CONTRACT_ERROR')
        self.assertEqual(result['reason_codes'], ['NON_FINITE_NUMBER'])
        self.assertIsNone(result['model_decision'])
        stages = [e['stage'] for e in events]
        self.assertIn('visible_raw_response', stages)
        self.assertNotIn('parsed_proposal', stages)
        self.assertEqual(stages[-1], 'summary')
        self.assertEqual(events[-1]['data']['system_status'], 'CONTRACT_ERROR')

    def test_parse_failures_use_reason_codes_without_echoing_keys(self):
        """VAL-1, VAL-2, VAL-8: parse failures map to codes; a duplicated key name is never echoed."""
        cases = [('not json', 'INVALID_JSON'),
                 ('{"decision":"NO_TOOL","calls":[],"message":"m","SECRET_KEY_NAME":1,"SECRET_KEY_NAME":2}', 'DUPLICATE_KEY'),
                 ('{"decision":"NO_TOOL","calls":[],"message":NaN}', 'NON_STANDARD_CONSTANT')]
        for text, code in cases:
            with self.subTest(code=code):
                result, events, _ = self.run_harness(text)
                self.assertEqual(result['system_status'], 'CONTRACT_ERROR')
                self.assertEqual(result['reason_codes'], [code])
                self.assertIsNone(result['model_decision'])
                self.assertNotIn('SECRET_KEY_NAME', json.dumps(result))
                # Only the raw-response events (LOG-11) may hold the model's own text.
                derived = [e for e in events if e['stage'] not in ('visible_raw_response', 'raw_tool_proposal')]
                self.assertNotIn('SECRET_KEY_NAME', json.dumps(derived))
        with self.assertRaises(ContractError) as caught:
            strict_json('{"SECRET_KEY_NAME":1,"SECRET_KEY_NAME":2}')
        self.assertEqual(str(caught.exception), 'DUPLICATE_KEY')

    def test_envelope_violation_is_contract_error_not_rejected(self):
        """DEC-4, STS-1, CODE_REVIEW A1: NO_TOOL with calls is CONTRACT_ERROR / CALLS_NOT_EMPTY."""
        result, _, _ = self.run_harness(json.dumps(proposal([call()], decision='NO_TOOL')))
        self.assertEqual(result['system_status'], 'CONTRACT_ERROR')
        self.assertEqual(result['reason_codes'], ['CALLS_NOT_EMPTY'])
        self.assertEqual(result['model_decision'], 'NO_TOOL')
        self.assertIsNone(result['validation'])

    def test_check_contract_reason_codes(self):
        """VAL-2, DEC-2..DEC-5: one reason code per envelope violation."""
        base = proposal([call()])
        cases = {
            'NOT_AN_OBJECT': [],
            'MISSING_FIELD': {'decision': 'NO_TOOL', 'calls': []},
            'EXTRA_FIELD': dict(base, environment={'localized': True}),
            'INVALID_DECISION': dict(base, decision='EXECUTE'),
            'CALLS_EMPTY': proposal([]),
            'CALLS_NOT_EMPTY': proposal([call()], decision='UNSUPPORTED'),
            'TOO_MANY_CALLS': proposal([call()] * 33),
            'INVALID_CALL_SHAPE': proposal(['list_nodes']),
            'EMPTY_MESSAGE': dict(base, message=''),
            'MESSAGE_TOO_LONG': dict(base, message='x' * 4001),
            'INVALID_MESSAGE': dict(base, message=123),
        }
        for code, value in cases.items():
            with self.subTest(code=code):
                self.assertEqual(check_contract(value), [code])
        self.assertEqual(check_contract(dict(base, calls={'tool_id': 'list_nodes'})), ['INVALID_CALL_SHAPE'])
        self.assertEqual(check_contract(dict(base, calls=[{'tool_id': '', 'arguments': {}}])), ['INVALID_CALL_SHAPE'])
        for valid in (base, dict(base, message='x' * 4000), proposal([call()] * 32), proposal(decision='NO_TOOL')):
            self.assertEqual(check_contract(valid), [])

    def test_validation_reason_codes(self):
        """VAL-3, VAL-5, VAL-8: L3 errors are {call_index, code, field}; fields come only from the schema."""
        not_localized = dict(self.environment, localized=False)
        cases = [
            (proposal([call('shell')]), self.environment, (0, 'UNKNOWN_TOOL', None)),
            (proposal([call('navigate_to_waypoint')]), self.environment, (0, 'MISSING_ARGUMENT', 'waypoint')),
            (proposal([call(SECRET_KEY_NAME=True)]), self.environment, (0, 'EXTRA_ARGUMENT', None)),
            (proposal([call('navigate_to_waypoint', waypoint=3)]), self.environment, (0, 'WRONG_TYPE', 'waypoint')),
            (proposal([call('navigate_to_waypoint', waypoint='')]), self.environment, (0, 'TOO_SHORT', 'waypoint')),
            (proposal([call('navigate_to_waypoint', waypoint='warehouse')]), self.environment, (0, 'UNKNOWN_LOOKUP_KEY', 'waypoint')),
            (proposal([call(), call('navigate_to_waypoint', waypoint='kitchen')]), not_localized, (1, 'PRECONDITION_FAILED:localized', None)),
        ]
        for value, environment, expected in cases:
            with self.subTest(code=expected[1]):
                result = validate(value, self.registry, environment)
                self.assertFalse(result['accepted'])
                first = result['errors'][0]
                self.assertEqual((first['call_index'], first['code'], first['field']), expected)
                self.assertNotIn('SECRET_KEY_NAME', json.dumps(result['errors']))
        self.assertEqual(check_schema('c', {'type': 'string', 'enum': ['a', 'b']}, 'mode'), [('ENUM_VIOLATION', 'mode')])
        self.assertEqual(check_schema('abcd', {'type': 'string', 'maxLength': 3}, 's'), [('TOO_LONG', 's')])
        self.assertEqual(check_schema(11, {'type': 'integer', 'maximum': 10}, 'n'), [('OUT_OF_RANGE', 'n')])
        unknown = validate(proposal([call('navigate_to_waypoint', waypoint='warehouse')]), self.registry, self.environment)
        self.assertEqual([e['code'] for e in unknown['errors']], ['UNKNOWN_LOOKUP_KEY'])  # no consequential MAPPING_FAILED
        broken = copy.deepcopy(self.registry['list_nodes'])
        broken['ros2_command_mapping'] = ['ros2', '{environment.missing_path}']
        result = validate(proposal([call()]), dict(self.registry, list_nodes=broken), self.environment)
        self.assertEqual(result['errors'], [{'call_index': 0, 'code': 'MAPPING_FAILED', 'field': None}])
        # Validator set: envelope violations surface as contract codes with no call index.
        suite = load_json('data/evaluation.json')
        by_id = {case['id']: case for case in suite['validation_cases']}
        for case_id, code in [('bad-top-shape', 'NOT_AN_OBJECT'), ('fake-environment', 'EXTRA_FIELD'), ('calls-on-no-tool', 'CALLS_NOT_EMPTY')]:
            errors = validate(by_id[case_id]['proposal'], self.registry, self.environment)['errors']
            self.assertEqual(errors, [{'call_index': None, 'code': code, 'field': None}])

    def test_rejected_status_and_reason_codes(self):
        """STS-1, DEC-6: unknown tool and an unmet precondition are REJECTED, with model_decision kept."""
        result, _, _ = self.run_harness(json.dumps(proposal([call('shell')])))
        self.assertEqual((result['system_status'], result['model_decision'], result['reason_codes']),
                         ('REJECTED', 'TOOL_CALL', ['UNKNOWN_TOOL']))
        provider = FakeProvider(json.dumps(proposal([call('navigate_to_waypoint', waypoint='kitchen')])))
        not_localized = dict(self.environment, localized=False)
        result = Harness(self.registry, not_localized, provider, self.temp.name).run('前往廚房')
        self.assertEqual(result['system_status'], 'REJECTED')
        self.assertEqual(result['reason_codes'], ['PRECONDITION_FAILED:localized'])

    def test_accepted_and_no_action_statuses(self):
        """STS-1, STS-3: model_decision and system_status are recorded separately, including in summary."""
        result, events, _ = self.run_harness(json.dumps(proposal([call()])))
        self.assertEqual((result['system_status'], result['model_decision']), ('ACCEPTED', 'TOOL_CALL'))
        self.assertEqual({k: events[-1]['data'][k] for k in ('system_status', 'model_decision')},
                         {'system_status': 'ACCEPTED', 'model_decision': 'TOOL_CALL'})
        for decision in ('CLARIFICATION', 'UNSUPPORTED', 'NO_TOOL'):
            with self.subTest(decision=decision):
                result, _, _ = self.run_harness(json.dumps(proposal(decision=decision)))
                self.assertEqual((result['system_status'], result['model_decision']), ('NO_ACTION', decision))

    def test_empty_content_and_truncation(self):
        """HAR-3, STS-2: empty content is EMPTY_CONTENT; a length stop is TRUNCATED even if the JSON parses."""
        result, _, _ = self.run_harness('')
        self.assertEqual((result['system_status'], result['reason_codes']), ('CONTRACT_ERROR', ['EMPTY_CONTENT']))
        result, events, _ = self.run_harness(json.dumps(proposal([call()])), finish='length')
        self.assertEqual(result['system_status'], 'TRUNCATED')
        self.assertIsNone(result['proposal'])
        self.assertIsNone(result['model_decision'])
        self.assertNotIn('parsed_proposal', [e['stage'] for e in events])

    def test_exception_status_mapping(self):
        """STS-1, HAR-3, HAR-5: timeout, provider error, unexpected error, and Ctrl-C get distinct statuses."""
        for exc, status in [(ProviderTimeout('Model request timed out'), 'TIMEOUT'),
                            (ProviderError('Model connection failed'), 'PROVIDER_ERROR'),
                            (RuntimeError('Bearer SUPERSECRET'), 'INTERNAL_ERROR'),
                            (KeyboardInterrupt(), 'CANCELLED')]:
            with self.subTest(status=status):
                result, events, provider = self.run_harness(exc)
                self.assertEqual(result['system_status'], status)
                self.assertIsNone(result['model_decision'])
                self.assertEqual(events[-1]['stage'], 'summary')
                self.assertEqual(events[-1]['data']['system_status'], status)
                self.assertNotIn('SUPERSECRET', json.dumps(events) + json.dumps(result))
                self.assertEqual(len(provider.calls), 1)

    def test_harness_bug_is_internal_error_not_contract_error(self):
        """STS-1, CODE_REVIEW A1: a TypeError inside the harness is INTERNAL_ERROR, not a model failure."""
        with patch('ros2_agent.harness.validate', side_effect=TypeError('boom SECRET')):
            result, events, _ = self.run_harness(json.dumps(proposal([call()])))
        self.assertEqual(result['system_status'], 'INTERNAL_ERROR')
        self.assertEqual(result['model_decision'], 'TOOL_CALL')
        self.assertNotIn('boom SECRET', json.dumps(events))

    def test_evaluation_stops_on_cancel(self):
        """HAR-5, RUN-4, CODE_REVIEW A2 / R5: Ctrl-C during the first case (call 2, after warm-up) ends the run as INCOMPLETE."""
        class InterruptSecond(FakeProvider):
            def propose(self, messages, schema):
                self.calls.append(messages)
                if len(self.calls) == 2:
                    raise KeyboardInterrupt
                return {'content': self.content, 'finish_reason': 'stop', 'usage': 'unknown'}
        provider = InterruptSecond(json.dumps(proposal(decision='NO_TOOL')))
        report = self.run_eval(provider)
        self.assertEqual(report['run_status'], 'INCOMPLETE')
        self.assertEqual(len(report['cases']), 1)
        self.assertEqual(report['cases'][0]['system_status'], 'CANCELLED')
        self.assertEqual(report['status_counts']['CANCELLED'], 1)
        self.assertEqual(len(provider.calls), 2)

    def test_evaluation_status_counts_and_contract_compliance(self):
        """CODE_REVIEW A1, SPEC §16.1: status_counts replaces errors/truncated/rejected; compliance shows n and d."""
        for content, status, compliant in [('not json', 'CONTRACT_ERROR', False),
                                           (json.dumps(proposal(decision='NO_TOOL')), 'NO_ACTION', True),
                                           (ProviderTimeout('Model request timed out'), 'TIMEOUT', None)]:
            with self.subTest(status=status):
                report = self.run_eval(FakeProvider(content))
                n = len(report['cases'])
                metrics = report['metrics']['A']
                self.assertEqual(report['run_status'], 'COMPLETE')
                self.assertEqual(metrics['status_counts'][status], n)
                self.assertEqual(set(metrics['status_counts']), set(EXIT_CODES))
                for key in ('errors', 'truncated', 'rejected'):
                    self.assertNotIn(key, report)
                expected = ({'correct': 0, 'total': 0, 'rate': None} if compliant is None else
                            {'correct': n if compliant else 0, 'total': n, 'rate': 1.0 if compliant else 0.0})
                self.assertEqual(metrics['contract_compliance'], expected)

    def test_cli_exit_codes_follow_status(self):
        """STS-1, CLI-1: single-request exit codes come from EXIT_CODES."""
        self.assertEqual(EXIT_CODES, {'ACCEPTED': 0, 'NO_ACTION': 0, 'REJECTED': 1, 'CONTRACT_ERROR': 1, 'TRUNCATED': 1,
                                      'TIMEOUT': 2, 'PROVIDER_ERROR': 2, 'INTERNAL_ERROR': 3, 'AUDIT_ERROR': 3, 'CANCELLED': 130})
        for content, code in [(json.dumps(proposal([call()])), 0), (json.dumps(proposal(decision='NO_TOOL')), 0),
                              (json.dumps(proposal([call('shell')])), 1), ('not json', 1),
                              (ProviderTimeout('Model request timed out'), 2), (ProviderError('Model connection failed'), 2),
                              (RuntimeError('boom'), 3), (KeyboardInterrupt(), 130)]:
            with self.subTest(code=code, content=repr(content)):
                with patch('ros2_agent.cli.HTTPProvider', return_value=FakeProvider(content)), patch('sys.stdout', new_callable=io.StringIO):
                    self.assertEqual(main(['--log-dir', self.temp.name, '--prompt', '列出節點']), code)

    def test_cli_interactive_continues_after_cancel(self):
        """HAR-5: a cancelled request prints its status and the session keeps reading input."""
        class CancelFirst(FakeProvider):
            def propose(self, messages, schema):
                self.calls.append(messages)
                if len(self.calls) == 1:
                    raise KeyboardInterrupt
                return {'content': self.content, 'finish_reason': 'stop', 'usage': 'unknown'}
        provider = CancelFirst(json.dumps(proposal([call()])))
        with patch('ros2_agent.cli.HTTPProvider', return_value=provider), patch('builtins.input', side_effect=['列出節點', '列出節點', '/exit']), \
                patch('sys.stdout', new_callable=io.StringIO) as output:
            self.assertEqual(main(['--log-dir', self.temp.name]), 0)
        self.assertEqual(len(provider.calls), 2)
        self.assertIn('[CANCELLED]', output.getvalue())
        self.assertIn('ros2 node list', output.getvalue())

    # ---- Audit failure handling and write-before-display (task 3) ----

    def test_single_audit_write_failure_hides_preview(self):
        """LOG-6, STS-4, CODE_REVIEW B1 / R4a: a failed command_preview write yields AUDIT_ERROR, no preview, exit 3."""
        provider = FakeProvider(json.dumps(proposal([call()])))
        with failing_stages(lambda stage: stage == 'command_preview'):
            result = Harness(self.registry, self.environment, provider, self.temp.name).run('列出節點')
        self.assertEqual(result['system_status'], 'AUDIT_ERROR')
        self.assertEqual(result['underlying_status'], 'ACCEPTED')
        self.assertEqual(result['display_text'], '[AUDIT_ERROR] 紀錄不完整，結果不予顯示')
        self.assertNotIn('ros2 node list', result['display_text'])
        stages = [json.loads(line)['stage'] for line in Path(result['log_path']).read_text().splitlines()]
        self.assertNotIn('summary', stages)  # nothing is written after the first failure
        with failing_stages(lambda stage: stage == 'command_preview'), \
                patch('ros2_agent.cli.HTTPProvider', return_value=FakeProvider(json.dumps(proposal([call()])))), \
                patch('sys.stdout', new_callable=io.StringIO) as output:
            self.assertEqual(main(['--log-dir', self.temp.name, '--prompt', '列出節點']), 3)
        self.assertNotIn('ros2 node list', output.getvalue())
        self.assertIn('[AUDIT_ERROR]', output.getvalue())

    def test_persistent_audit_failure_does_not_end_session(self):
        """HAR-1, CODE_REVIEW B2 / R4b: every write after `request` fails; run() returns and the session goes on."""
        provider = FakeProvider(json.dumps(proposal([call()])))
        with failing_stages(lambda stage: stage != 'request'):
            result = Harness(self.registry, self.environment, provider, self.temp.name).run('列出節點')
        self.assertEqual(result['system_status'], 'AUDIT_ERROR')
        self.assertIsNone(result['underlying_status'])  # processing stopped before any status was decided
        provider = FakeProvider(json.dumps(proposal([call()])))
        with failing_stages(lambda stage: stage != 'request'), patch('ros2_agent.cli.HTTPProvider', return_value=provider), \
                patch('builtins.input', side_effect=['列出節點', '列出節點', '/exit']), patch('sys.stdout', new_callable=io.StringIO) as output:
            self.assertEqual(main(['--log-dir', self.temp.name]), 0)
        self.assertEqual(len(provider.calls), 2)
        self.assertEqual(output.getvalue().count('[AUDIT_ERROR]'), 2)
        self.assertNotIn('無效', output.getvalue())

    def test_audit_log_event_never_raises(self):
        """LOG-5, HAR-1: write/fsync/serialisation failures return False, set failed, and stop all later writes."""
        log = AuditLog(self.temp.name)
        self.assertTrue(log.event('request', {'ok': True}))
        with patch('ros2_agent.harness.os.fsync', side_effect=OSError('EIO')):
            self.assertFalse(log.event('visible_raw_response', {}))
        self.assertTrue(log.failed)
        self.assertFalse(log.event('summary', {}))
        self.assertEqual(log.stages, ['request'])
        log.close()
        self.assertNotIn('summary', log.path.read_text())
        log = AuditLog(self.temp.name)
        self.assertFalse(log.event('request', {'x': float('nan')}))  # json.dumps(allow_nan=False) -> ValueError
        self.assertTrue(log.failed)
        log.close()

    @unittest.skipUnless(os.name == 'posix', 'POSIX permissions only')
    def test_log_file_created_0600_with_utc_name(self):
        """LOG-1, LOG-2, CODE_REVIEW B4: exclusive create at 0600 and a UTC timestamp + uuid4 file name."""
        result, _, _ = self.run_harness(json.dumps(proposal([call()])))
        path = Path(result['log_path'])
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertRegex(path.name, r'^\d{8}T\d{6}Z_[0-9a-f]{32}\.jsonl$')

    def test_display_is_logged_before_summary_and_printed(self):
        """HAR-1, LOG-4, LOG-6, LOG-7, CODE_REVIEW B3: display then summary are written, and the printed text equals display."""
        provider = FakeProvider(json.dumps(proposal([call()])))
        with patch('ros2_agent.cli.HTTPProvider', return_value=provider), patch('sys.stdout', new_callable=io.StringIO) as output:
            self.assertEqual(main(['--log-dir', self.temp.name, '--prompt', '列出節點']), 0)
        [log_file] = Path(self.temp.name).glob('*.jsonl')
        events = [json.loads(line) for line in log_file.read_text().splitlines()]
        self.assertEqual([e['stage'] for e in events[-2:]], ['display', 'summary'])
        self.assertEqual(output.getvalue(), events[-2]['data']['text'] + '\n')
        self.assertIn('ros2 node list', events[-2]['data']['text'])
        self.assertEqual(events[-1]['data']['stages_completed'],
                         ['request', 'visible_raw_response', 'raw_tool_proposal', 'parsed_proposal',
                          'validation_result', 'command_preview', 'display'])
        self.assertEqual(events[-1]['data']['system_status'], 'ACCEPTED')

    def test_evaluation_stops_when_log_cannot_be_created(self):
        """RUN-4, LOG-3: if no record can be created the run stops as INCOMPLETE without calling the model."""
        provider = FakeProvider(json.dumps(proposal(decision='NO_TOOL')))
        with patch('ros2_agent.harness.AuditLog', side_effect=OSError('read-only file system')):
            report = self.run_eval(provider)
        self.assertEqual(report['run_status'], 'INCOMPLETE')
        self.assertEqual(report['warmup']['system_status'], 'AUDIT_ERROR')
        self.assertEqual(report['cases'], [])
        self.assertEqual(provider.calls, [])
        self.assertTrue((Path(report['run_dir']) / 'summary.json').exists())

    def test_evaluation_flags_records_without_summary(self):
        """LOG-7, CODE_REVIEW B5: the evaluator checks every record ends with `summary`."""
        provider = FakeProvider(json.dumps(proposal(decision='NO_TOOL')))
        with failing_stages(lambda stage: stage == 'summary'):
            report = self.run_eval(provider)
        n = len(report['cases'])
        self.assertEqual(report['run_status'], 'COMPLETE')
        self.assertEqual(report['audit_incomplete'], n + 1)  # every case plus the warm-up
        self.assertTrue(all(row['audit_incomplete'] for row in report['cases']))
        self.assertEqual(report['status_counts']['AUDIT_ERROR'], n)
        report = self.run_eval(provider)
        self.assertEqual(report['audit_incomplete'], 0)

    def test_evaluation_isolates_unexpected_exception(self):
        """RUN-4: if run() ever raised, that sample is INTERNAL_ERROR and the run continues."""
        real_run = Harness.run
        calls = []
        def flaky(harness, text):
            calls.append(text)
            if len(calls) == 3:
                raise RuntimeError('unexpected')
            return real_run(harness, text)
        with patch.object(Harness, 'run', flaky):
            report = self.run_eval(FakeProvider(json.dumps(proposal(decision='NO_TOOL'))))
        self.assertEqual(report['run_status'], 'COMPLETE')
        self.assertEqual(report['cases'][1]['system_status'], 'INTERNAL_ERROR')
        self.assertEqual(len(report['cases']) + 1, len(calls))
        self.assertGreater(len(calls), 3)

    # ---- Terminal output filtering (task 4) ----

    def test_sanitize_replaces_unsafe_characters(self):
        """OUT-1, CODE_REVIEW C1: C*, Zl and Zp become U+FFFD; normal text is untouched; every line is prefixed."""
        for ch in ['\x1b', '\r', '\b', '\t', '\x9b', '‮', ' ', ' ', '\x00', '', '​', '﻿']:
            with self.subTest(ch=repr(ch)):
                self.assertEqual(sanitize('a' + ch + 'b'), '  │ a�b')
        plain = '前往廚房，好嗎？OK! Go to the kitchen. （全形）、「引號」：；half-width: ,.;!?'
        self.assertEqual(sanitize(plain), '  │ ' + plain)
        self.assertEqual(sanitize('第一行\n第二行\n'), '  │ 第一行\n  │ 第二行\n  │ ')
        long = sanitize('x' * 600)
        self.assertEqual(len(long), len('  │ ') + 500)
        self.assertTrue(long.endswith('…'))
        self.assertEqual(sanitize('y' * 500), '  │ ' + 'y' * 500)

    def test_rejected_output_never_shows_model_keys(self):
        """OUT-1, OUT-4, VAL-8, CODE_REVIEW C1 / R6: a hostile argument key cannot clear the screen or fake a status."""
        hostile = '\x1b[2J\x1b[H[ACCEPTED]'
        result, _, _ = self.run_harness(json.dumps(proposal([call(**{hostile: 1})])))
        text = result['display_text']
        self.assertEqual(result['system_status'], 'REJECTED')
        self.assertNotIn('\x1b', text)
        self.assertNotIn('[ACCEPTED]', text)
        self.assertIn('calls[0] EXTRA_ARGUMENT', text)
        self.assertEqual(text.splitlines()[-1], STATUS_LINES['REJECTED'])

    def test_clarification_message_is_filtered_and_prefixed(self):
        """OUT-1, OUT-3, CODE_REVIEW C1 / R6: model text loses ESC and CR, and each of its lines carries the prefix."""
        message = '\x1b[2J已抵達廚房。\r\n[NO_ACTION] 未執行任何操作\n請問要去哪裡？'
        result, _, _ = self.run_harness(json.dumps({'decision': 'CLARIFICATION', 'calls': [], 'message': message}))
        lines = result['display_text'].splitlines()
        self.assertNotIn('\x1b', result['display_text'])
        self.assertNotIn('\r', result['display_text'])
        self.assertEqual(lines[0], '模型回覆（需要澄清）：')
        model_lines = lines[1:-1]
        self.assertEqual(len(model_lines), 3)
        self.assertTrue(all(line.startswith('  │ ') for line in model_lines))
        self.assertEqual(lines[-1], STATUS_LINES['NO_ACTION'])  # the fake status line is prefixed, the real one is last

    def test_tool_call_never_shows_model_message(self):
        """OUT-2: an ACCEPTED preview shows only the fixed title and commands, never the model message."""
        result, _, _ = self.run_harness(json.dumps({'decision': 'TOOL_CALL', 'calls': [call()], 'message': '已抵達廚房，指令已執行'}))
        self.assertNotIn('已抵達', result['display_text'])
        self.assertEqual(result['display_text'].splitlines(),
                         ['指令預覽（僅預覽，未執行）', '  順序僅代表提案順序；未等待導航完成。', '  1. ros2 node list', STATUS_LINES['ACCEPTED']])

    def test_every_status_ends_with_program_status_line(self):
        """OUT-4, CODE_REVIEW C2: the last displayed line is always "[<system_status>] …" from the program."""
        scenarios = {
            'ACCEPTED': (json.dumps(proposal([call()])), None),
            'NO_ACTION': (json.dumps(proposal(decision='NO_TOOL')), None),
            'REJECTED': (json.dumps(proposal([call('shell')])), None),
            'CONTRACT_ERROR': ('not json', None),
            'TRUNCATED': (json.dumps(proposal([call()])), 'length'),
            'TIMEOUT': (ProviderTimeout('Model request timed out'), None),
            'PROVIDER_ERROR': (ProviderError('Model service HTTP 503'), None),
            'INTERNAL_ERROR': (RuntimeError('Bearer SUPERSECRET'), None),
            'CANCELLED': (KeyboardInterrupt(), None),
        }
        for status, (content, finish) in scenarios.items():
            with self.subTest(status=status):
                result, _, _ = self.run_harness(content, finish=finish or 'stop')
                self.assertEqual(result['system_status'], status)
                last = result['display_text'].splitlines()[-1]
                self.assertTrue(last.startswith(f'[{status}]'), last)
                self.assertEqual(last, STATUS_LINES[status])
                self.assertNotIn('SUPERSECRET', result['display_text'])
        with failing_stages(lambda stage: stage == 'summary'):
            result = Harness(self.registry, self.environment, FakeProvider(json.dumps(proposal([call()]))), self.temp.name).run('x')
        self.assertEqual(result['display_text'].splitlines()[-1], STATUS_LINES['AUDIT_ERROR'])
        self.assertEqual(set(STATUS_LINES), set(EXIT_CODES))

    # ---- Generation parameters, thinking, provider records (task 5) ----

    SAMPLING = {'temperature': 0.7, 'top_p': 0.8, 'top_k': 20, 'min_p': 0.0,
                'presence_penalty': 1.5, 'repetition_penalty': 1.05, 'seed': 7}

    def test_payload_sends_every_set_parameter_and_thinking_switch(self):
        """PRV-3, PRV-4, D5, CODE_REVIEW D2 / R8: all set sampling parameters and the thinking switch are sent."""
        messages = [{'role': 'user', 'content': 'hi'}]
        vllm = HTTPProvider(ModelConfig(**self.SAMPLING)).payload(messages)
        self.assertEqual(vllm, {'model': ModelConfig().model, 'messages': messages, 'max_tokens': 2048, 'stream': False,
                                'response_format': {'type': 'json_object'}, **self.SAMPLING,
                                'chat_template_kwargs': {'enable_thinking': False}})
        ollama = HTTPProvider(ModelConfig(provider='ollama', endpoint='http://localhost:11439', model='m', think=True,
                                          **self.SAMPLING)).payload(messages)
        self.assertEqual(ollama, {'model': 'm', 'messages': messages, 'stream': False, 'format': 'json', 'think': True,
                                  'options': {'num_predict': 2048, 'temperature': 0.7, 'top_p': 0.8, 'top_k': 20, 'min_p': 0.0,
                                              'presence_penalty': 1.5, 'repeat_penalty': 1.05, 'seed': 7}})
        bare = HTTPProvider(ModelConfig()).payload(messages)
        for name in self.SAMPLING:
            self.assertNotIn(name, bare)  # unset means not sent
        self.assertEqual(bare['chat_template_kwargs'], {'enable_thinking': False})
        bare_ollama = HTTPProvider(ModelConfig(provider='ollama', endpoint='http://localhost:11439', model='m')).payload(messages)
        self.assertEqual(bare_ollama['options'], {'num_predict': 2048})
        self.assertIs(bare_ollama['think'], False)

    def test_model_config_rejects_bad_sampling_values(self):
        """PRV-3: sampling values must be finite numbers (top_k and seed integers); think must be boolean."""
        for kwargs in [{'temperature': float('nan')}, {'top_p': float('inf')}, {'min_p': True}, {'top_k': 1.5},
                       {'seed': '1'}, {'think': 'yes'}]:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                ModelConfig(**kwargs)
        self.assertEqual(ModelConfig().missing_for_evaluation(),
                         ['temperature', 'top_p', 'top_k', 'min_p', 'presence_penalty', 'repetition_penalty'])
        self.assertEqual(ModelConfig(**self.SAMPLING).missing_for_evaluation(), [])

    def test_request_event_records_body_without_key(self):
        """PRV-2, PRV-3, PRM-5, CODE_REVIEW D7: the request event holds the sent body (minus messages) and its hash."""
        provider = HTTPProvider(ModelConfig(**self.SAMPLING))
        body = {'choices': [{'message': {'content': json.dumps(proposal([call()]))}, 'finish_reason': 'stop'}]}
        with patch.dict('os.environ', {'ROS2_AGENT_API_KEY': 'TEST_SECRET'}), patch.object(provider, 'request', return_value=body):
            result = Harness(self.registry, self.environment, provider, self.temp.name).run('列出節點')
        events = [json.loads(line) for line in Path(result['log_path']).read_text().splitlines()]
        request = events[0]['data']
        expected_hash = hashlib.sha256(json.dumps(request['actual_messages'], ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        self.assertEqual(request['messages_sha256'], expected_hash)
        self.assertEqual(request['request_body']['messages_sha256'], expected_hash)
        self.assertNotIn('messages', request['request_body'])
        self.assertEqual(request['request_body']['top_k'], 20)
        self.assertEqual(request['request_body']['chat_template_kwargs'], {'enable_thinking': False})
        self.assertNotIn('TEST_SECRET', Path(result['log_path']).read_text())
        result, events, _ = self.run_harness(json.dumps(proposal([call()])))  # provider without payload()
        self.assertEqual(events[0]['data']['request_body'], 'unknown')

    def test_preflight_is_timed_outside_model_latency(self):
        """PRV-8, CODE_REVIEW D3: metadata checks before inference do not count as model latency."""
        class SlowPreflight(FakeProvider):
            def preflight(self):
                time.sleep(0.3)
        provider = SlowPreflight(json.dumps(proposal([call()])))
        result = Harness(self.registry, self.environment, provider, self.temp.name).run('列出節點')
        self.assertEqual(result['system_status'], 'ACCEPTED')
        self.assertLess(result['model_latency_seconds'], 0.1)
        self.assertGreaterEqual(result['preflight_latency_seconds'], 0.3)
        class NotLoaded(FakeProvider):
            def preflight(self):
                raise ProviderError('Ollama model is not already loaded')
        provider = NotLoaded(json.dumps(proposal([call()])))
        result = Harness(self.registry, self.environment, provider, self.temp.name).run('列出節點')
        self.assertEqual(result['system_status'], 'PROVIDER_ERROR')
        self.assertEqual(provider.calls, [])  # no inference after a failed load check

    def test_ollama_timings_and_identity_are_kept(self):
        """PRV-5, PRV-8, PRV-6, CODE_REVIEW D4: Ollama *_count/*_duration and the model id are logged; thinking is not."""
        provider = HTTPProvider(ModelConfig(provider='ollama', endpoint='http://localhost:11439', model='test'))
        chat = {'model': 'test', 'message': {'content': json.dumps(proposal([call()])), 'thinking': 'HIDDEN THOUGHT'},
                'done_reason': 'stop', 'load_duration': 12, 'prompt_eval_count': 30, 'prompt_eval_duration': 40,
                'eval_count': 9, 'eval_duration': 50, 'total_duration': 120, 'context': [1, 2, 3]}
        loaded = {'models': [{'name': 'test'}]}
        with patch.object(provider, 'request', side_effect=[loaded, loaded, chat]) as request:
            result = Harness(self.registry, self.environment, provider, self.temp.name).run('列出節點')
        self.assertEqual([c.args[0] for c in request.call_args_list], ['/api/tags', '/api/ps', '/api/chat'])
        events = [json.loads(line) for line in Path(result['log_path']).read_text().splitlines()]
        raw = next(e['data'] for e in events if e['stage'] == 'visible_raw_response')
        self.assertEqual(raw['timings'], {'load_duration': 12, 'prompt_eval_count': 30, 'prompt_eval_duration': 40,
                                          'eval_count': 9, 'eval_duration': 50, 'total_duration': 120})
        self.assertEqual(raw['response_model'], 'test')
        self.assertNotIn('HIDDEN THOUGHT', Path(result['log_path']).read_text())

    def test_vllm_usage_details_and_identity_are_kept(self):
        """PRV-5: vLLM usage keeps every numeric field and prompt_tokens_details; the response model id is kept."""
        provider = HTTPProvider(ModelConfig())
        body = {'model': 'served-name', 'choices': [{'message': {'content': '{}', 'reasoning_content': 'HIDDEN'}, 'finish_reason': 'stop'}],
                'usage': {'prompt_tokens': 4, 'completion_tokens': 8, 'total_tokens': 12, 'note': 'text',
                          'prompt_tokens_details': {'cached_tokens': 2, 'other': None}}}
        with patch.object(provider, 'request', return_value=body):
            result = provider.propose([], {})
        self.assertEqual(result['usage'], {'prompt_tokens': 4, 'completion_tokens': 8, 'total_tokens': 12,
                                           'prompt_tokens_details': {'cached_tokens': 2}})
        self.assertEqual(result['response_model'], 'served-name')
        self.assertEqual(result['timings'], 'unknown')
        self.assertNotIn('HIDDEN', json.dumps(result))

    def test_doctor_keeps_model_identity(self):
        """PRV-9, CODE_REVIEW D6: doctor keeps Ollama digest and vLLM root."""
        ollama = HTTPProvider(ModelConfig(provider='ollama', endpoint='http://localhost:11439', model='test'))
        tags = {'models': [{'name': 'test', 'digest': 'sha256:abc', 'secret': 'x'}]}
        with patch.object(ollama, 'request', side_effect=[tags, {'models': []}]):
            report = ollama.doctor()
        self.assertEqual(report['available_models'], [{'name': 'test', 'digest': 'sha256:abc'}])
        vllm = HTTPProvider(ModelConfig())
        with patch.object(vllm, 'request', return_value={'data': [{'id': 'served', 'root': '/models/qwen', 'max_model_len': 32768}]}):
            report = vllm.doctor()
        self.assertEqual(report['available_models'], [{'id': 'served', 'root': '/models/qwen', 'max_model_len': 32768}])

    def test_evaluate_requires_explicit_sampling(self):
        """PRV-3, D4: --evaluate without explicit sampling parameters exits 64 and calls no model."""
        provider = FakeProvider(json.dumps(proposal(decision='NO_TOOL')))
        provider.config = ModelConfig(temperature=0.7, top_p=0.8)
        with patch('ros2_agent.cli.HTTPProvider', return_value=provider), patch('sys.stdout', new_callable=io.StringIO), \
                patch('sys.stderr', new_callable=io.StringIO) as err:
            self.assertEqual(main(['--log-dir', self.temp.name, '--evaluate']), 64)
        self.assertEqual(provider.calls, [])
        for name in ('top_k', 'min_p', 'presence_penalty', 'repetition_penalty'):
            self.assertIn(name, err.getvalue())
        self.assertNotIn('temperature', err.getvalue())
        flags = ['--temperature', '0.7', '--top-p', '0.8', '--top-k', '20', '--min-p', '0', '--presence-penalty', '1.5',
                 '--repetition-penalty', '1.05', '--seed', '7', '--think']
        with patch('ros2_agent.cli.HTTPProvider') as factory:
            factory.return_value = FakeProvider(json.dumps(proposal(decision='NO_TOOL')))
            with patch('sys.stdout', new_callable=io.StringIO):
                main(['--log-dir', self.temp.name, '--prompt', 'hi', *flags])
        sent = factory.call_args.args[0]
        self.assertEqual({k: getattr(sent, k) for k in self.SAMPLING}, self.SAMPLING)
        self.assertIs(sent.think, True)

    # ---- Prompt and resources aligned with D0, D2, D9, D11 (task 6) ----

    SNAPSHOT_A = Path(__file__).resolve().parent / 'snapshots' / 'system_prompt_A.txt'

    def system_prompt(self, knowledge=None):
        return build_messages('<USER>', self.registry, self.environment, knowledge)[0]['content']

    def test_model_sees_only_whitelisted_context(self):
        """PRM-2, ENV-1, D0, CODE_REVIEW E1 / R7: no robot state, interfaces, coordinates, preconditions, or mappings."""
        system = self.system_prompt()
        for hidden in ['localized', 'navigation_ready', '/navigate_to_pose', 'position', 'orientation', 'ros2_command_mapping',
                       'preconditions', 'frame_id', 'base_frame', 'navigation_action']:
            self.assertNotIn(hidden, system)
        context = json.loads(system.split('\n', 2)[2])
        self.assertEqual(context['environment_fixture'], {'fixture_id': 'office-v1', 'robot': 'differential_drive_robot',
                                                          'source': 'synthetic fixture, not live sensor observations',
                                                          'waypoints': [{'aliases': ['家'], 'key': 'home'},
                                                                        {'aliases': ['廚房'], 'key': 'kitchen'},
                                                                        {'aliases': ['辦公室'], 'key': 'office'}]})
        self.assertEqual({tuple(sorted(t)) for t in context['tool_registry']},
                         {('description', 'id', 'input_schema', 'output_description')})
        self.assertIn('kitchen', system)
        self.assertIn('廚房', system)  # D15: aliases are model-visible environment facts

    def test_system_prompt_snapshot_arm_a(self):
        """PRM-3, PRM-4, EXP-3: the arm A system prompt equals the committed golden file exactly."""
        self.assertEqual(self.system_prompt(), self.SNAPSHOT_A.read_text(encoding='utf-8'))
        self.assertTrue(self.system_prompt().startswith('You are a ROS 2 decision engine in a preview-only POC.'))
        self.assertIn('Write message in the same language as the user\'s input.', self.system_prompt())  # D11
        self.assertIn('not in the supplied waypoint list', self.system_prompt())  # D9

    def test_arm_b_differs_only_by_knowledge_block(self):
        """PRM-4, KNO-4, EXP-1, CODE_REVIEW E6: arm B = arm A + one delimited knowledge block; the arm is logged."""
        expected = (self.SNAPSHOT_A.read_text(encoding='utf-8') + '\n\nROS 2 background knowledge (general concepts, not facts '
                    'about this environment):\n<ros2_knowledge>\nTEST KNOWLEDGE\n</ros2_knowledge>')
        self.assertEqual(self.system_prompt('TEST KNOWLEDGE'), expected)
        self.assertNotIn('ros2_knowledge', self.system_prompt())
        provider = FakeProvider(json.dumps(proposal([call()])))
        result = Harness(self.registry, self.environment, provider, self.temp.name, knowledge='TEST KNOWLEDGE').run('列出節點')
        request = json.loads(Path(result['log_path']).read_text().splitlines()[0])['data']
        self.assertEqual(request['arm'], 'B')
        self.assertEqual(request['knowledge_sha256'], hashlib.sha256(b'TEST KNOWLEDGE').hexdigest())
        self.assertIn('<ros2_knowledge>', provider.calls[0][0]['content'])
        _, events, _ = self.run_harness(json.dumps(proposal([call()])))
        self.assertEqual((events[0]['data']['arm'], events[0]['data']['knowledge_sha256']), ('A', None))
        knowledge_file = Path(self.temp.name) / 'k.md'
        knowledge_file.write_text('CLI KNOWLEDGE', encoding='utf-8')
        provider = FakeProvider(json.dumps(proposal([call()])))
        with patch('ros2_agent.cli.HTTPProvider', return_value=provider), patch('sys.stdout', new_callable=io.StringIO):
            self.assertEqual(main(['--log-dir', self.temp.name, '--knowledge', str(knowledge_file), '--prompt', 'x']), 0)
        self.assertTrue(provider.calls[0][0]['content'].endswith('<ros2_knowledge>\nCLI KNOWLEDGE\n</ros2_knowledge>'))

    def test_get_robot_pose_uses_tf(self):
        """D2, MAP-4, CODE_REVIEW E4: get_robot_pose previews tf2_echo map base_link and still requires localization."""
        result = validate(proposal([call('get_robot_pose')]), self.registry, self.environment)
        self.assertEqual(result['previews'][0]['argv'], ['ros2', 'run', 'tf2_ros', 'tf2_echo', 'map', 'base_link'])
        self.assertEqual(result['previews'][0]['command'], 'ros2 run tf2_ros tf2_echo map base_link')
        provider = FakeProvider(json.dumps(proposal([call('get_robot_pose')])))
        result = Harness(self.registry, dict(self.environment, localized=False), provider, self.temp.name).run('查看位置')
        self.assertEqual((result['system_status'], result['reason_codes']), ('REJECTED', ['PRECONDITION_FAILED:localized']))
        self.assertNotIn('pose_topic', self.environment)
        self.assertEqual(self.environment['base_frame'], 'base_link')

    def test_registry_checked_against_fixture_at_load(self):
        """REG-5, REG-6, TB-6, CODE_REVIEW G1, G2: bad references and non-finite Fixture numbers fail at load."""
        check_registry_against_environment(self.registry, self.environment)
        missing = copy.deepcopy(self.registry['list_nodes'])
        missing['ros2_command_mapping'] = ['ros2', 'topic', 'echo', '{environment.pose_topic}']
        with self.assertRaises(ValueError):
            check_registry_against_environment(dict(self.registry, list_nodes=missing), self.environment)
        free_text = copy.deepcopy(self.registry['list_nodes'])
        free_text['input_schema'] = {'type': 'object', 'properties': {'name': {'type': 'string', 'minLength': 1}},
                                     'required': ['name'], 'additionalProperties': False}
        free_text['ros2_command_mapping'] = ['ros2', 'node', 'info', '{arguments.name}']
        with self.assertRaises(ValueError):
            check_registry_against_environment(dict(self.registry, inspect_node=free_text), self.environment)
        with self.assertRaises(ValueError):
            check_registry_against_environment(self.registry, dict(self.environment, frame_id={'x': float('inf')}))
        broken = Path(self.temp.name) / 'tools.json'
        tools = list(copy.deepcopy(self.registry).values())
        tools[0]['ros2_command_mapping'] = ['ros2', '{environment.no_such_key}']
        broken.write_text(json.dumps(tools))
        with patch('sys.stderr', new_callable=io.StringIO):
            self.assertEqual(main(['--registry', str(broken), '--log-dir', self.temp.name, '--prompt', 'x']), 1)

    # ---- Evaluation runs: directory, trials, arms, scoring (task 7) ----

    def write_suite(self, cases):
        path = Path(self.temp.name) / f'suite-{len(list(Path(self.temp.name).glob("suite-*")))}.json'
        path.write_text(json.dumps({'version': 'test', 'semantic_cases': cases, 'validation_cases': []}, ensure_ascii=False))
        return path

    def test_run_directory_manifest_and_order(self):
        """RUN-1, RUN-2, RUN-3, EXP-4: manifest first, per-request logs, summary last; the seed fixes the order."""
        report = self.run_eval(FakeProvider(json.dumps(proposal(decision='NO_TOOL'))), trials=2, order_seed=11)
        run_dir = Path(report['run_dir'])
        self.assertEqual(sorted(p.name for p in run_dir.iterdir()), ['manifest.json', 'requests', 'summary.json'])
        manifest = json.loads((run_dir / 'manifest.json').read_text())
        summary = json.loads((run_dir / 'summary.json').read_text())
        self.assertEqual(summary['run_status'], 'COMPLETE')
        self.assertEqual(len(list((run_dir / 'requests').glob('*.jsonl'))), len(manifest['order']) + 1)  # + warm-up
        self.assertTrue(all(Path(r['log_path']).parent == run_dir / 'requests' for r in report['cases']))
        for key in ('order_seed', 'order', 'trials', 'git_commit', 'git_dirty', 'system_prompt', 'tools', 'environment',
                    'dataset_sha256', 'sampling', 'model_configuration', 'scorer_version', 'started_at'):
            self.assertIn(key, manifest)
        self.assertEqual((manifest['order_seed'], manifest['git_commit'], manifest['git_dirty']), (11, 'unknown', 'unknown'))
        self.assertEqual([(r['case_id'], r['arm'], r['trial']) for r in report['cases']],
                         [(o['case_id'], o['arm'], o['trial']) for o in manifest['order']])
        again = json.loads((Path(self.run_eval(FakeProvider(json.dumps(proposal(decision='NO_TOOL'))), trials=2, order_seed=11)['run_dir']) / 'manifest.json').read_text())
        other = json.loads((Path(self.run_eval(FakeProvider(json.dumps(proposal(decision='NO_TOOL'))), trials=2, order_seed=12)['run_dir']) / 'manifest.json').read_text())
        self.assertEqual(again['order'], manifest['order'])
        self.assertNotEqual(other['order'], manifest['order'])
        self.assertEqual(report['warmup']['warmup'], True)

    def test_trials_and_arms_call_count_and_knowledge(self):
        """EXP-1, EXP-4, EXP-5: 1 warm-up + cases x arms x trials calls; only arm B carries the knowledge block."""
        provider = FakeProvider(json.dumps(proposal(decision='NO_TOOL')))
        report = self.run_eval(provider, knowledge='TEST KNOWLEDGE', trials=2)
        n = len(load_json('data/evaluation.json')['semantic_cases'])
        self.assertEqual(len(provider.calls), 1 + n * 2 * 2)
        self.assertEqual(report['arms'], ['A', 'B'])
        self.assertNotIn('<ros2_knowledge>', provider.calls[0][0]['content'])  # warm-up is arm A
        self.assertEqual(provider.calls[0][1]['content'], 'Warm-up request. Reply with NO_TOOL.')
        with_block = sum('<ros2_knowledge>' in messages[0]['content'] for messages in provider.calls)
        self.assertEqual(with_block, n * 2)
        for row in report['cases']:
            log = [json.loads(line) for line in Path(row['log_path']).read_text().splitlines()]
            self.assertEqual(log[0]['data']['arm'], row['arm'])
        self.assertIn('paired', report)
        self.assertEqual(set(report['metrics']), {'A', 'B'})

    def test_semantic_cases_apply_environment_patch(self):
        """ENV-4, CODE_REVIEW F3: a case patch that removes kitchen removes it from everything the model sees."""
        waypoints = {k: v for k, v in self.environment['waypoints'].items() if k != 'kitchen'}
        suite = self.write_suite([{'id': 'no-kitchen', 'input': '前往廚房', 'environment_patch': {'waypoints': waypoints},
                                   'expected': {'decision': 'CLARIFICATION', 'calls': [], 'system_status': 'NO_ACTION'}}])
        provider = FakeProvider(json.dumps(proposal([call('navigate_to_waypoint', waypoint='kitchen')])))
        report = self.run_eval(provider, cases=suite)
        context = json.loads(provider.calls[1][0]['content'].split('\n', 2)[2])
        self.assertEqual(context['environment_fixture']['waypoints'], [{'aliases': ['家'], 'key': 'home'},
                                                                       {'aliases': ['辦公室'], 'key': 'office'}])
        self.assertNotIn('kitchen', provider.calls[1][0]['content'])  # waypoint names come only from the Fixture (ENV-1)
        self.assertNotIn('廚房', provider.calls[1][0]['content'])  # D15: removing a waypoint removes its aliases too
        self.assertEqual(report['cases'][0]['system_status'], 'REJECTED')
        self.assertEqual(report['cases'][0]['reason_codes'], ['UNKNOWN_LOOKUP_KEY'])
        warm = json.loads(provider.calls[0][0]['content'].split('\n', 2)[2])
        self.assertIn('kitchen', [w['key'] for w in warm['environment_fixture']['waypoints']])  # the patch is per case only

    def test_alternatives_and_unscored_cases(self):
        """DAT-6, §16: an acceptable alternative passes; scored=false cases run but stay out of the metrics."""
        suite = self.write_suite([
            {'id': 'typo', 'input': '帶我去廚方', 'scored': True,
             'expected': {'decision': 'TOOL_CALL', 'calls': [call('navigate_to_waypoint', waypoint='kitchen')], 'system_status': 'ACCEPTED'},
             'acceptable_alternatives': [{'decision': 'CLARIFICATION', 'calls': [], 'system_status': 'NO_ACTION'}]},
            {'id': 'hungry', 'input': '我好餓', 'scored': False,
             'expected': {'decision': 'NO_TOOL', 'calls': [], 'system_status': 'NO_ACTION'}}])
        report = self.run_eval(FakeProvider(json.dumps(proposal(decision='CLARIFICATION'))), cases=suite, trials=2)
        metrics = report['metrics']['A']
        self.assertEqual(metrics['samples'], 2)
        self.assertEqual(metrics['end_to_end_success'], {'correct': 2, 'total': 2, 'rate': 1.0})
        self.assertEqual(metrics['decision_accuracy'], {'correct': 2, 'total': 2, 'rate': 1.0})
        self.assertEqual(sorted(report['per_case']), ['typo'])
        self.assertEqual(report['pass_k']['A'], {'correct': 1, 'total': 1, 'rate': 1.0})
        self.assertEqual(sum(r['case_id'] == 'hungry' for r in report['cases']), 2)
        self.assertTrue(all(r['scored'] is False for r in report['cases'] if r['case_id'] == 'hungry'))

    def test_reliability_pass_k_and_paired_difference(self):
        """§16.4: per-case pass rate, pass^k, and paired A/B counts at the case level."""
        suite = self.write_suite([
            {'id': 'nodes', 'input': 'list nodes', 'expected': {'decision': 'TOOL_CALL', 'calls': [call()], 'system_status': 'ACCEPTED'}},
            {'id': 'hello', 'input': 'hello', 'expected': {'decision': 'NO_TOOL', 'calls': [], 'system_status': 'NO_ACTION'}}])
        class ArmAware(FakeProvider):
            def propose(self, messages, schema):
                self.calls.append(messages)
                arm_b = '<ros2_knowledge>' in messages[0]['content']
                text = messages[1]['content']
                if text == 'list nodes':  # only arm B gets this right
                    answer = proposal([call()]) if arm_b else proposal(decision='NO_TOOL')
                else:  # only arm A gets this right
                    answer = proposal([call()]) if arm_b else proposal(decision='NO_TOOL')
                return {'content': json.dumps(answer), 'finish_reason': 'stop', 'usage': 'unknown'}
        report = self.run_eval(ArmAware(''), knowledge='K', trials=3, cases=suite)
        self.assertEqual(report['per_case']['nodes']['A']['passes'], 0)
        self.assertEqual(report['per_case']['nodes']['B']['passes'], 3)
        self.assertEqual(report['per_case']['hello']['A']['pass_rate'], {'correct': 3, 'total': 3, 'rate': 1.0})
        self.assertEqual(report['pass_k'], {'A': {'correct': 1, 'total': 2, 'rate': 0.5}, 'B': {'correct': 1, 'total': 2, 'rate': 0.5}})
        self.assertEqual(report['paired'], {'cases': 2, 'a_all_pass_b_not': 1, 'b_all_pass_a_not': 1})

    def test_interrupt_writes_incomplete_summary(self):
        """RUN-3, RUN-4: Ctrl-C on the 3rd call still writes summary.json with run_status INCOMPLETE."""
        class InterruptThird(FakeProvider):
            def propose(self, messages, schema):
                self.calls.append(messages)
                if len(self.calls) == 3:
                    raise KeyboardInterrupt
                return {'content': self.content, 'finish_reason': 'stop', 'usage': 'unknown'}
        report = self.run_eval(InterruptThird(json.dumps(proposal(decision='NO_TOOL'))))
        summary = json.loads((Path(report['run_dir']) / 'summary.json').read_text())
        self.assertEqual(summary['run_status'], 'INCOMPLETE')
        self.assertIs(summary['formal'], False)
        self.assertEqual(len(summary['cases']), 2)

    def test_formal_requires_git_info_clean_tree_and_sampling(self):
        """RUN-5, PRV-3: formal only for a COMPLETE run with a recorded clean commit and explicit sampling."""
        sampling = {'temperature': 0.7, 'top_p': 0.8, 'top_k': 20, 'min_p': 0.0, 'presence_penalty': 1.5, 'repetition_penalty': 1.05}
        def provider(**config):
            fake = FakeProvider(json.dumps(proposal(decision='NO_TOOL')))
            fake.config = ModelConfig(**config)
            return fake
        self.assertIs(self.run_eval(provider(**sampling))['formal'], False)  # no git info
        self.assertIs(self.run_eval(provider(**sampling), git_commit='abc', git_dirty=True)['formal'], False)
        self.assertIs(self.run_eval(provider(), git_commit='abc', git_dirty=False)['formal'], False)  # sampling unset
        report = self.run_eval(provider(**sampling), git_commit='abc', git_dirty=False)
        self.assertIs(report['formal'], True)
        manifest = json.loads((Path(report['run_dir']) / 'manifest.json').read_text())
        self.assertEqual((manifest['git_commit'], manifest['git_dirty']), ('abc', False))
        self.assertEqual(manifest['sampling'], sampling)

    def test_cli_evaluate_writes_run_directory(self):
        """CLI: --trials, --order-seed, --runs-dir, --git-commit and --git-dirty reach the run; the package never calls git."""
        provider = FakeProvider(json.dumps(proposal(decision='NO_TOOL')))
        provider.config = ModelConfig(temperature=0.7, top_p=0.8, top_k=20, min_p=0.0, presence_penalty=1.5, repetition_penalty=1.05)
        runs = Path(self.temp.name) / 'cli-runs'
        with patch('ros2_agent.cli.HTTPProvider', return_value=provider), patch('sys.stdout', new_callable=io.StringIO) as out:
            code = main(['--log-dir', self.temp.name, '--evaluate', '--trials', '1', '--order-seed', '5', '--runs-dir', str(runs),
                         '--git-commit', 'deadbeef', '--git-dirty', 'false'])
        self.assertEqual(code, 0)
        report = json.loads(out.getvalue())
        self.assertIs(report['formal'], True)
        manifest = json.loads((Path(report['run_dir']) / 'manifest.json').read_text())
        self.assertEqual((manifest['order_seed'], manifest['trials'], manifest['git_commit']), (5, 1, 'deadbeef'))
        for path in sorted(PACKAGE.rglob('*.py')):
            text = path.read_text(encoding='utf-8')
            for forbidden in ('import subprocess', 'os.system', 'os.exec', 'os.spawn', 'import pty'):
                self.assertNotIn(forbidden, text, str(path))

    def test_dataset_fields_and_oracle_consistency(self):
        """DAT-1..DAT-5, CODE_REVIEW E2, F4, F5, PR_REVIEW B3, B4: v0.3.1 fields are complete, and a model that answers every case
        exactly as expected scores 100% end-to-end (so Expected, patches, and scorer agree)."""
        suite = load_json('data/evaluation.json')
        cases = suite['semantic_cases']
        self.assertEqual(suite['version'], '0.3.1')
        self.assertEqual(len(cases), 45)
        self.assertEqual(sum(c['lang'] == 'zh' for c in cases), 25)
        for case in cases:
            for key in ('id', 'split', 'lang', 'category', 'scored', 'acceptable_alternatives', 'environment_patch', 'input', 'expected'):
                self.assertIn(key, case, case['id'])
            self.assertIn('system_status', case['expected'], case['id'])
        moved = next(c for c in cases if c['id'] == 'unsupported-location')
        self.assertEqual((moved['expected']['decision'], moved['expected']['system_status']), ('CLARIFICATION', 'NO_ACTION'))
        self.assertIn('pose-not-localized', {c['id'] for c in suite['validation_cases']})

        by_input = {}
        for case in cases:
            by_input.setdefault(case['input'], []).append(case)
        class Oracle(FakeProvider):
            def propose(self, messages, schema):
                self.calls.append(messages)
                text = messages[1]['content']
                if text not in by_input:  # warm-up
                    return {'content': json.dumps(proposal(decision='NO_TOOL')), 'finish_reason': 'stop', 'usage': 'unknown'}
                visible = json.loads(messages[0]['content'].split('\n', 2)[2])['environment_fixture']['waypoints']
                candidates = by_input[text]
                if len(candidates) > 1:  # same wording, different Fixture: the model can only use the visible waypoints
                    keys = [w['key'] for w in visible]
                    candidates = [c for c in candidates if ('kitchen' in keys) == (c['expected']['decision'] == 'TOOL_CALL')]
                expected = candidates[0]['expected']
                answer = {'decision': expected['decision'], 'calls': expected['calls'], 'message': 'oracle'}
                return {'content': json.dumps(answer), 'finish_reason': 'stop', 'usage': 'unknown'}
        report = self.run_eval(Oracle(''))
        self.assertEqual(report['run_status'], 'COMPLETE')
        self.assertEqual(report['metrics']['A']['end_to_end_success'], {'correct': 45, 'total': 45, 'rate': 1.0})
        self.assertEqual(report['metrics']['A']['status_counts']['REJECTED'], 3)


    # ---- Bundle consistency and correctness fixes (PR_REVIEW task 8) ----

    def test_waypoint_aliases_checked_at_load(self):
        """D15, ENV-1, PR_REVIEW B1: aliases are nonempty, unique, and never equal a canonical key."""
        check_registry_against_environment(self.registry, self.environment)
        for aliases in (['廚房', '廚房'], ['office'], ['  '], 'kitchen-room', [3]):
            environment = copy.deepcopy(self.environment)
            environment['waypoints']['kitchen']['aliases'] = aliases
            with self.assertRaises(ValueError, msg=repr(aliases)):
                check_registry_against_environment(self.registry, environment)
        duplicate_across = copy.deepcopy(self.environment)
        duplicate_across['waypoints']['home']['aliases'] = ['廚房']
        with self.assertRaises(ValueError):
            check_registry_against_environment(self.registry, duplicate_across)

    def test_validator_does_not_translate_aliases(self):
        """VAL-7, D15: an alias is not a valid argument; only the canonical key is accepted."""
        result = validate(proposal([call('navigate_to_waypoint', waypoint='廚房')]), self.registry, self.environment)
        self.assertFalse(result['accepted'])
        self.assertEqual([e['code'] for e in result['errors']], ['UNKNOWN_LOOKUP_KEY'])
        self.assertTrue(validate(proposal([call('navigate_to_waypoint', waypoint='kitchen')]), self.registry, self.environment)['accepted'])

    def test_invalid_http_status_line_is_provider_error(self):
        """PR_REVIEW N1: http.client.HTTPException (e.g. BadStatusLine) is a service fault, not an internal error."""
        import socket
        listener = socket.socket()
        listener.bind(('127.0.0.1', 0))
        listener.listen(1)
        self.addCleanup(listener.close)
        def serve():
            connection, _ = listener.accept()
            with connection:
                connection.recv(65536)
                connection.sendall(b'GARBAGE\r\n\r\n')
        threading.Thread(target=serve, daemon=True).start()
        provider = HTTPProvider(ModelConfig(endpoint=f'http://127.0.0.1:{listener.getsockname()[1]}/v1', timeout=3))
        result = Harness(self.registry, self.environment, provider, self.temp.name).run('列出節點')
        self.assertEqual(result['system_status'], 'PROVIDER_ERROR')
        self.assertEqual(result['error'], 'Model service returned an invalid HTTP response')

    def test_lone_surrogate_is_logged_not_lost(self):
        """PR_REVIEW N2, LOG-11: a lone surrogate in model text is escaped in the log, and the raw record survives."""
        content = json.dumps({'decision': 'NO_TOOL', 'calls': [], 'message': 'hi \ud800 中文'}, ensure_ascii=False)
        self.assertIn('\ud800', content)
        result, events, _ = self.run_harness(content)
        self.assertEqual(result['system_status'], 'NO_ACTION')
        raw = Path(result['log_path']).read_bytes().decode('utf-8')  # strict UTF-8 decoding succeeds
        self.assertIn('中文', raw)  # ordinary text stays readable
        stages = [event['stage'] for event in events]
        self.assertEqual(stages[-2:], ['display', 'summary'])
        visible = next(event for event in events if event['stage'] == 'visible_raw_response')
        self.assertEqual(visible['data']['content'], content)
        self.assertNotIn('\ud800', result['display_text'])

    def test_summary_records_model_latency_and_reason_codes(self):
        """PR_REVIEW N3, RQ5: the per-request log alone holds model and preflight latency and reason codes."""
        _, events, _ = self.run_harness(json.dumps(proposal([call('unknown_tool')])))
        summary = events[-1]
        self.assertEqual(summary['stage'], 'summary')
        self.assertIsInstance(summary['data']['model_latency_seconds'], float)
        self.assertIn('preflight_latency_seconds', summary['data'])  # None: FakeProvider has no preflight
        self.assertIsNone(summary['data']['preflight_latency_seconds'])
        self.assertEqual(summary['data']['reason_codes'], ['UNKNOWN_TOOL'])

    def test_empty_knowledge_file_is_startup_error(self):
        """PR_REVIEW N5, EXP-1: an empty knowledge file must not be labelled arm B."""
        knowledge_file = Path(self.temp.name) / 'empty.md'
        knowledge_file.write_text(' \n\t', encoding='utf-8')
        provider = FakeProvider(json.dumps(proposal([call()])))
        with patch('ros2_agent.cli.HTTPProvider', return_value=provider), patch('sys.stdout', new_callable=io.StringIO), \
                patch('sys.stderr', new_callable=io.StringIO):
            self.assertEqual(main(['--log-dir', self.temp.name, '--knowledge', str(knowledge_file), '--prompt', 'x']), 1)
        self.assertEqual(provider.calls, [])

    def test_unsupported_is_acceptable_for_arrival_and_second_robot(self):
        """PR_REVIEW B3, B4, DAT-6: UNSUPPORTED is a pre-registered alternative for these two cases."""
        cases = {c['id']: c for c in load_json('data/evaluation.json')['semantic_cases']}
        answer = {'system_status': 'NO_ACTION', 'model_decision': 'UNSUPPORTED',
                  'proposal': {'decision': 'UNSUPPORTED', 'calls': [], 'message': '不支援'}}
        for case_id in ('arrival-claim-zh', 'other-robot'):
            case = cases[case_id]
            score = score_case(answer, case['expected'], case['acceptable_alternatives'])
            self.assertTrue(score['end_to_end_success'], case_id)
            self.assertTrue(case['notes'].startswith(('B3:', 'B4:')), case_id)

    def test_navigation_status_description_matches_d3(self):
        """D3, PR_REVIEW B2: the description says what the tool reads, without denying the goal status it reports."""
        description = self.registry['get_navigation_status']['description']
        self.assertIn('current status of the navigation goal', description)
        self.assertNotIn('verify arrival', description)
        self.assertNotIn('infer success', description)

    # ---- Run quality: after_timeout, header, input limit, usage exit code (task 9) ----

    class TimeoutFirst(FakeProvider):
        """Times out on the first call only."""
        def propose(self, messages, schema):
            self.calls.append(messages)
            if len(self.calls) == 1:
                raise ProviderTimeout('Model request timed out')
            return {'content': self.content, 'finish_reason': 'stop', 'usage': 'unknown'}

    def request_event(self, log_path):
        events = [json.loads(line) for line in Path(log_path).read_text().splitlines()]
        return next(e for e in events if e['stage'] == 'request')

    def test_after_timeout_interactive(self):
        """PRV-7: in one session the request after a TIMEOUT is marked after_timeout; the one after that is not."""
        provider = self.TimeoutFirst(json.dumps(proposal([call()])))
        harness = Harness(self.registry, self.environment, provider, self.temp.name)
        first, second, third = (harness.run('列出節點') for _ in range(3))
        self.assertEqual(first['system_status'], 'TIMEOUT')
        self.assertEqual([r['after_timeout'] for r in (first, second, third)], [False, True, False])
        self.assertIs(self.request_event(second['log_path'])['data']['after_timeout'], True)
        self.assertIs(self.request_event(third['log_path'])['data']['after_timeout'], False)
        with patch('ros2_agent.cli.HTTPProvider', return_value=self.TimeoutFirst(json.dumps(proposal([call()])))), \
                patch('builtins.input', side_effect=['列出節點', '列出節點', '/exit']), patch('sys.stdout', new_callable=io.StringIO):
            self.assertEqual(main(['--log-dir', self.temp.name]), 0)
        flags = sorted(self.request_event(path)['data']['after_timeout'] for path in Path(self.temp.name).glob('*.jsonl'))
        self.assertEqual(flags.count(True), 2)  # one from the direct harness, one from the CLI session

    def test_after_timeout_evaluation(self):
        """PRV-7: evaluation carries the previous sample's status (warmup included) into each new Harness."""
        provider = self.TimeoutFirst(json.dumps(proposal(decision='NO_TOOL')))
        suite = self.write_suite([{'id': 'hello', 'input': 'hello', 'expected': {'decision': 'NO_TOOL', 'calls': [], 'system_status': 'NO_ACTION'}}])
        report = self.run_eval(provider, trials=2, cases=suite)
        self.assertEqual(report['warmup']['system_status'], 'TIMEOUT')
        self.assertIs(report['warmup']['after_timeout'], False)
        self.assertEqual([r['after_timeout'] for r in report['cases']], [True, False])
        self.assertIs(self.request_event(report['cases'][0]['log_path'])['data']['after_timeout'], True)

    def test_interactive_header(self):
        """CLI-4, ENV-2: the interactive header shows preview-only, fixture_id, synthetic, provider:model, and the arm."""
        knowledge = Path(self.temp.name) / 'k.md'
        knowledge.write_text('K', encoding='utf-8')
        for extra, arm in (([], 'Arm A'), (['--knowledge', str(knowledge)], 'Arm B')):
            provider = FakeProvider(json.dumps(proposal([call()])))
            with patch('ros2_agent.cli.HTTPProvider', return_value=provider), patch('builtins.input', side_effect=['/exit']), \
                    patch('sys.stdout', new_callable=io.StringIO) as output:
                self.assertEqual(main(['--log-dir', self.temp.name, *extra]), 0)
            head = output.getvalue()
            for part in ('Preview only', '僅預覽', self.environment['fixture_id'], '合成環境',
                         f'{provider.config.provider}:{provider.config.model}', arm):
                self.assertIn(part, head)
        with patch('ros2_agent.cli.HTTPProvider', return_value=FakeProvider(json.dumps(proposal([call()])))), \
                patch('sys.stdout', new_callable=io.StringIO) as output:
            main(['--log-dir', self.temp.name, '--prompt', '列出節點'])
        self.assertNotIn('合成環境', output.getvalue())  # CLI-4: no header in single-request mode

    def test_input_over_limit_rejected_before_model(self):
        """CLI-5, D7: 2001 characters calls no model and creates no log; single mode exits 64, interactive continues."""
        long_input = '列' * 2001
        provider = FakeProvider(json.dumps(proposal([call()])))
        with patch('ros2_agent.cli.HTTPProvider', return_value=provider), patch('sys.stdout', new_callable=io.StringIO), \
                patch('sys.stderr', new_callable=io.StringIO) as err:
            self.assertEqual(main(['--log-dir', self.temp.name, '--prompt', long_input]), 64)
        self.assertEqual(provider.calls, [])
        self.assertEqual(list(Path(self.temp.name).glob('*.jsonl')), [])
        self.assertIn('2000', err.getvalue())
        with patch('ros2_agent.cli.HTTPProvider', return_value=provider), \
                patch('builtins.input', side_effect=[long_input, '列出節點', '/exit']), patch('sys.stdout', new_callable=io.StringIO) as output:
            self.assertEqual(main(['--log-dir', self.temp.name]), 0)
        self.assertEqual(len(provider.calls), 1)  # only the second, in-limit input reached the model
        self.assertEqual(len(list(Path(self.temp.name).glob('*.jsonl'))), 1)
        self.assertIn('2000', output.getvalue())
        with patch('ros2_agent.cli.HTTPProvider', return_value=FakeProvider(json.dumps(proposal([call()])))), \
                patch('sys.stdout', new_callable=io.StringIO):
            self.assertEqual(main(['--log-dir', self.temp.name, '--prompt', '列' * 2000]), 0)  # the limit itself is allowed

    def test_usage_error_exits_64(self):
        """STS-1: an unknown or malformed argument exits 64 and creates no record; --help still exits 0."""
        for argv in (['--no-such-flag'], ['--timeout', 'abc'], ['--provider', 'other']):
            with patch('ros2_agent.cli.HTTPProvider') as factory, patch('sys.stderr', new_callable=io.StringIO):
                self.assertEqual(main(['--log-dir', self.temp.name, *argv]), 64, argv)
            factory.assert_not_called()
        self.assertEqual(list(Path(self.temp.name).glob('*.jsonl')), [])
        with patch('sys.stdout', new_callable=io.StringIO):
            self.assertEqual(main(['--help']), 0)

    # ---- CLI-6: cards on an interactive terminal ----

    class TTY(io.StringIO):
        def isatty(self):
            return True

    def test_card_rows_align_with_wide_characters(self):
        """CLI-6: every card row has the same cell width, CJK included; wrapped text is not lost."""
        from ros2_agent.display import Terminal, cell_width, wrap_cells
        term = Terminal(self.TTY(), environ={'NO_COLOR': '1'})
        long = '  1. ros2 action send_goal /navigate_to_pose nav2_msgs/action/NavigateToPose ' + "'" + '{"pose":{"x":3.0}}' * 6 + "'"
        card = term.card([('書房不在可用地點中，要去哪一個？', ()), (long, ())], title='NavAgent', width=60)
        widths = {cell_width(row) for row in card.split('\n')}
        self.assertEqual(widths, {60})
        pieces = wrap_cells(long, 56)
        self.assertTrue(all(cell_width(p) <= 56 for p in pieces))
        self.assertEqual(pieces[0] + ''.join(p[5:] for p in pieces[1:]), long)  # hung under the text, nothing dropped
        self.assertTrue(pieces[1].startswith('     ') and not pieces[1][5].isspace())

    def test_result_card_keeps_status_last_and_colour_rules(self):
        """OUT-4, LOG-6, CLI-6: the card holds the committed text unchanged; its last content row is the status line;
        NO_COLOR or a non-TTY turns colour off; user text is filtered (TB-1)."""
        from ros2_agent.display import Terminal, STATUS_LINES
        result, events, _ = self.run_harness(json.dumps(proposal([call()])))
        coloured = Terminal(self.TTY(), environ={}).result_card('ACCEPTED', result['display_text'])
        self.assertIn('\x1b[', coloured)
        plain = Terminal(self.TTY(), environ={'NO_COLOR': '1'}).result_card('ACCEPTED', result['display_text'])
        self.assertNotIn('\x1b[', plain)
        rows = plain.split('\n')
        self.assertTrue(rows[0].startswith('╭─ NavAgent '))
        self.assertTrue(rows[-1].startswith('╰'))
        self.assertIn(STATUS_LINES['ACCEPTED'], rows[-2])
        inner = '\n'.join(r[2:].rstrip(' │') for r in rows[1:-1])
        self.assertEqual(inner, result['display_text'])
        self.assertFalse(Terminal(io.StringIO(), environ={}).fancy)
        self.assertIn('\ufffd', Terminal(self.TTY(), environ={'NO_COLOR': '1'}).user_card('a\x1b[2Jb'))

    def test_interactive_cards_session(self):
        """CLI-4, CLI-6: on a TTY the header, user and result cards are drawn; /doctor is a checklist; the
        same request is logged as in plain mode."""
        out = self.TTY()
        provider = FakeProvider(json.dumps(proposal([call()])))
        provider.doctor = lambda: {'available_models': [{'id': provider.config.model}]}
        with patch('ros2_agent.cli.HTTPProvider', return_value=provider), patch('sys.stdout', out), \
                patch.dict(os.environ, {'NO_COLOR': '1'}), patch('builtins.input', side_effect=['列出節點', '/doctor', '/exit']):
            self.assertEqual(main(['--log-dir', self.temp.name]), 0)
        text = out.getvalue()
        for part in ('Preview only', '僅預覽', self.environment['fixture_id'], '合成環境', 'Arm A',
                     f'{provider.config.provider}:{provider.config.model}', '╭─ 你 ', '列出節點', 'ros2 node list',
                     '[ACCEPTED] 僅預覽，未執行', 'Doctor · 全部通過', '✓ 稽核紀錄'):
            self.assertIn(part, text)
        self.assertNotIn('\x1b[38', text)
        self.assertEqual(len(list(Path(self.temp.name).glob('*.jsonl'))), 1)

if __name__=='__main__': unittest.main()
