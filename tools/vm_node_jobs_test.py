"""Real HTTPS Node live-output regression using a disposable login and website; no production credentials."""
import argparse
import hashlib
import http.cookiejar
import json
import os
from pathlib import Path
import pwd
import secrets
import shutil
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.request
import urllib.error
import ipaddress

sys.path.insert(0,'/opt/nascp')
from nascp import server, agent, filemanager


def main(host):
    if os.geteuid()!=0 or ipaddress.ip_address(host).is_loopback:raise SystemExit('Use root and the non-loopback VM IP.')
    before=agent.load()['sites'];auth=hashlib.sha256(Path('/var/lib/nascp/auth.sqlite3').read_bytes()).hexdigest()
    temp=Path(tempfile.mkdtemp(prefix='nascp-node-jobs-test-',dir='/var/lib'));account=pwd.getpwnam('nascp');os.chown(temp,account.pw_uid,account.pw_gid)
    password=secrets.token_urlsafe(32);salt=secrets.token_hex(16);old=server.DATA;server.DATA=temp;server.write_credential(salt,server.password_hash(password,salt));server.DATA=old
    base='https://'+host+':4910';context=ssl.create_default_context(cafile='/etc/nascp/panel.crt')
    opener=urllib.request.build_opener(urllib.request.HTTPSHandler(context=context),urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    csrf='';process=None;site=None;log=tempfile.TemporaryFile()
    def request(path,payload=None,expected=200):
        headers={'Origin':base,'Content-Type':'application/json','X-CSRF-Token':csrf}
        req=urllib.request.Request(base+path,data=None if payload is None else json.dumps(payload).encode(),headers=headers)
        try:response=opener.open(req,timeout=30)
        except urllib.error.HTTPError as error:response=error
        data=response.read()
        assert response.status==expected,(response.status,data[:500])
        return json.loads(data)
    def job(payload):
        key=request('/api/action',payload,202)['job']
        deadline=time.monotonic()+60
        while time.monotonic()<deadline:
            item=next(j for j in request('/api/state')['jobs'] if j['id']==key)
            if item['status']=='error':raise RuntimeError(item)
            if item['status']=='done':return item
            time.sleep(.2)
        raise TimeoutError(payload['op'])
    def action(op,**data):return request('/api/action',{'op':op,'id':site['id'],**data})
    try:
        process=subprocess.Popen(['runuser','-u','nascp','--','env','NASCP_DATA='+str(temp),'/usr/bin/python3','-I','/opt/nascp/nascp/server.py','--listen','0.0.0.0','--port','4910','--https'],stdout=log,stderr=log)
        for _ in range(80):
            try:request('/api/session');break
            except OSError:time.sleep(.1)
        csrf=request('/api/login',{'username':'admin','password':password})['csrf']
        version=next(r['version'] for r in request('/api/state')['runtimes'] if r['kind']=='node' and int(r['version'])>=22)
        domain='node-jobs-'+secrets.token_hex(5)+'.example.test'
        job({'op':'create','domain':domain,'runtime':'node','version':version})
        site=next(s for s in request('/api/state')['sites'] if s['domain']==domain)
        assert site['node_running'] is False
        home=Path('/srv/nascp')/site['id'];unit='nascp-'+site['id']
        def stopped():
            assert subprocess.run(['systemctl','is-active','--quiet',unit]).returncode!=0
            assert request('/api/action',{'op':'website_detail','id':site['id']})['node_state'] in ('inactive','failed')
        stopped()
        package={'name':'nascp-live-fixture','version':'1.0.0','private':True,'scripts':{
            'preinstall':"node -e \"console.log('INSTALL-LIVE-1');setTimeout(()=>console.log('INSTALL-LIVE-2'),2200)\"",
            'build':"node -e \"console.log('BUILD-LIVE-1');setTimeout(()=>console.log('BUILD-LIVE-2'),2200)\"",
            'start':'node app.js'}}
        action('write',path='public/package.json',content=json.dumps(package))
        def live(op,marker,fail=False):
            key=request('/api/action',{'op':op,'id':site['id'],'packages':[]},202)['job']
            url=base+'/api/jobs/'+key+'/stream';seen=False;last=None
            with opener.open(urllib.request.Request(url,headers={'Origin':base}),timeout=30) as response:
                for line in response:
                    current=json.loads(line);last=current
                    if marker in current.get('log','') and current['status']=='running':
                        seen=True
                        # A second HTTPS connection is served while the live stream remains open.
                        request('/api/notifications/read-all',{})
                        assert next(j for j in request('/api/state')['jobs'] if j['id']==key)['read'] is False
            assert seen,'No output observed before process completion'
            assert last['status']==('error' if fail else 'done'),last
            assert 'Proses dimulai' not in last.get('log','')
            import sqlite3
            with sqlite3.connect(temp/'notifications.sqlite3') as db:
                stored=json.loads(db.execute('select data from jobs where id=?',(key,)).fetchone()[0])
            assert ('log' in stored) is fail,stored
            request('/api/jobs/'+key+'/close',{})
            value=request('/api/jobs/'+key)
            assert bool(value.get('log')) is fail
            stopped()
            return key
        live('node_install','INSTALL-LIVE-1')
        live('node_build','BUILD-LIVE-1')
        print('PASS install and build stream output before completion; normal logs never persisted; app stays stopped.',flush=True)
        package['scripts']['build']="node -e \"console.log('BUILD-FAIL-LIVE');setTimeout(()=>{console.error('EXPECTED-FAILURE');process.exit(7)},1500)\""
        action('write',path='public/package.json',content=json.dumps(package))
        error=live('node_build','BUILD-FAIL-LIVE',True)
        assert 'EXPECTED-FAILURE' in request('/api/jobs/'+error)['log']
        request('/api/notifications/read-all',{})
        assert all(j['read'] for j in request('/api/state')['jobs'] if j['status'] in ('done','error'))
        for route in ('/databases','/websites','/settings','/notifications','/website/'+site['id']+'/app'):
            with opener.open(base+route,timeout=10) as response:
                assert response.status==200 and b'href="/databases"' in response.read()
        # File permission isolation: publicly readable OS paths are expected; private data is denied.
        targets=['/root','/etc/shadow','/var/lib/nascp','/var/lib/nascp-agent']+[str(Path('/srv/nascp')/old['id']) for old in before]
        for target in targets:
            command=['runuser','-u',site['id'],'--','test','-r',target]
            assert subprocess.run(command).returncode!=0,target
        job({'op':'node_control','id':site['id'],'command':'start'})
        assert subprocess.run(['systemctl','is-active','--quiet',unit]).returncode==0
        job({'op':'node_control','id':site['id'],'command':'stop'})
        stopped()
        print('PASS failure logs retained, mark-all skips active jobs, page URLs work, private VPS/cross-site access denied; explicit Start/Stop works.',flush=True)
    finally:
        if site:
            job({'op':'website_delete','id':site['id'],'confirm':site['domain'],'delete_databases':True})
        if process:process.terminate();process.wait(timeout=15)
        log.close();shutil.rmtree(temp)
    assert agent.load()['sites']==before
    assert hashlib.sha256(Path('/var/lib/nascp/auth.sqlite3').read_bytes()).hexdigest()==auth
    print('VM_NODE_JOBS_TEST_OK — fixture removed, production websites and password unchanged.',flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--host',required=True);args=parser.parse_args();main(args.host)
