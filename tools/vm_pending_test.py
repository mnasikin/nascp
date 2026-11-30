"""Real HTTPS Node live-output regression using a disposable login and website; no production credentials."""
import argparse
import hashlib
import http.cookiejar
import http.client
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


from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
class S3Server(ThreadingHTTPServer):pass
class S3Handler(BaseHTTPRequestHandler):
    objects={}
    def log_message(self,*args):pass
    def reply(self,code,body=b'',extra=None):
        self.send_response(code)
        for key,value in {'Content-Length':str(len(body)),**(extra or {})}.items():self.send_header(key,value)
        self.end_headers()
        if self.command!='HEAD':self.wfile.write(body)
    def do_HEAD(self):
        path=self.path.split('?')[0]
        if path.rstrip('/')=='/bucket':return self.reply(200)
        if path in self.objects:
            body=self.objects[path];return self.reply(200,b'',{'Content-Length':str(len(body)),'ETag':'"'+hashlib.md5(body).hexdigest()+'"','Last-Modified':'Sun, 29 Nov 2026 00:00:00 GMT'})
        self.reply(404)
    def do_GET(self):self.reply(200,b'<LocationConstraint xmlns="http://s3.amazonaws.com/doc/2006-03-01/"/>')
    def do_PUT(self):
        body=self.rfile.read(int(self.headers.get('Content-Length','0')));self.objects[self.path.split('?')[0]]=body
        self.reply(200,extra={'ETag':'"'+hashlib.md5(body).hexdigest()+'"'})
    def do_DELETE(self):self.objects.pop(self.path.split('?')[0],None);self.reply(204)

class ProviderServer(ThreadingHTTPServer):pass
class ProviderHandler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_POST(self):
        value=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        assert 'fixture-api-secret' in (self.headers.get('Authorization','')+self.headers.get('x-api-key','')+self.headers.get('x-goog-api-key',''))
        raw=json.dumps(value);inspecting='inspect runtime' in raw;observed='Read-only observations' in raw
        name='nascp_server_info' if inspecting else 'nascp_website_create'
        arguments={} if inspecting else {'domain':'proposed.example.test','runtime':'php','database':{'name':'ai_database','password':'fixture-database-password-123'}}
        calls=not(inspecting and observed);text='inspected runtime' if not calls else 'Review this proposal'
        if self.path.endswith('/chat/completions'):
            message={'content':text}
            if calls:message['tool_calls']=[{'id':'call1','type':'function','function':{'name':name,'arguments':json.dumps(arguments)}}]
            result={'choices':[{'message':message}]}
        elif self.path.endswith('/messages'):
            result={'content':[{'type':'text','text':text}]+([{'type':'tool_use','id':'call1','name':name,'input':arguments}] if calls else [])}
        else:result={'candidates':[{'content':{'parts':[{'text':text}]+([{'functionCall':{'name':name,'args':arguments}}] if calls else [])}}]}
        body=json.dumps(result).encode();self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)


def main(host):
    if os.geteuid()!=0 or ipaddress.ip_address(host).is_loopback:raise SystemExit('Use root and the non-loopback VM IP.')
    before=agent.load()['sites'];auth=hashlib.sha256(Path('/var/lib/nascp/auth.sqlite3').read_bytes()).hexdigest()
    temp=Path(tempfile.mkdtemp(prefix='nascp-pending-test-',dir='/var/lib'));account=pwd.getpwnam('nascp');os.chown(temp,account.pw_uid,account.pw_gid)
    password=secrets.token_urlsafe(32);salt=secrets.token_hex(16);old=server.DATA;server.DATA=temp;server.write_credential(salt,server.password_hash(password,salt));server.DATA=old
    base='https://'+host+':4910';context=ssl.create_default_context(cafile='/etc/nascp/panel.crt')
    opener=urllib.request.build_opener(urllib.request.HTTPSHandler(context=context),urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    csrf='';process=None;site=None;provider=None;webdav=None;s3=None;log=tempfile.TemporaryFile()
    config_paths=[Path('/var/lib/nascp-agent/backups.json'),Path('/var/lib/nascp-agent/backup-rclone.conf'),Path('/etc/systemd/system/nascp-backup.timer.d/schedule.conf')]
    saved_configs={str(p):p.read_bytes() if p.exists() else None for p in config_paths}
    timer_enabled=subprocess.run(['systemctl','is-enabled','--quiet','nascp-backup.timer']).returncode==0
    def request(path,payload=None,expected=200):
        headers={'Origin':base,'Content-Type':'application/json','X-CSRF-Token':csrf}
        req=urllib.request.Request(base+path,data=None if payload is None else json.dumps(payload).encode(),headers=headers)
        try:response=opener.open(req,timeout=30)
        except urllib.error.HTTPError as error:response=error
        data=response.read()
        assert response.status==expected,(response.status,data[:500])
        return json.loads(data)
    def job(payload,fail=False):
        key=request('/api/action',payload,202)['job']
        deadline=time.monotonic()+900
        while time.monotonic()<deadline:
            item=next(j for j in request('/api/state')['jobs'] if j['id']==key)
            if item['status']=='error':
                if fail:return item
                raise RuntimeError(item)
            if item['status']=='done':
                assert not fail,'Expected backup upload failure';return item
            time.sleep(.2)
        raise TimeoutError(payload['op'])
    def action(op,**data):return request('/api/action',{'op':op,'id':site['id'],**data})
    try:
        process=subprocess.Popen(['runuser','-u','nascp','--','env','NASCP_DATA='+str(temp),'SSL_CERT_FILE=/etc/nascp/panel.crt','/usr/bin/python3','-I','/opt/nascp/nascp/server.py','--listen','0.0.0.0','--port','4910','--https'],stdout=log,stderr=log)
        for _ in range(80):
            try:request('/api/session');break
            except OSError:time.sleep(.1)
        csrf=request('/api/login',{'username':'admin','password':password})['csrf']
        # Real WordPress provisioning and login, using an installed stable PHP runtime.
        php=next(r['version'] for r in request('/api/state')['runtimes'] if r['kind']=='php' and r['version']=='8.4')
        domain='pending-'+secrets.token_hex(5)+'.example.test'
        wp_password=secrets.token_urlsafe(24)
        job({'op':'create','domain':domain,'runtime':'php','version':php,'wordpress':{'title':'NasCP integration fixture','admin':'fixture-owner','email':'owner@example.test','password':wp_password}})
        site=next(s for s in request('/api/state')['sites'] if s['domain']==domain)
        assert site['wordpress']['status']=='installed',site
        home=Path('/srv/nascp')/site['id'];database=next(d for d in agent.load()['databases'] if d['site_id']==site['id'])
        assert (home/'public/wp-config.php').stat().st_mode&0o777==0o600
        assert wp_password not in Path('/var/lib/nascp-agent/state.json').read_text()
        deadline=time.monotonic()+15
        while True:
            conn=http.client.HTTPConnection(host,80,timeout=30);conn.request('GET','/',headers={'Host':domain});response=conn.getresponse();body=response.read();conn.close()
            if response.status==200 and b'NasCP integration fixture' in body:break
            if time.monotonic()>deadline:raise AssertionError((response.status,body[:200]))
            time.sleep(.3)
        conn=http.client.HTTPConnection(host,80,timeout=30);conn.request('GET','/wp-login.php',headers={'Host':domain});response=conn.getresponse();assert response.status==200;response.read();conn.close()
        result=subprocess.run(['su','-l',site['id'],'-c','cd public && wp core is-installed && wp option get siteurl'],capture_output=True,text=True,timeout=40)
        assert result.returncode==0 and 'http://'+domain in result.stdout,result.stderr
        print('PASS real WordPress core install, linked database, private config, persistent SSH wp command and HTTP via VM IP.',flush=True)
        # File-manager exclusions and actual file/database backup.
        action('mkdir',path='public/node_modules');action('create_file',path='public/node_modules/skip.txt',content='exclude-me')
        action('mkdir',path='public/.next');action('create_file',path='public/.next/skip.txt',content='exclude-me')
        action('create_file',path='private/backup-include.txt',content='BACKUP-INCLUDE-EXACT')
        request('/api/action',{'op':'backup_site_settings','id':site['id'],'enabled':True,'files':True,'databases':True,'exclude':['node_modules','.next'],'custom_exclude':[]})
        job({'op':'backup_run','id':site['id']})
        info=request('/api/backups');record=next(x for x in info['backups'] if x['site_id']==site['id'])
        import tarfile,gzip
        archive=Path('/nascp-backup')/site['id']/(record['id']+'.tar.gz')
        assert archive.stat().st_uid==0 and archive.stat().st_mode&0o777==0o600
        with tarfile.open(archive,'r:gz') as package:
            names=package.getnames();assert 'files/private/backup-include.txt' in names
            assert not any('/node_modules/' in n or '/.next/' in n for n in names)
            dump=package.extractfile('databases/'+database['name']+'.sql.gz').read()
            assert b'wp_options' in gzip.decompress(dump)
        with opener.open(base+'/api/backups/download?'+__import__('urllib.parse',fromlist=['urlencode']).urlencode({'id':site['id'],'backup':record['id']}),timeout=30) as response:
            assert hashlib.sha256(response.read()).digest()==hashlib.sha256(archive.read_bytes()).digest()
        request('/api/action',{'op':'backup_settings','enabled':False,'retention_days':7,'time':'03:30','timezone':'Asia/Makassar','remote_enabled':False,'path':'/tmp/not-allowed'},400)
        assert subprocess.run(['runuser','-u',site['id'],'--','test','-r','/nascp-backup']).returncode!=0
        print('PASS real private backup archive, linked SQL dump, exclusion checkboxes, authenticated download and immutable path rejection.',flush=True)
        # Remote package and native GUI rclone wizard. No external account is used.
        if not request('/api/backups')['rclone_installed']:job({'op':'backup_rclone_setup'})
        print('RCLONE_READY',flush=True)
        remote_dir=temp/'remote';remote_dir.mkdir();os.chown(remote_dir,account.pw_uid,account.pw_gid)
        webdav=subprocess.Popen(['runuser','-u','nascp','--','rclone','serve','webdav',str(remote_dir),'--addr',host+':4913','--user','fixture','--pass','fixture-remote-password','--config','/dev/null','--cache-dir',str(temp/'rclone-cache')],stdout=log,stderr=log)
        time.sleep(1)
        def configure_remote(backend,answers):
            value=request('/api/action',{'op':'backup_remote_start','name':'fixture-'+backend,'backend':backend,'path':'bucket' if backend=='s3' else 'copies'})
            for _ in range(40):
                if value['done']:return value['id']
                name=value['question']['name'];answer=answers.get(name,value['question']['default'])
                value=request('/api/action',{'op':'backup_remote_step','remote':value['id'],'answer':str(answer)})
            raise RuntimeError('Wizard did not finish: '+backend)
        remote=configure_remote('webdav',{'url':'http://'+host+':4913','vendor':'other','user':'fixture','pass':'fixture-remote-password','bearer_token':''})
        job({'op':'backup_remote_test','remote':remote})
        # Native FTP configuration questions, without an external FTP account.
        ftp=configure_remote('ftp',{'host':host,'port':'4915','user':'fixture','pass':'fixture-remote-password','tls':'false','explicit_tls':'false'})
        request('/api/action',{'op':'backup_remote_remove','remote':ftp})
        # S3-compatible signing and object operations against a local fixture endpoint.
        s3=S3Server((host,4914),S3Handler);__import__('threading').Thread(target=s3.serve_forever,daemon=True).start()
        s3remote=configure_remote('s3',{'provider':'Other','access_key_id':'fixture-access','secret_access_key':'fixture-secret','region':'us-east-1','endpoint':'http://'+host+':4914','location_constraint':'','acl':'private','server_side_encryption':'','sse_kms_key_id':''})
        job({'op':'backup_remote_test','remote':s3remote})
        request('/api/action',{'op':'backup_remote_remove','remote':s3remote})
        request('/api/action',{'op':'backup_settings','enabled':True,'retention_days':7,'time':'03:30','timezone':'Asia/Makassar','remote_enabled':True})
        assert subprocess.run(['systemctl','is-enabled','--quiet','nascp-backup.timer']).returncode==0
        job({'op':'backup_run','id':site['id']})
        remote_record=next(x for x in request('/api/backups')['backups'] if x['site_id']==site['id'])
        assert remote_record['uploaded']==[remote]
        copied=next(remote_dir.rglob(remote_record['id']+'.tar.gz'));assert copied.read_bytes()==(Path('/nascp-backup')/site['id']/(remote_record['id']+'.tar.gz')).read_bytes()
        # Exercise actual systemd scheduling entry, plus local/remote retention using aged metadata.
        metadata=Path('/nascp-backup')/site['id']/(remote_record['id']+'.json');value=json.loads(metadata.read_text());value['created']=int(time.time())-10*86400;metadata.write_text(json.dumps(value))
        config_path=Path('/var/lib/nascp-agent/backups.json');cfg=json.loads(config_path.read_text())
        for old in cfg['remote_history']:
            if old['id']==remote_record['id']:old['created']=int(time.time())-10*86400
        config_path.write_text(json.dumps(cfg));config_path.chmod(0o600)
        untouched=remote_dir/'unrelated.txt';untouched.write_text('keep unrelated remote files')
        subprocess.run(['systemctl','start','nascp-backup.service'],check=True)
        assert not copied.exists() and not metadata.exists() and untouched.exists()
        assert any(j.get('scheduled') and domain in j['label'] and j['status']=='done' for j in request('/api/state')['jobs'])
        print('PASS real rclone GUI WebDAV/FTP/S3 configuration, signed S3 test upload/delete, exact WebDAV archive copy, systemd schedule, local/remote retention and unrelated-file preservation.',flush=True)
        webdav.terminate();webdav.wait(timeout=15);webdav=None
        job({'op':'backup_run','id':site['id']},fail=True)
        failed=next(x for x in request('/api/backups')['backups'] if x['site_id']==site['id'])
        assert failed['remote_errors'] and (Path('/nascp-backup')/site['id']/(failed['id']+'.tar.gz')).exists()
        request('/api/action',{'op':'backup_settings','enabled':False,'retention_days':7,'time':'03:30','timezone':'Asia/Makassar','remote_enabled':False})
        print('PASS remote failure retains completed local backup.',flush=True)

        # Deterministic provider fixtures use HTTPS on the VM IP, not external credentials.
        provider=ProviderServer((host,4912),ProviderHandler);provider_context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);provider_context.load_cert_chain('/etc/nascp/panel.crt','/etc/nascp/panel.key');provider.socket=provider_context.wrap_socket(provider.socket,server_side=True)
        import threading
        provider_thread=threading.Thread(target=provider.serve_forever,daemon=True);provider_thread.start()
        options={'enabled':True,'provider':'openai','base_url':'https://'+host+':4912/v1','model':'fixture-model','api_key':'fixture-api-secret','destructive':False,'files':False}
        request('/api/nasai/config',options,400)
        request('/api/mcp/mode',{'mode':'management','enabled':True})
        for kind in ('openai','anthropic','gemini'):
            request('/api/nasai/config',{**options,'provider':kind})
            public=request('/api/nasai');assert public['enabled'] and 'api_key' not in public
            reply=request('/api/nasai/chat',{'messages':[{'role':'user','content':'inspect runtime'}]})
            assert 'inspected' in reply['reply'],reply
            result=request('/api/nasai/chat',{'messages':[{'role':'user','content':'propose new website'}]})
            assert result['actions'] and result['actions'][0]['name']=='nascp_website_create'
            request('/api/nasai/action',{'id':result['actions'][0]['id'],'approve':False})
        request('/api/mcp/mode',{'mode':'management','enabled':False});assert not request('/api/nasai')['enabled']
        request('/api/nasai/config',options,400)
        request('/api/mcp/mode',{'mode':'management','enabled':True});assert not request('/api/nasai')['enabled']
        print('PASS HTTPS OpenAI/Anthropic/Gemini adapters, Management read tools, pending mutation rejection, secret masking and mandatory Management activation.',flush=True)
        for route in ('/website/'+site['id']+'/files','/website/'+site['id']+'/backup','/backups','/mcp','/ai-assistant'):
            with opener.open(base+route,timeout=30) as response:assert response.status==200
        Path('/var/log/nginx/nascp-'+site['id']+'.error.log').write_text(''.join('log-fixture-'+str(n)+' long website log line for scroll testing\n' for n in range(500)))
        client={'base':base,'password':password,'site':site['id'],'domain':domain,'node':next((x['id'] for x in before if x['runtime']=='node'),'')}
        ui=Path('/root/nascp-v014-ui.json');ui.write_text(json.dumps(client));ui.chmod(0o600)
        print('READY_UI_TEST',flush=True)
        deadline=time.monotonic()+9000
        while not Path('/root/nascp-v014-ui.done').exists() and time.monotonic()<deadline:time.sleep(1)
        assert Path('/root/nascp-v014-ui.done').exists(),'Browser test did not finish'
    finally:
        if site is None and 'domain' in locals():site=next((x for x in agent.load()['sites'] if x['domain']==domain),None)
        if webdav:webdav.terminate();webdav.wait(timeout=15)
        if s3:s3.shutdown();s3.server_close()
        subprocess.run(['systemctl','disable','--now','nascp-backup.timer'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        if provider:provider.shutdown();provider.server_close()
        if site:
            job({'op':'website_delete','id':site['id'],'confirm':site['domain'],'delete_databases':True})
        if site:
            shutil.rmtree(Path('/nascp-backup')/site['id'],ignore_errors=True)
        Path('/root/nascp-v014-ui.json').unlink(missing_ok=True);Path('/root/nascp-v014-ui.done').unlink(missing_ok=True)
        if process:process.terminate();process.wait(timeout=15)
        log.close();shutil.rmtree(temp)
        for name,content in saved_configs.items():
            path=Path(name)
            if content is None:path.unlink(missing_ok=True)
            else:path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(content);path.chmod(0o644 if '/etc/' in name else 0o600)
        subprocess.run(['systemctl','daemon-reload'],check=True)
        if timer_enabled:subprocess.run(['systemctl','enable','--now','nascp-backup.timer'],check=True)
    assert agent.load()['sites']==before
    assert hashlib.sha256(Path('/var/lib/nascp/auth.sqlite3').read_bytes()).hexdigest()==auth
    print('VM_PENDING_TEST_OK — fixture removed, production websites and password unchanged.',flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--host',required=True);args=parser.parse_args();main(args.host)
