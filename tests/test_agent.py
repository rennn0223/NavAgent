import copy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from ros2_agent.cli import main
from ros2_agent.contracts import RESOURCES, load_json, load_registry, strict_json, check_schema
from ros2_agent.evaluation import evaluate, score_case, validation_report
from ros2_agent.harness import Harness
from ros2_agent.providers import HTTPProvider, ModelConfig, ProviderError
from ros2_agent.validation import validate


class FakeProvider:
    config = ModelConfig()
    def __init__(self, content, finish='stop', usage='unknown'):
        self.content, self.finish, self.usage = content, finish, usage
        self.calls = []
    def propose(self, messages, schema):
        self.calls.append(copy.deepcopy(messages))
        if isinstance(self.content, Exception):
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
        self.assertEqual(result['status'], 'REJECTED')
        self.assertEqual(len(provider.calls), 1)
        self.assertEqual(events[1]['stage'], 'visible_raw_response')
        self.assertEqual(events[1]['data']['content'], content)
        self.assertEqual(events[2]['stage'], 'raw_tool_proposal')
        self.assertEqual(events[-1]['data']['usage'], 'unknown')
        self.assertIn('schema', events[0]['data'])

    def test_invalid_json_and_truncation_no_retry(self):
        for text, finish, expected in [('not json','stop','ERROR'), ('{}','length','TRUNCATED'), ('{"decision":"NO_TOOL","decision":"TOOL_CALL"}','stop','ERROR')]:
            with self.subTest(text=text):
                result, events, provider = self.run_harness(text, finish=finish)
                self.assertEqual(result['status'], expected)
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
        self.assertEqual(result['status'],'ERROR')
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
        wrong={'status':'REJECTED','proposal':proposal([call('shell')])}
        self.assertFalse(score_case(wrong,expected)['tool_selection_correct'])
        wrong_args={'status':'REJECTED','proposal':proposal([call(name='bad')])}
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
        with patch.dict('os.environ',{'ROS2_AGENT_API_KEY':'TEST_SECRET'}), patch('ros2_agent.providers.urlopen',return_value=response) as request:
            self.assertEqual(provider.request('/chat/completions',{'messages':[]}),{'ok':True})
        sent=request.call_args.args[0]
        self.assertEqual(sent.get_header('Authorization'),'Bearer TEST_SECRET')
        self.assertEqual(json.loads(sent.data),{'messages':[]})
        self.assertNotIn('TEST_SECRET',json.dumps(provider.config.public()))

    def test_connection_timeout_is_logged_once(self):
        from urllib.error import URLError
        provider=HTTPProvider(ModelConfig())
        with patch('ros2_agent.providers.urlopen',side_effect=URLError('secret error body')) as request:
            result=Harness(self.registry,self.environment,provider,self.temp.name).run('list nodes')
        self.assertEqual(result['status'],'ERROR')
        self.assertEqual(request.call_count,1)
        self.assertNotIn('secret error body',Path(result['log_path']).read_text())


if __name__=='__main__': unittest.main()
