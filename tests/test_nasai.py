"""NasAI regression cases; no real provider requests or credentials needed."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from nascp import nasai,mcp


class NasAITests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.data=Path(self.temp.name)
        self.config=nasai.Config(self.data);nasai.PENDING.clear();nasai.ATTEMPTS.clear()
        self.server=SimpleNamespace(DATA=self.data,JOBS={},auth_status=lambda:{'generation':'test-generation'})
        self.session={'csrf':'session-one'}
        self.options={'enabled':True,'provider':'openai','base_url':'https://api.example.test/v1','model':'test-model','api_key':'secret-test-key'}
        mcp.Store(self.data).enable('management',True);self.config.save(self.options,'test-generation')
    def tearDown(self):nasai.PENDING.clear();nasai.ATTEMPTS.clear();self.temp.cleanup()

    def test_current_load_is_observed_before_ai_reply_and_defaults_english(self):
        snapshot={'top':'top - live snapshot','load_average':[0.1,0.2,0.3],'captured_at':123}
        with patch.object(nasai,'call',return_value=snapshot) as call,patch.object(nasai,'provider_call',return_value=('Current load is 0.1.',[])) as provider:
            answer=nasai.chat(self.server,self.session,{'messages':[{'role':'user','content':'What is the current server load?'}]})
        self.assertEqual(call.call_args.args[-2],'nascp_server_load')
        self.assertIn('top - live snapshot',provider.call_args.args[3])
        self.assertEqual(provider.call_args.kwargs['language'],'en')
        self.assertIn('0.1',answer['reply'])

    def test_repeated_load_call_finishes_with_tools_disabled_for_all_providers(self):
        snapshot={'top':'top - observed CPU and RAM','load_average':[0.12,0.2,0.3],'captured_at':123}
        for provider in ('openai','anthropic','gemini'):
            with self.subTest(provider=provider):
                nasai.ATTEMPTS.clear()
                self.config.save({**self.options,'provider':provider},'test-generation')
                requests=[]
                def request(url,headers,body):
                    requests.append(body)
                    if provider=='openai':
                        return {'choices':[{'message':{'tool_calls':[{'function':{'name':'nascp_server_load','arguments':'{}'}}]}}]} if body.get('tools') else {'choices':[{'message':{'content':'Observed load is 0.12, at timestamp 123.'}}]}
                    if provider=='anthropic':
                        return {'content':[{'type':'tool_use','name':'nascp_server_load','input':{}}]} if body.get('tools') else {'content':[{'type':'text','text':'Observed load is 0.12, at timestamp 123.'}]}
                    return {'candidates':[{'content':{'parts':[{'functionCall':{'name':'nascp_server_load','args':{}}}] if body.get('tools') else [{'text':'Observed load is 0.12, at timestamp 123.'}]}}]}
                with patch.object(nasai,'call',return_value=snapshot) as call,patch.object(nasai,'request_json',side_effect=request):
                    answer=nasai.chat(self.server,self.session,{'messages':[{'role':'user','content':'current load?'}]})
                self.assertEqual(call.call_count,1)
                self.assertEqual(len(requests),2)
                self.assertNotIn('tools',requests[-1])
                self.assertIn('top - observed CPU and RAM',json.dumps(requests[-1]))
                self.assertIn('0.12',answer['reply']);self.assertEqual(answer['actions'],[])

    def test_repeated_readonly_calls_are_cached_without_losing_final_answer(self):
        request={'name':'nascp_server_info','arguments':{}}
        with patch.object(nasai,'call',return_value={'hostname':'vm-test'}) as call,patch.object(nasai,'provider_call',side_effect=[('',[request]),('',[request]),('Hostname is vm-test.',[])]) as provider:
            answer=nasai.chat(self.server,self.session,{'messages':[{'role':'user','content':'Tell me about this server'}]})
        self.assertEqual(call.call_count,1)
        self.assertEqual(provider.call_args.args[2],[])
        self.assertIn('vm-test',answer['reply'])

    def test_empty_final_reply_can_show_actual_top_without_reexecuting(self):
        snapshot={'top':'top - actual fixture','captured_at':321}
        with patch.object(nasai,'call',return_value=snapshot) as call,patch.object(nasai,'provider_call',return_value=('',[{'name':'nascp_server_load','arguments':{}}])):
            answer=nasai.chat(self.server,self.session,{'messages':[{'role':'user','content':'server load?'}]})
        self.assertEqual(call.call_count,1)
        self.assertIn('top - actual fixture',answer['reply']);self.assertIn('321',answer['reply'])
        self.assertEqual(answer['actions'],[])

    def test_load_observation_keeps_mutations_behind_confirmation(self):
        request={'name':'nascp_website_create','arguments':{'domain':'new.example.test','runtime':'static'}}
        with patch.object(nasai,'call',return_value={'top':'top fixture','captured_at':123}) as call,patch.object(nasai,'provider_call',return_value=('Review website', [request])):
            answer=nasai.chat(self.server,self.session,{'messages':[{'role':'user','content':'Check server load and create new.example.test'}],'language':'id'})
        self.assertEqual(call.call_count,1)
        self.assertEqual(call.call_args.args[-2],'nascp_server_load')
        self.assertEqual(len(answer['actions']),1)
        self.assertEqual(answer['actions'][0]['name'],'nascp_website_create')

    def test_invalid_file_path_is_repaired_before_review_and_content_is_bound(self):
        self.config.save({**self.options,'files':True},'test-generation')
        bad={'name':'nascp_file_action','arguments':{'id':'nas_aaaaaaaaaa','operation':'create_file','path':'/public/index.html'}}
        missing={'name':'nascp_file_action','arguments':{'id':'nas_aaaaaaaaaa','operation':'write','path':'public/index.html'}}
        good={'name':'nascp_file_action','arguments':{'id':'nas_aaaaaaaaaa','operation':'write','path':'public/index.html','content':'<h1>Updated</h1>'}}
        with patch.object(nasai,'provider_call',side_effect=[('',[bad]),('',[missing]),('Review the update',[good])]) as provider,patch.object(nasai,'call',return_value={'saved':True}) as call:
            answer=nasai.chat(self.server,self.session,{'messages':[{'role':'user','content':'Edit the home page'}]})
            call.assert_not_called()
            self.assertIn('relative to the website user home',provider.call_args_list[1].args[3])
            self.assertIn('explicit content',provider.call_args_list[2].args[3])
            self.assertEqual(len(answer['actions']),1)
            self.assertEqual(answer['actions'][0]['arguments'],good['arguments'])
            nasai.decide(self.server,self.session,{'id':answer['actions'][0]['id'],'approve':True})
        self.assertEqual(call.call_args.args[-1],good['arguments'])
        self.assertEqual(call.call_count,1)

    def test_repeated_invalid_file_proposal_never_produces_an_apply_card(self):
        self.config.save({**self.options,'files':True},'test-generation')
        bad={'name':'nascp_file_action','arguments':{'id':'nas_aaaaaaaaaa','operation':'write','path':'/etc/passwd','content':'wrong'}}
        with patch.object(nasai,'provider_call',side_effect=[('',[bad]),('',[bad]),('',[bad]),('Please specify a website-relative file path.',[])]) as provider,patch.object(nasai,'call') as call:
            answer=nasai.chat(self.server,self.session,{'messages':[{'role':'user','content':'Edit a file'}]})
        self.assertEqual(answer['actions'],[]);self.assertFalse(nasai.PENDING)
        call.assert_not_called();self.assertEqual(provider.call_args.args[2],[])

    def test_config_key_is_write_only_and_not_reused_for_changed_host(self):
        value=self.config.public('test-generation')
        self.assertNotIn('api_key',value);self.assertTrue(value['has_key'])
        self.assertEqual(self.config.path.stat().st_mode&0o777,0o600)
        self.assertFalse(self.config.public('new-password-generation')['enabled'])
        with self.assertRaises(ValueError):self.config.save({**self.options,'api_key':'','base_url':'https://other.example.test/v1'},'test-generation')
        with self.assertRaises(ValueError):self.config.save({**self.options,'base_url':'http://public.example.test'},'test-generation')

    def test_management_mode_and_explicit_enable_are_required(self):
        mcp.Store(self.data).enable('management',False)
        self.assertFalse(self.config.public('test-generation')['enabled'])
        with self.assertRaisesRegex(ValueError,'Enable MCP Management'):
            self.config.save(self.options,'test-generation')
        with patch.object(nasai,'provider_call') as provider:
            with self.assertRaises(ValueError):nasai.chat(self.server,self.session,{'messages':[{'role':'user','content':'hello'}]})
        provider.assert_not_called()

    def test_management_shutdown_disables_nasai_without_deleting_its_key(self):
        mcp.Store(self.data).enable('management',False);self.config.disable()
        self.assertFalse(self.config.read()['enabled'])
        self.assertEqual(self.config.read()['api_key'],'secret-test-key')
        mcp.Store(self.data).enable('management',True)
        self.assertFalse(self.config.public('test-generation')['enabled'])

    def test_mutation_requires_bound_once_only_confirmation(self):
        request={'name':'nascp_website_create','arguments':{'domain':'new.example.test','runtime':'static'}}
        with patch.object(nasai,'provider_call',return_value=('Review website', [request])),patch.object(mcp,'call_tool',return_value={'job':'job1'}) as tool:
            response=nasai.chat(self.server,self.session,{'messages':[{'role':'user','content':'Create new.example.test'}]})
            tool.assert_not_called();key=response['actions'][0]['id']
            with self.assertRaises(ValueError):nasai.decide(self.server,{'csrf':'other-session'},{'id':key,'approve':True})
            self.assertEqual(nasai.decide(self.server,self.session,{'id':key,'approve':True}),{'result':{'job':'job1'}})
            self.assertEqual(tool.call_args.args[-1],request['arguments'])
            with self.assertRaises(ValueError):nasai.decide(self.server,self.session,{'id':key,'approve':True})
            self.assertEqual(tool.call_count,1)

    def test_provider_adapters_use_native_tool_schemas(self):
        tool=mcp.definitions('management')[0];messages=[{'role':'user','content':'hello'}]
        fixtures={
            'openai':{'choices':[{'message':{'content':'hello','tool_calls':[{'function':{'name':'nascp_server_info','arguments':'{}'}}]}}]},
            'anthropic':{'content':[{'type':'text','text':'hello'},{'type':'tool_use','name':'nascp_server_info','input':{}}]},
            'gemini':{'candidates':[{'content':{'parts':[{'text':'hello'},{'functionCall':{'name':'nascp_server_info','args':{}}}]}}]}}
        for provider,fixture in fixtures.items():
            config={**self.config.read(),'provider':provider,'base_url':nasai.ENDPOINTS[provider]}
            with self.subTest(provider=provider),patch.object(nasai,'request_json',return_value=fixture) as request:
                text,calls=nasai.provider_call(config,messages,[tool])
                self.assertEqual(text,'hello');self.assertEqual(calls,[{'name':'nascp_server_info','arguments':{}}])
                self.assertNotIn('secret-test-key',json.dumps(request.call_args.args[2]))
                body=request.call_args.args[2]
                if provider=='openai':instructions=body['messages'][0]['content']
                elif provider=='anthropic':instructions=body['system']
                else:instructions=body['systemInstruction']['parts'][0]['text']
                self.assertIn(nasai.PRODUCT_CONTEXT,instructions)

    def test_nasai_exposes_no_development_tools_and_redacts_log_results(self):
        tools=nasai.available_tools(self.config.read())
        self.assertFalse(any('dev_' in t['name'] or t['_destructive'] or t['name']=='nascp_file_action' for t in tools))
        self.assertEqual(nasai.clean_results({'site':{'password':'secret','id':'site'},'log':'secret log'}),{'site':{'id':'site'}})
