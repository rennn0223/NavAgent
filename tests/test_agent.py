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
from ros2_agent.contracts import (EXIT_CODES, RESOURCES, ContractError, check_contract, check_schema, load_json,
                                  load_registry, strict_json)
from ros2_agent.evaluation import evaluate, score_case, validation_report
from ros2_agent.harness import Harness
from ros2_agent.providers import HTTPProvider, ModelConfig, ProviderError, ProviderTimeout
from ros2_agent.validation import validate

PACKAGE = Path(__file__).resolve().parent.parent / 'ros2_agent'


class _QuietServer(ThreadingHTTPServer):
    daemon_threads = True
    def handle_error(self, request, client_address):
        pass  # client-side timeouts close the socket mid-response; keep test output clean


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
        with self.assertRaises(OSError):
            Harness(self.registry,self.environment,provider,path).run('hello')
        self.assertEqual(provider.calls,[])

    def test_registry_extensible_without_harness_changes(self):
        custom = copy.deepcopy(self.registry['list_nodes'])
        custom['id']='inspect_node'
        custom['input_schema']={'type':'object','properties':{'name':{'type':'string','minLength':1}},'required':['name'],'additionalProperties':False}
        custom['ros2_command_mapping']=['ros2','node','info','{arguments.name}']
        registry = dict(self.registry, inspect_node=custom)
        value='robot; touch /tmp/should-never-run'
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
        expected={'decision':'TOOL_CALL','calls':[call()]}
        wrong={'system_status':'REJECTED','proposal':proposal([call('shell')])}
        self.assertFalse(score_case(wrong,expected)['tool_selection_correct'])
        wrong_args={'system_status':'REJECTED','proposal':proposal([call(name='bad')])}
        self.assertTrue(score_case(wrong_args,expected)['tool_selection_correct'])
        self.assertFalse(score_case(wrong_args,expected)['arguments_correct'])

    def test_evaluation_all_no_tool_is_not_success(self):
        provider=FakeProvider(json.dumps(proposal(decision='NO_TOOL')))
        report=evaluate(Harness(self.registry,self.environment,provider,self.temp.name),'data/evaluation.json')
        self.assertEqual(report['tool_selection_accuracy']['rate'],0)
        self.assertEqual(report['clarification_accuracy']['rate'],0)
        self.assertEqual(report['unsupported_detection_accuracy']['rate'],0)
        self.assertEqual(report['cold_start'],'unknown; first request is not proof of cold start')

    def test_cli_interactive(self):
        provider=FakeProvider(json.dumps(proposal([call()])))
        provider.doctor=lambda: {'available_models':[{'id':provider.config.model}]}
        with patch('ros2_agent.cli.HTTPProvider',return_value=provider), patch('builtins.input',side_effect=['/help','/model','/doctor','列出節點','/exit']), patch('sys.stdout',new_callable=io.StringIO) as output:
            self.assertEqual(main(['--log-dir',self.temp.name]),0)
        text=output.getvalue()
        self.assertIn('NOT EXECUTED',text)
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
            with self.assertRaises(ProviderError): provider.propose([], {})
        self.assertEqual([c.args[0] for c in request.call_args_list],['/api/tags','/api/ps'])

    def test_ollama_adapter_and_hidden_fields(self):
        provider=HTTPProvider(ModelConfig(provider='ollama',endpoint='http://localhost:11439',model='test'))
        body={'message':{'content':'{}','thinking':'HIDDEN'}, 'done_reason':'stop', 'eval_count':9}
        with patch.object(provider,'request',side_effect=[{'models':[{'name':'test'}]}, {'models':[{'name':'test'}]}, body]) as request:
            result=provider.propose([], {})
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
        """HAR-5, RUN-4, CODE_REVIEW A2 / R5: Ctrl-C during case 2 ends the run as INCOMPLETE."""
        class InterruptSecond(FakeProvider):
            def propose(self, messages, schema):
                self.calls.append(messages)
                if len(self.calls) == 2:
                    raise KeyboardInterrupt
                return {'content': self.content, 'finish_reason': 'stop', 'usage': 'unknown'}
        provider = InterruptSecond(json.dumps(proposal(decision='NO_TOOL')))
        report = evaluate(Harness(self.registry, self.environment, provider, self.temp.name), 'data/evaluation.json')
        self.assertEqual(report['run_status'], 'INCOMPLETE')
        self.assertEqual(len(report['cases']), 2)
        self.assertEqual(report['cases'][1]['system_status'], 'CANCELLED')
        self.assertEqual(report['status_counts']['CANCELLED'], 1)
        self.assertEqual(len(provider.calls), 2)

    def test_evaluation_status_counts_and_contract_compliance(self):
        """CODE_REVIEW A1, SPEC §16.1: status_counts replaces errors/truncated/rejected; compliance shows n and d."""
        for content, status, compliant in [('not json', 'CONTRACT_ERROR', False),
                                           (json.dumps(proposal(decision='NO_TOOL')), 'NO_ACTION', True),
                                           (ProviderTimeout('Model request timed out'), 'TIMEOUT', None)]:
            with self.subTest(status=status):
                report = evaluate(Harness(self.registry, self.environment, FakeProvider(content), self.temp.name), 'data/evaluation.json')
                n = len(report['cases'])
                self.assertEqual(report['run_status'], 'COMPLETE')
                self.assertEqual(report['status_counts'][status], n)
                self.assertEqual(set(report['status_counts']), set(EXIT_CODES))
                for key in ('errors', 'truncated', 'rejected'):
                    self.assertNotIn(key, report)
                expected = ({'correct': 0, 'total': 0, 'rate': None} if compliant is None else
                            {'correct': n if compliant else 0, 'total': n, 'rate': 1.0 if compliant else 0.0})
                self.assertEqual(report['contract_compliance'], expected)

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


if __name__=='__main__': unittest.main()
