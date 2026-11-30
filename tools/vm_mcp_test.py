"""Disposable real HTTPS MCP test. Production tokens/auth/branding stay unchanged."""
import argparse
import hashlib
import http.client
import http.cookiejar
import json
import os
from pathlib import Path
import pwd
import secrets
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import ipaddress

sys.path.insert(0,'/opt/nascp')
from nascp import server,agent,devguard,devapply


def main(host):
    if os.geteuid()!=0 or ipaddress.ip_address(host).is_loopback:raise SystemExit('Use root and the non-loopback test VM IP.')
    initial=agent.load();auth_hash=hashlib.sha256(Path('/var/lib/nascp/auth.sqlite3').read_bytes()).hexdigest()
    original_css=Path('/opt/nascp/static/style.css').read_bytes()
    directory=Path(tempfile.mkdtemp(prefix='nascp-mcp-test-',dir='/var/lib'));account=pwd.getpwnam('nascp');os.chown(directory,account.pw_uid,account.pw_gid)
    password=secrets.token_urlsafe(28);salt=secrets.token_hex(16);previous=server.DATA;server.DATA=directory;server.write_credential(salt,server.password_hash(password,salt));server.DATA=previous
    process=None;fixture=None;log=tempfile.TemporaryFile();base='https://'+host+':4910';context=ssl.create_default_context(cafile='/etc/nascp/panel.crt')
    jar=http.cookiejar.CookieJar();opener=urllib.request.build_opener(urllib.request.HTTPSHandler(context=context),urllib.request.HTTPCookieProcessor(jar));csrf='';request_id=0
    def request(path,payload=None,expected=200,token=None,mode=None,headers=None):
        hdr={'Origin':base,'Content-Type':'application/json','X-CSRF-Token':csrf,'Accept':'application/json, text/event-stream'}
        if token:hdr['Authorization']='Bearer '+token
        hdr.update(headers or {})
        request=urllib.request.Request(base+path,data=None if payload is None else json.dumps(payload).encode(),headers=hdr)
        try:response=opener.open(request,timeout=30)
        except urllib.error.HTTPError as error:response=error
        raw=response.read()
        if response.status!=expected:raise RuntimeError(path+': HTTP '+str(response.status)+' '+raw[:500].decode(errors='replace'))
        return json.loads(raw) if raw else None
    def rpc(token,mode,method,params=None,modern=False,expected=200):
        nonlocal request_id
        request_id+=1;params=dict(params or {});headers={'MCP-Protocol-Version':'2026-07-28' if modern else '2025-11-25'}
        if modern:
            params['_meta']={'io.modelcontextprotocol/protocolVersion':'2026-07-28','io.modelcontextprotocol/clientCapabilities':{}}
            headers['Mcp-Method']=method
            if method=='tools/call':headers['Mcp-Name']=params['name']
        return request('/mcp/'+mode,{'jsonrpc':'2.0','id':request_id,'method':method,'params':params},expected=expected,token=token,headers=headers)
    def tool(token,name,args=None,mode='management',error=False):
        result=rpc(token,mode,'tools/call',{'name':'nascp_'+name,'arguments':args or {}})
        if 'error' in result:raise RuntimeError(str(result['error']))
        result=result['result'];assert bool(result.get('isError')) is error,result
        return result['content'][0]['text'] if error else json.loads(result['content'][0]['text'])
    def job(token,result):
        key=result['job'];deadline=time.monotonic()+90
        while time.monotonic()<deadline:
            value=tool(token,'job_status',{'job_id':key})
            if value['status']=='error':raise RuntimeError(value.get('error','job failed'))
            if value['status']=='done':return value
            time.sleep(.7)
        raise TimeoutError('MCP job timeout')
    try:
        process=subprocess.Popen(['runuser','-u','nascp','--','env','NASCP_DATA='+str(directory),'/usr/bin/python3','-I','/opt/nascp/nascp/server.py','--listen','0.0.0.0','--port','4910','--https'],stdout=log,stderr=log)
        for _ in range(60):
            try:request('/api/session');break
            except OSError:time.sleep(.1)
        csrf=request('/api/login',{'username':'admin','password':password})['csrf']
        status=request('/api/mcp');assert status['modes']=={'development':False,'management':False}
        request('/mcp/management',{'jsonrpc':'2.0','id':1,'method':'tools/list'},expected=401)
        for mode in ('management','development'):request('/api/mcp/mode',{'mode':mode,'enabled':True})
        global_token=request('/api/mcp/token',{'mode':'management','name':'MCP VM test global','scope':'*','destructive':True,'days':1})
        developer=request('/api/mcp/token',{'mode':'development','name':'MCP VM test development','days':1})
        global_raw=global_token['token'];dev_raw=developer['token']
        assert rpc(global_raw,'management','initialize',{'protocolVersion':'2025-11-25','capabilities':{},'clientInfo':{'name':'NasCP VM test','version':'1'}})['result']['protocolVersion']=='2025-11-25'
        modern=rpc(dev_raw,'development','server/discover',modern=True)['result'];assert modern['resultType']=='complete' and '2026-07-28' in modern['supportedVersions']
        rpc(dev_raw,'management','tools/list',expected=401)
        print('PASS real HTTPS MCP legacy initialize / modern discovery, owner settings and mode-separated bearer tokens',flush=True)
        for raw,mode in ((global_raw,'management'),(dev_raw,'development')):
            observed=tool(raw,'server_load',mode=mode)
            assert observed['command']=='top -b -n 1 -w 160' and observed['top'].startswith('top -') and len(observed['load_average'])==3
        print('PASS real authenticated Management/Development top snapshots with timestamps.',flush=True)
        domain='mcp-'+secrets.token_hex(6)+'.nascp.test'
        job(global_raw,tool(global_raw,'website_create',{'domain':domain,'runtime':'static'}))
        fixture=next(site for site in agent.load()['sites'] if site['domain']==domain)
        scoped=request('/api/mcp/token',{'mode':'management','name':'MCP VM test scoped','scope':[fixture['id']],'days':1});scoped_raw=scoped['token']
        assert [s['id'] for s in tool(scoped_raw,'websites_list')['sites']]==[fixture['id']]
        other=next(site for site in initial['sites'])
        tool(scoped_raw,'website_toggle',{'id':other['id']},error=True)
        tool(scoped_raw,'feature_enable',{'feature':'pm2'},error=True)
        tool(scoped_raw,'website_delete',{'id':fixture['id'],'confirm':domain},error=True)
        tool(scoped_raw,'file_action',{'id':fixture['id'],'operation':'read','path':'../../etc/shadow'},error=True)
        tool(scoped_raw,'file_action',{'id':fixture['id'],'operation':'mkdir','path':'public/mcp-test'})
        tool(scoped_raw,'file_action',{'id':fixture['id'],'operation':'write','path':'public/mcp-test/probe.txt','content':'NasCP MCP real file test'})
        assert tool(scoped_raw,'file_action',{'id':fixture['id'],'operation':'read','path':'public/mcp-test/probe.txt'})=='NasCP MCP real file test'
        connection=http.client.HTTPConnection(host,80,timeout=10);connection.request('GET','/mcp-test/probe.txt',headers={'Host':domain});response=connection.getresponse();assert response.status==200 and response.read()==b'NasCP MCP real file test';connection.close()
        assert (Path('/srv/nascp')/fixture['id']/'public/mcp-test/probe.txt').stat().st_uid==pwd.getpwnam(fixture['id']).pw_uid
        feature=tool(global_raw,'feature_enable',{'feature':'pm2'});job(global_raw,feature)
        tool(scoped_raw,'job_status',{'job_id':feature['job']},error=True)
        assert any(j['id']==feature['job'] for j in request('/api/state')['jobs'])
        print('PASS MCP website creation, UID-scoped real files, feature activation, notifications and scope/destructive/job ownership guards',flush=True)
        css=tool(dev_raw,'dev_read',{'path':'static/style.css'},mode='development')
        proposal=tool(dev_raw,'dev_propose',{'summary':'NasCP MCP staging fixture','changes':[{'path':'static/style.css','base_sha256':css['sha256'],'content':css['content']+'\n/* MCP staging fixture */\n'}]},mode='development')
        page=tool(dev_raw,'dev_read',{'path':'static/index.html'},mode='development')
        tool(dev_raw,'dev_propose',{'summary':'Reject rebranding','changes':[{'path':'static/index.html','base_sha256':page['sha256'],'content':page['content'].replace('NasCP','OtherPanel')}]},mode='development',error=True)
        tool(dev_raw,'dev_read',{'path':'/etc/shadow'},mode='development',error=True)
        tool(dev_raw,'runtime_install',{'kind':'node','version':'26'},mode='development',error=True)
        assert Path('/opt/nascp/static/style.css').read_bytes()==original_css
        reviewed=devguard.load_reviewed(directory,proposal['id'],proposal['digest']);devguard.validate_changes(Path('/opt/nascp'),reviewed['changes'])
        clone=directory/'root-review-fixture';(clone/'static').mkdir(parents=True,mode=0o755);(clone/'static/style.css').write_bytes(original_css);(clone/'static/style.css').chmod(0o644)
        def fail():raise ValueError('test health failure')
        try:devapply.apply_changes(clone,reviewed['changes'],directory/'backup-failed',lambda:None,fail)
        except ValueError:pass
        else:raise AssertionError('Expected health rollback')
        assert (clone/'static/style.css').read_bytes()==original_css
        devapply.apply_changes(clone,reviewed['changes'],directory/'backup-applied',lambda:None,lambda:None)
        assert (clone/'static/style.css').read_text().endswith('/* MCP staging fixture */\n')
        request('/api/mcp/discard',{'id':proposal['id']})
        print('PASS development staging, branding/path/mode rejection, exact-digest root review and fixture apply/backup/rollback; live branding unchanged',flush=True)
        # Exercise the shipped bridge as a real MCP stdio client (TLS verified).
        requests=[{'jsonrpc':'2.0','id':1,'method':'initialize','params':{'protocolVersion':'2025-11-25','capabilities':{},'clientInfo':{'name':'bridge-test','version':'1'}}},{'jsonrpc':'2.0','id':2,'method':'tools/list','params':{}}]
        bridge=subprocess.run(['/usr/bin/python3','/root/nascp-0.11.0/bin/nascp_mcp_stdio'],input=''.join(json.dumps(r)+'\n' for r in requests),text=True,capture_output=True,timeout=30,env={**os.environ,'NASCP_MCP_URL':base+'/mcp/development','NASCP_MCP_TOKEN':dev_raw,'NASCP_MCP_CA':'/etc/nascp/panel.crt'})
        assert bridge.returncode==0,bridge.stderr
        results=[json.loads(line) for line in bridge.stdout.splitlines()];assert results[0]['result']['serverInfo']['name']=='NasCP Development' and len(results[1]['result']['tools'])==5
        assert dev_raw not in bridge.stdout+bridge.stderr
        job(global_raw,tool(global_raw,'website_delete',{'id':fixture['id'],'confirm':domain,'delete_databases':False}));fixture=None
        listed=request('/api/mcp');raw=json.dumps(listed)
        for secret in (global_raw,dev_raw,scoped_raw):assert secret not in raw and secret.encode() not in (directory/'mcp.sqlite3').read_bytes()
        request('/api/mcp/revoke',{'id':developer['id']});rpc(dev_raw,'development','tools/list',expected=401)
        request('/api/mcp/mode',{'mode':'management','enabled':False});rpc(global_raw,'management','tools/list',expected=401)
        request('/api/mcp/mode',{'mode':'management','enabled':True});rpc(global_raw,'management','tools/list')
        server.DATA=directory;salt=secrets.token_hex(16);server.write_credential(salt,server.password_hash(secrets.token_urlsafe(28),salt));server.DATA=previous
        rpc(global_raw,'management','tools/list',expected=401)
        assert hashlib.sha256(Path('/var/lib/nascp/auth.sqlite3').read_bytes()).hexdigest()==auth_hash
        assert agent.load()['sites']==initial['sites'] and Path('/opt/nascp/static/style.css').read_bytes()==original_css
        print('PASS shipped stdio bridge, token hash storage/revoke/mode disable/password-generation revocation',flush=True)
        print('VM_MCP_TEST_OK — production websites/auth/branding unchanged',flush=True)
    finally:
        server.DATA=previous
        if process:
            subprocess.run(['pkill','-TERM','-P',str(process.pid)],capture_output=True);process.terminate()
            try:process.wait(timeout=10)
            except subprocess.TimeoutExpired:process.kill();process.wait()
        if fixture:
            result=agent.execute({'op':'website_delete','id':fixture['id'],'confirm':fixture['domain'],'delete_databases':True})
            if 'error' in result:raise RuntimeError('MCP fixture cleanup failed: '+result['error'])
        log.close();shutil.rmtree(directory)
        print('MCP_CLEANUP_OK',flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--host',required=True);main(parser.parse_args().host)
