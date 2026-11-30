import base64
import http.cookiejar
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch
from nascp import mcp,server,devguard,devapply


class MCPStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.data=Path(self.temp.name);self.store=mcp.Store(self.data)
        self.store.enable('management',True);self.store.enable('development',True)
    def tearDown(self):self.temp.cleanup()
    def token(self,mode='management',scope='*',destructive=False):
        result=self.store.create_token(mode,'test',scope,destructive,1,'generation',{'nas_aaaaaaaaaa','nas_bbbbbbbbbb'})
        return result,self.store.authenticate(result['token'],mode,'generation')

    def test_tokens_are_hashed_mode_bound_revocable_and_generation_bound(self):
        result,token=self.token();self.assertEqual(token['scope'],'*')
        self.assertNotIn(result['token'].encode(),(self.data/'mcp.sqlite3').read_bytes())
        self.assertEqual((self.data/'mcp.sqlite3').stat().st_mode&0o777,0o600)
        self.assertIsNone(self.store.authenticate(result['token'],'development','generation'))
        self.assertIsNone(self.store.authenticate(result['token'],'management','changed-generation'))
        self.store.revoke(result['id']);self.assertIsNone(self.store.authenticate(result['token'],'management','generation'))

    def test_disabled_and_expired_tokens_rejected(self):
        result,_=self.token();self.store.enable('management',False)
        self.assertIsNone(self.store.authenticate(result['token'],'management','generation'))
        self.store.enable('management',True)
        with self.store.connect() as db:db.execute('UPDATE tokens SET expires=0')
        self.assertIsNone(self.store.authenticate(result['token'],'management','generation'))

    def test_token_scope_validation_and_no_digest_in_status(self):
        for scope in ([],['unknown'],{},None):
            with self.assertRaises(ValueError):self.token(scope=scope)
        result,token=self.token(scope=['nas_aaaaaaaaaa']);self.assertEqual(token['scope'],['nas_aaaaaaaaaa'])
        status=self.store.status('wrong-generation');self.assertFalse(status['tokens'][0]['active'])
        self.assertNotIn('digest',status['tokens'][0]);self.assertNotIn(result['token'],json.dumps(status))
        _,dev=self.token('development');self.assertEqual(dev['scope'],[]);self.assertFalse(dev['destructive'])

    def test_mutations_cannot_cross_website_or_global_scope(self):
        _,token=self.token(scope=['nas_aaaaaaaaaa'])
        for tool,args in [('website_toggle',{'id':'nas_bbbbbbbbbb'}),('runtime_install',{'kind':'node','version':'26'}),('feature_enable',{'feature':'pm2'})]:
            with self.subTest(tool=tool),self.assertRaises(PermissionError):mcp.call_tool(server,self.store,token,'nascp_'+tool,args)

    def test_destructive_permission_and_argument_injection_rejected(self):
        _,token=self.token()
        for tool,args in [('runtime_uninstall',{'kind':'node','version':'26'}),('website_delete',{'id':'nas_aaaaaaaaaa','confirm':'example.test'}),('file_action',{'id':'nas_aaaaaaaaaa','operation':'delete','path':'public/file','confirm':'public/file'})]:
            with self.subTest(tool=tool),self.assertRaises(PermissionError):mcp.call_tool(server,self.store,token,'nascp_'+tool,args)
        with self.assertRaises(ValueError):mcp.call_tool(server,self.store,token,'nascp_website_toggle',{'id':'nas_aaaaaaaaaa','op':'pma_login'})
        with self.assertRaises(ValueError):mcp.call_tool(server,self.store,token,'nascp_file_action',{'id':'nas_aaaaaaaaaa','operation':'vps_password_verify','path':'/etc/shadow'})

    def test_file_paths_are_website_relative_and_checked_before_dispatch(self):
        _,token=self.token()
        tool=next(t for t in mcp.definitions('management') if t['name']=='nascp_file_action')
        self.assertIn('relative',tool['inputSchema']['properties']['path']['description'])
        with patch.object(server,'agent') as agent,patch.object(server,'submit') as submit:
            for args in (
                {'operation':'create_file','path':'/public/index.html','content':'hello'},
                {'operation':'write','path':'public/../../etc/passwd','content':'hello'},
                {'operation':'write','path':'public/index.html'},
                {'operation':'copy','path':'public/index.html','destination':'/etc/index.html'},
                {'operation':'compress','paths':['/etc/shadow'],'destination':'public/site.zip'},
            ):
                with self.subTest(args=args),self.assertRaises(ValueError):
                    mcp.call_tool(server,self.store,token,'nascp_file_action',{'id':'nas_aaaaaaaaaa',**args})
            agent.assert_not_called();submit.assert_not_called()
            mcp.call_tool(server,self.store,token,'nascp_file_action',{'id':'nas_aaaaaaaaaa','operation':'files','path':''})
            self.assertEqual(agent.call_args.args[0]['path'],'')
            mcp.call_tool(server,self.store,token,'nascp_file_action',{'id':'nas_aaaaaaaaaa','operation':'write','path':'public/index.html','content':'updated'})
            self.assertEqual(agent.call_args.args[0],{'id':'nas_aaaaaaaaaa','op':'write','path':'public/index.html','content':'updated'})

    def test_database_and_job_ownership_enforced(self):
        _,token=self.token(scope=['nas_aaaaaaaaaa'])
        with patch.object(server,'agent',return_value={'databases':[{'id':'db1','site_id':'nas_bbbbbbbbbb'}]}):
            with self.assertRaises(PermissionError):mcp.call_tool(server,self.store,token,'nascp_database_password',{'database':'db1','password':'new-database-pass'})
        with patch.dict(server.JOBS,{'job1':{'mcp_owner':'another-token','status':'done'}},clear=True):
            with self.assertRaises(PermissionError):mcp.call_tool(server,self.store,token,'nascp_job_status',{'job_id':'job1'})

    def test_management_jobs_have_token_owner_and_audit_no_password(self):
        _,token=self.token()
        with patch.object(server,'submit',return_value={'job':'job1'}) as submit:
            result=mcp.call_tool(server,self.store,token,'nascp_database_create',{'id':'nas_aaaaaaaaaa','name':'app','password':'do-not-log-secret'})
        self.assertEqual(result,{'job':'job1'});self.assertEqual(submit.call_args.kwargs['mcp_owner'],token['id'])
        self.store.audit(token,'nascp_database_create',True)
        self.assertNotIn('do-not-log-secret',(self.data/'mcp.sqlite3').read_bytes().decode(errors='ignore'))


class BrandingProposalTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.app=self.root/'app';self.data=self.root/'data'
        for folder in ('static','nascp'):(self.app/folder).mkdir(parents=True,mode=0o755)
        (self.app/'static/index.html').write_text('<title>NasCP · Kontrol VPS</title><meta name="theme-color" content="#101a17"><meta name="description" content="NasCP panel"><div class="brand"><span class="brand-mark">n</span>NasCP<span class="brand-dot">.</span></div><footer><b>NasCP</b></footer>')
        (self.app/'static/style.css').write_text(':root{--accent:green}.brand{color:green}.brand-mark{background:green}.box{margin:1px}')
        (self.app/'static/app.js').write_text("const title='NasCP · Kontrol';function value(){return 1;}\n")
        (self.app/'nascp/management.py').write_text("LABEL='NasCP'\ndef value():return 1\n")
        for path in self.app.rglob('*'):
            if path.is_file():path.chmod(0o644)
        self.store=mcp.Store(self.data);self.store.enable('development',True)
        result=self.store.create_token('development','dev','*',False,1,'generation',set());self.token=self.store.authenticate(result['token'],'development','generation')
    def tearDown(self):self.temp.cleanup()
    def change(self,name,content):
        path=self.app/name
        return {'path':name,'base_sha256':devguard.digest(path.read_bytes()) if path.exists() else None,'content':content}

    def test_source_paths_and_guard_auth_files_protected(self):
        for path in ('../auth.sqlite3','/etc/shadow','static/../app.js','nascp/server.py','nascp/mcp.py','nascp/devguard.py','nascp/devapply.py','deploy/nascp.service','bin/nascp_dev_apply','static/mcp.js'):
            with self.subTest(path=path),self.assertRaises(ValueError):devguard.validate_changes(self.app,[{'path':path,'base_sha256':None,'content':'x'}])
        (self.app/'nascp/feature_link.py').symlink_to(self.root/'outside')
        with self.assertRaises(ValueError):devguard.validate_changes(self.app,[{'path':'nascp/feature_link.py','base_sha256':None,'content':'x=1'}])

    def test_rename_logo_title_and_palette_rejected(self):
        source=(self.app/'static/index.html').read_text()
        for content in (source.replace('NasCP','OtherCP'),source.replace('brand-mark">n','brand-mark">x'),source.replace('<title>NasCP','<title>Other')):
            with self.assertRaises(ValueError):devguard.validate_changes(self.app,[self.change('static/index.html',content)])
        css=(self.app/'static/style.css').read_text()
        for content in (css.replace('--accent:green','--accent:red'),css+'.brand{display:none}',css+'body{display:none}'):
            with self.assertRaises(ValueError):devguard.validate_changes(self.app,[self.change('static/style.css',content)])

    def test_brand_literal_and_new_dynamic_brand_hiding_rejected(self):
        old=(self.app/'static/app.js').read_text()
        for content in (old.replace('NasCP','NewCP'),old+"document.querySelector('.brand').remove();",old+"document.body.innerHTML='replacement';",old+"eval('hideBrand()');"):
            with self.assertRaises(ValueError):devguard.validate_changes(self.app,[self.change('static/app.js',content)])

    def test_staging_never_executes_and_digest_review_is_bound_to_content(self):
        name='nascp/management.py';original=(self.app/name).read_text();marker=self.root/'executed'
        content=original+f"\nopen({str(marker)!r},'w').write('bad')\n"
        result=self.store.propose(self.app,self.token,'Review only',[self.change(name,content)])
        self.assertFalse(marker.exists());self.assertEqual((self.app/name).read_text(),original)
        proposal=devguard.load_reviewed(self.data,result['id'],result['digest']);self.assertEqual(proposal['changes'][0]['content'],content)
        with self.assertRaises(ValueError):devguard.load_reviewed(self.data,result['id'],'00'*32)
        with self.store.connect() as db:db.execute('UPDATE proposals SET payload=? WHERE id=?',(json.dumps({'summary':'tampered','changes':[]}),result['id']))
        with self.assertRaises(ValueError):devguard.load_reviewed(self.data,result['id'],result['digest'])

    def test_stale_base_and_proposal_ownership_rejected(self):
        name='static/style.css';item=self.change(name,(self.app/name).read_text()+'.extra{padding:2px}')
        result=self.store.propose(self.app,self.token,'Safe CSS',[item])
        with self.assertRaises(ValueError):self.store.proposal(self.app,result['id'],{'id':'another-token'})
        (self.app/name).write_text((self.app/name).read_text()+'/* external edit */')
        with self.assertRaises(ValueError):devguard.validate_changes(self.app,[item])

    def test_apply_backup_and_rollback_do_not_touch_brand_or_execute_python(self):
        name='nascp/management.py';path=self.app/name;original=path.read_bytes();content=original.decode()+'\ndef added():return 2\n';item=self.change(name,content)
        restarts=[]
        def fail():raise ValueError('health failed')
        with self.assertRaises(ValueError):devapply.apply_changes(self.app,[item],self.root/'backup-failed',lambda:restarts.append(1),fail)
        self.assertEqual(path.read_bytes(),original);self.assertEqual(len(restarts),2)
        devapply.apply_changes(self.app,[item],self.root/'backup-ok',lambda:None,lambda:None)
        self.assertEqual(path.read_text(),content);self.assertEqual((self.root/'backup-ok'/name).read_bytes(),original)


class MCPHTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.data=Path(self.temp.name)
        self.patch=patch.multiple(server,DATA=self.data,DEMO=True);self.patch.start()
        self.salt='ab'*16;server.write_credential(self.salt,server.password_hash('test-admin-password',self.salt))
        self.agent=patch.object(server,'agent',return_value={'sites':[{'id':'nas_aaaaaaaaaa','domain':'one.test'},{'id':'nas_bbbbbbbbbb','domain':'two.test'}],'databases':[{'id':'db1','site_id':'nas_bbbbbbbbbb'}],'runtimes':[],'catalog':{}});self.mock=self.agent.start()
        self.store=mcp.Store(self.data);self.store.enable('management',True);self.store.enable('development',True)
        self.generation=server.auth_status()['generation']
        self.mgmt=self.store.create_token('management','mgmt',['nas_aaaaaaaaaa'],False,1,self.generation,{'nas_aaaaaaaaaa'})['token']
        self.dev=self.store.create_token('development','dev','*',False,1,self.generation,set())['token']
        server.SESSIONS.clear();server.ATTEMPTS.clear();mcp.RATE.clear()
        self.http=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler);self.thread=threading.Thread(target=self.http.serve_forever,daemon=True);self.thread.start();self.base='http://127.0.0.1:'+str(self.http.server_port)
    def tearDown(self):
        self.http.shutdown();self.http.server_close();self.thread.join();self.agent.stop();self.patch.stop();server.SESSIONS.clear();mcp.RATE.clear();self.temp.cleanup()
    def request(self,path='/mcp/management',message=None,token=None,headers=None,method='POST',expected=200):
        hdr={'Content-Type':'application/json','Accept':'application/json, text/event-stream'}
        if token:hdr['Authorization']='Bearer '+token
        hdr.update(headers or {})
        request=urllib.request.Request(self.base+path,data=None if message is None else json.dumps(message).encode(),headers=hdr,method=method)
        try:response=urllib.request.urlopen(request,timeout=10)
        except urllib.error.HTTPError as error:response=error
        self.assertEqual(response.status,expected);raw=response.read();return json.loads(raw) if raw else None
    def rpc(self,method='tools/list',params=None,**kw):return self.request(message={'jsonrpc':'2.0','id':1,'method':method,'params':params or {}},token=kw.pop('token',self.mgmt),**kw)

    def test_bearer_auth_mode_origin_and_transport(self):
        self.request(message={},expected=401)
        self.request(message={},token=self.dev,expected=401)
        self.rpc(headers={'Origin':'https://attacker.test'},expected=403)
        self.request(token=self.mgmt,method='GET',expected=405)
        self.rpc(headers={'Accept':'application/json'},expected=406)
        self.rpc(headers={'Content-Type':'text/plain'},expected=415)
        self.request(message=[],token=self.mgmt,expected=400)

    def test_legacy_initialize_notifications_and_scope_filtered_data(self):
        result=self.rpc('initialize',{'protocolVersion':'2025-11-25','clientInfo':{'name':'tests','version':'1'},'capabilities':{}})
        self.assertEqual(result['result']['protocolVersion'],'2025-11-25')
        self.assertEqual(result['result']['serverInfo']['version'], (Path(__file__).resolve().parents[1]/'VERSION').read_text().strip())
        self.request(message={'jsonrpc':'2.0','method':'notifications/initialized'},token=self.mgmt,expected=202)
        response=self.rpc('tools/call',{'name':'nascp_websites_list','arguments':{}})
        value=json.loads(response['result']['content'][0]['text']);self.assertEqual([s['id'] for s in value['sites']],['nas_aaaaaaaaaa']);self.assertEqual(value['databases'],[])
        definitions=self.rpc()['result']['tools'];self.assertTrue(any(t['name']=='nascp_feature_enable' for t in definitions));self.assertFalse(any(t['name'].startswith('nascp_dev_') for t in definitions))

    def test_modern_discovery_header_validation_and_tool_call(self):
        meta={'io.modelcontextprotocol/protocolVersion':'2026-07-28','io.modelcontextprotocol/clientCapabilities':{}}
        headers={'MCP-Protocol-Version':'2026-07-28','Mcp-Method':'server/discover'}
        result=self.rpc('server/discover',{'_meta':meta},headers=headers)['result'];self.assertEqual(result['resultType'],'complete');self.assertEqual(result['supportedVersions'],['2026-07-28'])
        self.assertIn('NasCP',result['_meta']['io.modelcontextprotocol/serverInfo']['name'])
        self.assertEqual(result['_meta']['io.modelcontextprotocol/serverInfo']['version'], (Path(__file__).resolve().parents[1]/'VERSION').read_text().strip())
        self.rpc('tools/list',{'_meta':meta},headers=headers,expected=400)
        headers['Mcp-Method']='tools/call';headers['Mcp-Name']='=?base64?'+base64.b64encode(b'nascp_websites_list').decode()+'?='
        response=self.rpc('tools/call',{'_meta':meta,'name':'nascp_websites_list','arguments':{}},headers=headers)
        self.assertFalse(response['result']['isError'])

    def test_no_notification_mutation_and_reset_revokes_token(self):
        self.request(message={'jsonrpc':'2.0','method':'tools/call','params':{'name':'nascp_website_toggle','arguments':{'id':'nas_aaaaaaaaaa'}}},token=self.mgmt,expected=400)
        self.mock.assert_not_called()
        server.write_credential('cd'*16,server.password_hash('reset-password-123','cd'*16))
        self.rpc(expected=401)

    def test_admin_settings_require_cookie_csrf_and_never_echo_old_token(self):
        self.request('/api/mcp',token=self.mgmt,method='GET',expected=401)
        request=urllib.request.Request(self.base+'/api/login',data=json.dumps({'username':'admin','password':'test-admin-password'}).encode(),headers={'Origin':self.base,'Content-Type':'application/json'})
        with urllib.request.urlopen(request,timeout=10) as response:cookie=response.headers['Set-Cookie'].split(';')[0];csrf=json.loads(response.read())['csrf']
        status=self.request('/api/mcp',headers={'Cookie':cookie},method='GET');self.assertNotIn(self.mgmt,json.dumps(status));self.assertNotIn(self.dev,json.dumps(status))
        self.request('/api/mcp/mode',message={'mode':'development','enabled':False},headers={'Cookie':cookie,'Origin':self.base},expected=403)
        self.request('/api/mcp/mode',message={'mode':'development','enabled':False},headers={'Cookie':cookie,'Origin':self.base,'X-CSRF-Token':csrf})
        self.rpc(token=self.dev,path='/mcp/development',expected=401)

    def test_development_mode_has_no_management_or_deploy_tools(self):
        tools=self.rpc(token=self.dev,path='/mcp/development')['result']['tools']
        self.assertEqual({t['name'] for t in tools},{'nascp_dev_policy','nascp_dev_read','nascp_dev_propose','nascp_dev_proposal','nascp_server_load'})
        result=self.rpc('tools/call',{'name':'nascp_runtime_install','arguments':{'kind':'node','version':'26'}},token=self.dev,path='/mcp/development')
        self.assertTrue(result['result']['isError']);self.mock.assert_not_called()
