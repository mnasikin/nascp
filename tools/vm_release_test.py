"""Real VM SSL/database/security tests with disposable panel credentials and websites."""
import argparse
import base64
import hashlib
import http.client
import http.cookiejar
import ipaddress
import json
import os
from pathlib import Path
import pty
import pwd
import secrets
import shutil
import socket
import sqlite3
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

sys.path.insert(0, '/opt/nascp')
from nascp import agent, server, security


def main(host, browser=True):
    assert os.geteuid()==0 and not ipaddress.ip_address(host).is_loopback
    before=agent.load()['sites'];auth=hashlib.sha256(Path('/var/lib/nascp/auth.sqlite3').read_bytes()).hexdigest()
    root=Path(tempfile.mkdtemp(prefix='nascp-release-test-',dir='/var/lib'));root.chmod(0o750)
    account=pwd.getpwnam('nascp');os.chown(root,0,account.pw_gid)
    panel=root/'panel';panel.mkdir(mode=0o700);os.chown(panel,account.pw_uid,account.pw_gid)
    password=secrets.token_urlsafe(30);previous=server.DATA;server.DATA=panel;salt=secrets.token_hex(16)
    server.write_credential(salt,server.password_hash(password,salt));server.DATA=previous
    runner=root/'runner.py';runner.write_text("import sys\nsys.path.insert(0,'/opt/nascp')\nfrom nascp import server\noriginal=server.panel_policy\nserver.panel_policy=lambda:{**original(),'domain':'panel.nascp.test'}\nserver.main()\n")
    runner.chmod(0o644)
    base='https://'+host+':4910';domain='https://panel.nascp.test:4910'
    context=ssl.create_default_context(cafile='/etc/nascp/panel.crt');jar=http.cookiejar.CookieJar()
    opener=urllib.request.build_opener(urllib.request.HTTPSHandler(context=context),urllib.request.HTTPCookieProcessor(jar))
    csrf='';site=None;node=None;process=None;log=tempfile.TemporaryFile()
    def request(path,payload=None,expected=200,fresh=False):
        client=urllib.request.build_opener(urllib.request.HTTPSHandler(context=context)) if fresh else opener
        req=urllib.request.Request(base+path,data=None if payload is None else json.dumps(payload).encode(),headers={'Origin':base,'Content-Type':'application/json','X-CSRF-Token':csrf})
        try:response=client.open(req,timeout=40)
        except urllib.error.HTTPError as exc:response=exc
        data=response.read();assert response.status==expected,(path,response.status,data[:500])
        return json.loads(data)
    def job(payload,failed=False):
        result=request('/api/action',payload,202);deadline=time.monotonic()+300
        while time.monotonic()<deadline:
            item=request('/api/jobs/'+result['job'])
            if item['status'] in ('done','error'):
                assert (item['status']=='error')==failed,(payload['op'],item)
                return item
            time.sleep(.2)
        raise RuntimeError('Job did not complete: '+payload['op'])
    def current():return next(s for s in request('/api/state')['sites'] if s['id']==site['id'])
    def website_tls(cert):
        trust=ssl.create_default_context(cadata=cert);deadline=time.monotonic()+15
        while True:
            try:
                with socket.create_connection((host,443),timeout=5) as plain,trust.wrap_socket(plain,server_hostname=site['domain']) as connection:
                    connection.sendall(('GET / HTTP/1.1\r\nHost: '+site['domain']+'\r\nConnection: close\r\n\r\n').encode())
                    body=b''
                    while True:
                        chunk=connection.recv(65536)
                        if not chunk:break
                        body+=chunk
                    assert b'200 OK' in body.split(b'\r\n')[0],body[:200]
                    return
            except (ssl.SSLError,AssertionError):
                if time.monotonic()>deadline:raise
                time.sleep(.3)
    def reset_fixture(target):
        # Same interactive CLI implementation, directed only at the disposable auth DB.
        pid,fd=pty.fork()
        if not pid:
            os.execve('/usr/bin/python3',['python3','-I','/opt/nascp/nascp/server.py','--security-reset',target],{**os.environ,'NASCP_DATA':str(panel)})
        output=b''
        try:
            while b'Type yes:' not in output:output+=os.read(fd,4096)
            os.write(fd,b'yes\n')
            while True:
                try:
                    chunk=os.read(fd,4096)
                    if not chunk:break
                    output+=chunk
                except OSError:break
        finally:os.close(fd)
        _,status=os.waitpid(pid,0);assert status==0,output[-500:]
    try:
        process=subprocess.Popen(['runuser','-u','nascp','--','env','NASCP_DATA='+str(panel),'/usr/bin/python3','-I',str(runner),'--listen','0.0.0.0','--port','4910','--https'],stdout=log,stderr=log)
        for _ in range(80):
            try:request('/api/session');break
            except Exception:time.sleep(.2)
        csrf=request('/api/login',{'username':'admin','password':password})['csrf']
        request('/api/login',{'username':'root','password':password},expected=401,fresh=True)
        request('/api/login',{'password':password},expected=401,fresh=True)
        request('/api/security/totp/begin',{'password':password},expected=401,fresh=True)
        setup=request('/api/security/totp/begin',{'password':password})
        secret=setup['secret'];assert setup['qr'].startswith('data:image/svg+xml;base64,')
        assert not request('/api/security')['totp_enabled']
        request('/api/security/totp/finish',{'challenge':setup['challenge'],'code':security.totp(secret,int(time.time())//30-1)})
        assert request('/api/security')['totp_enabled']
        # Start with a fresh cookie jar: primary verification must not issue a session.
        jar.clear();csrf='';partial=request('/api/login',{'username':'admin','password':password},202)
        assert partial['requires_2fa'] and 'csrf' not in partial and not list(jar)
        request('/api/state',expected=401)
        code=security.totp(secret,int(time.time())//30)
        csrf=request('/api/login/totp',{'challenge':partial['challenge'],'code':code})['csrf']
        request('/api/security')
        replay=request('/api/login',{'username':'admin','password':password},202)
        request('/api/login/totp',{'challenge':replay['challenge'],'code':code},401)
        request('/api/security/passkey/begin',{'password':password,'code':code,'label':'IP must fail'},400)
        with sqlite3.connect(panel/'auth.sqlite3') as db:credential=db.execute('SELECT * FROM admin_credentials').fetchall()
        reset_fixture('2fa');request('/api/security',expected=401)
        with sqlite3.connect(panel/'auth.sqlite3') as db:assert db.execute('SELECT * FROM admin_credentials').fetchall()==credential
        csrf=request('/api/login',{'username':'admin','password':password})['csrf']
        assert not request('/api/security')['totp_enabled']
        print('PASS HTTPS-IP 2FA enrollment/local QR, partial login isolation, OTP replay denial, and interactive CLI recovery.',flush=True)
        host_name='release-'+secrets.token_hex(5)+'.example.test'
        db_password=secrets.token_urlsafe(24)
        job({'op':'create','domain':host_name,'runtime':'php','database':{'name':'website','password':db_password}})
        snapshot=request('/api/state');site=next(s for s in snapshot['sites'] if s['domain']==host_name)
        expected=max((r['version'] for r in snapshot['runtimes'] if r['kind']=='php'),key=lambda v:tuple(map(int,v.split('.'))))
        assert site['version']==expected and site['tls']['issuer']=='self-signed' and not site.get('force_https')
        assert any(d['site_id']==site['id'] for d in snapshot['databases'])
        request('/api/action',{'op':'write','id':site['id'],'path':'public/index.php','content':'<?php echo "release-php-ready"; ?>'})
        certificate,_=agent.certificates.paths(site);website_tls(Path(certificate).read_text())
        conn=http.client.HTTPConnection(host,80,timeout=10);conn.request('GET','/',headers={'Host':host_name});response=conn.getresponse();assert response.status==200;response.read();conn.close()
        cert=root/'custom.crt';key=root/'custom.key'
        subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','2','-subj','/CN='+host_name,'-addext','subjectAltName=DNS:'+host_name,'-keyout',str(key),'-out',str(cert)],check=True,capture_output=True)
        custom=job({'op':'tls_custom','id':site['id'],'certificate':cert.read_text(),'private_key':key.read_text()})
        assert current()['tls']['issuer']=='custom';website_tls(cert.read_text())
        public_state=json.dumps(request('/api/state'));assert key.read_text() not in public_state and db_password not in public_state
        stable=current()['tls'];job({'op':'tls_custom','id':site['id'],'certificate':cert.read_text(),'private_key':'invalid'},failed=True)
        assert current()['tls']==stable;website_tls(cert.read_text())
        wrong_cert=root/'wrong-host.crt';wrong_key=root/'wrong-host.key'
        subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','2','-subj','/CN=wrong.example.test','-addext','subjectAltName=DNS:wrong.example.test','-keyout',str(wrong_key),'-out',str(wrong_cert)],check=True,capture_output=True)
        job({'op':'tls_custom','id':site['id'],'certificate':wrong_cert.read_text(),'private_key':wrong_key.read_text()},failed=True)
        assert current()['tls']==stable;website_tls(cert.read_text())

        cert_path,key_path=agent.certificates.paths(current());assert Path(key_path).stat().st_mode&0o777==0o600
        assert subprocess.run(['runuser','-u',site['id'],'--','test','-r',key_path]).returncode!=0
        job({'op':'website_update','id':site['id'],'force_https':True});job({'op':'tls_remove','id':site['id']})
        assert not current()['tls']['enabled'] and not current()['force_https'] and not Path(key_path).exists()
        job({'op':'tls_self_signed','id':site['id']});certificate,_=agent.certificates.paths(current());website_tls(Path(certificate).read_text())
        wp=subprocess.run(['su','-l',site['id'],'-c','wp --info'],capture_output=True,text=True,timeout=30)
        assert wp.returncode==0 and '/usr/bin/php'+site['version'] in wp.stdout,wp.stderr
        request('/api/action',{'op':'backup_site_settings','id':site['id'],'enabled':True,'files':True,'databases':True,'exclude':['node_modules','.next'],'custom_exclude':[]})
        # A long log for browser scroll regression.
        path=Path('/var/log/nginx/nascp-'+site['id']+'.error.log');path.write_text(''.join('log-fixture-'+str(i)+'\n' for i in range(1000)))
        print('PASS real PHP/default-runtime/database creation, self-signed HTTPS, custom SSL replace/reject/remove, private-key permissions and website SSH wp command.',flush=True)
        if browser:
            info={'base':base,'domainBase':domain,'host':host,'password':password,'site':site['id'],'security':True}
            client=Path('/root/nascp-v015-client.json');client.write_text(json.dumps(info));client.chmod(0o600)
            print('BROWSER_FIXTURE_READY',flush=True)
            deadline=time.monotonic()+600
            done=Path('/root/nascp-v015-browser.done')
            while not done.exists() and time.monotonic()<deadline:time.sleep(1)
            assert done.exists(),'Browser test did not return completion'
            with sqlite3.connect(panel/'auth.sqlite3') as db:
                assert db.execute('SELECT count(*) FROM passkeys').fetchone()[0]==1
                assert db.execute('SELECT totp_secret IS NOT NULL FROM security_settings').fetchone()[0]==1
            reset_fixture('all')
            with sqlite3.connect(panel/'auth.sqlite3') as db:
                assert db.execute('SELECT count(*) FROM passkeys').fetchone()[0]==0
                assert db.execute('SELECT totp_secret FROM security_settings').fetchone()[0] is None
                assert db.execute('SELECT * FROM admin_credentials').fetchall()==credential
            print('PASS browser-created passkey and 2FA cleared by interactive CLI without changing the password.',flush=True)
    finally:
        # A browser session may have enabled TOTP; cleanup does not depend on its session.
        for candidate in agent.load()['sites']:
            if candidate['id'] not in {s['id'] for s in before} and candidate['domain']==locals().get('host_name'):
                agent.dispatch({'op':'website_delete','id':candidate['id'],'confirm':candidate['domain'],'delete_databases':True})
        if process:
            subprocess.run(['pkill','-TERM','-P',str(process.pid)],capture_output=True)
            process.terminate();process.wait(timeout=15)
        for p in ('/root/nascp-v015-client.json','/root/nascp-v015-browser.done'):Path(p).unlink(missing_ok=True)
        log.close();shutil.rmtree(root)
    assert agent.load()['sites']==before
    assert hashlib.sha256(Path('/var/lib/nascp/auth.sqlite3').read_bytes()).hexdigest()==auth
    print('VM_RELEASE_TEST_OK — disposable data cleaned; production websites and credentials unchanged.',flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--host',required=True);parser.add_argument('--no-browser',action='store_true');args=parser.parse_args();main(args.host,not args.no_browser)
