"""Real HTTPS onboarding with an isolated shadow fixture, never the VPS root hash.

The HTTP process runs as nascp. A root-only test socket uses the production helper
verifier against a disposable shadow file. Production accounts/auth are unchanged.
"""
import argparse
import ctypes
import ctypes.util
import hashlib
import http.cookiejar
import ipaddress
import json
import os
from pathlib import Path
import pwd
import secrets
import shutil
import socket
import sqlite3
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

sys.path.insert(0,'/opt/nascp')
from nascp import server,agent,vpsauth


def main(host):
    if os.geteuid()!=0 or ipaddress.ip_address(host).is_loopback:raise SystemExit('Run as root on the test VM using its non-loopback IP.')
    production_hash=hashlib.sha256(Path('/var/lib/nascp/auth.sqlite3').read_bytes()).hexdigest()
    root=Path(tempfile.mkdtemp(prefix='nascp-first-login-',dir='/var/lib'))
    account=pwd.getpwnam('nascp');os.chown(root,0,account.pw_gid);root.chmod(0o750)
    initial=secrets.token_urlsafe(28)
    library=ctypes.CDLL(ctypes.util.find_library('crypt'))
    gensalt=library.crypt_gensalt;gensalt.argtypes=[ctypes.c_char_p,ctypes.c_ulong,ctypes.c_char_p,ctypes.c_int];gensalt.restype=ctypes.c_char_p
    setting=gensalt(b'$y$',0,os.urandom(16),16)
    if not setting:raise RuntimeError('Native yescrypt salt generation failed.')
    digest=vpsauth.crypt_value(initial,setting.decode()).decode()
    shadow=root/'shadow';shadow.write_text('admin:'+digest+':'+str(int(time.time()//86400)-1)+':0:99999:7:::\n');shadow.chmod(0o600)
    previous_shadow=vpsauth.SHADOW;previous_data=server.DATA;vpsauth.SHADOW=shadow
    endpoint=root/'verify.sock';listener=socket.socket(socket.AF_UNIX);listener.bind(str(endpoint));os.chown(endpoint,0,account.pw_gid);endpoint.chmod(0o660);listener.listen(4);listener.settimeout(.5)
    stop=threading.Event();calls=[];process=None;thread=None
    def verify():
        while not stop.is_set():
            try:connection,_=listener.accept()
            except socket.timeout:continue
            with connection:
                connection.settimeout(5)
                _,uid,_=struct.unpack('3i',connection.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
                if uid not in (0,account.pw_uid):continue
                with connection.makefile('rb') as stream:request=json.loads(stream.readline(400001))
                if request.get('op')!='vps_password_verify':result={'error':'Test socket only verifies a password.'}
                else:calls.append(1);result=agent.execute(request)
                connection.sendall(json.dumps(result).encode()+b'\n')
    runner=root/'runner.py'
    runner.write_text('''import sys,socket,json
sys.path.insert(0,'/opt/nascp')
from nascp import server
original=server.agent
endpoint=sys.argv.pop(1)
def agent(payload,progress=None):
 if payload.get('op')!='vps_password_verify':return original(payload,progress)
 with socket.socket(socket.AF_UNIX) as connection:
  connection.settimeout(10);connection.connect(endpoint);connection.sendall(json.dumps(payload).encode()+b'\\n')
  with connection.makefile('rb') as stream:result=json.loads(stream.readline(400001))
 if 'error' in result:raise ValueError(result['error'])
 return result['result']
server.agent=agent
server.main()
''');runner.chmod(0o644)
    log=tempfile.TemporaryFile();base='https://'+host+':4911';context=ssl.create_default_context(cafile='/etc/nascp/panel.crt')
    def close_process():
        nonlocal process
        if process:
            subprocess.run(['pkill','-TERM','-P',str(process.pid)],capture_output=True)
            process.terminate()
            try:process.wait(timeout=10)
            except subprocess.TimeoutExpired:process.kill();process.wait()
            process=None
    def start(panel):
        nonlocal process
        process=subprocess.Popen(['runuser','-u','nascp','--','env','NASCP_DATA='+str(panel),'/usr/bin/python3','-I',str(runner),str(endpoint),'--listen','0.0.0.0','--port','4911','--https'],stdout=log,stderr=log)
        for _ in range(60):
            try:
                with urllib.request.urlopen(base+'/api/session',context=context,timeout=2):return
            except OSError:time.sleep(.1)
        raise RuntimeError('Isolated login listener did not start.')
    try:
        thread=threading.Thread(target=verify,daemon=True);thread.start()
        for choice in ('fresh','legacy-pending'):
            panel=root/choice;panel.mkdir(mode=0o700);os.chown(panel,account.pw_uid,account.pw_gid);server.DATA=panel;server.initialize_vps_login()
            start(panel);jar=http.cookiejar.CookieJar();opener=urllib.request.build_opener(urllib.request.HTTPSHandler(context=context),urllib.request.HTTPCookieProcessor(jar));csrf='';count=len(calls)
            def request(path,payload=None,expected=200,old_cookie=None):
                headers={'Origin':base,'X-CSRF-Token':csrf,'Content-Type':'application/json'}
                if old_cookie:headers['Cookie']=old_cookie
                req=urllib.request.Request(base+path,data=None if payload is None else json.dumps(payload).encode(),headers=headers)
                try:response=(urllib.request.build_opener(urllib.request.HTTPSHandler(context=context)) if old_cookie else opener).open(req,timeout=10)
                except urllib.error.HTTPError as error:response=error
                if response.status!=expected:raise RuntimeError(path+': HTTP '+str(response.status))
                return json.loads(response.read())
            assert request('/api/session')['vps_login']
            request('/api/login',{'username':'admin','password':'incorrect-test-password'},expected=401)
            result=request('/api/login',{'username':'admin','password':initial});assert not result.get('first_login',False);csrf=result['csrf']
            assert not request('/api/session').get('first_login',False);request('/api/state')
            with sqlite3.connect(panel/'auth.sqlite3') as db:credential=db.execute('SELECT * FROM admin_credentials').fetchall()
            for payload in ({'choice':'keep'},{'choice':'change','password':'unused-fixture-password','password_confirm':'unused-fixture-password'}):
                request('/api/first-login',payload,expected=404)
            with sqlite3.connect(panel/'auth.sqlite3') as db:
                assert db.execute('SELECT * FROM admin_credentials').fetchall()==credential
                if choice=='legacy-pending':db.execute('UPDATE login_setup SET pending=1 WHERE id=1')
            assert len(calls)==count+2  # Wrong and first correct primary login, never subsequent scrypt logins.
            assert digest.encode() not in (panel/'auth.sqlite3').read_bytes()
            close_process();start(panel)
            result=request('/api/login',{'username':'admin','password':initial});assert not result.get('first_login',False);csrf=result['csrf']
            request('/api/state');request('/api/first-login',{'choice':'keep'},expected=404)
            with sqlite3.connect(panel/'auth.sqlite3') as db:
                assert db.execute('SELECT pending FROM login_setup WHERE id=1').fetchone()==(0,)
                assert db.execute('SELECT * FROM admin_credentials').fetchall()==credential
            # CLI credential writer still revokes existing sessions immediately.
            salt=secrets.token_hex(16);reset=secrets.token_urlsafe(28);server.write_credential(salt,server.password_hash(reset,salt))
            request('/api/state',expected=401)
            result=request('/api/login',{'username':'admin','password':reset});assert not result.get('first_login',False)
            close_process()
            print('PASS real HTTPS '+choice+' direct login, native yescrypt fixture, restart persistence, CLI generation revocation and removed web-change route',flush=True)
        assert hashlib.sha256(Path('/var/lib/nascp/auth.sqlite3').read_bytes()).hexdigest()==production_hash
        print('VM_FIRST_LOGIN_TEST_OK — production root/password database unchanged',flush=True)
    finally:
        close_process();stop.set()
        if thread:thread.join(timeout=3)
        listener.close();vpsauth.SHADOW=previous_shadow;server.DATA=previous_data;log.close();shutil.rmtree(root)
        print('FIRST_LOGIN_CLEANUP_OK',flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--host',required=True);main(parser.parse_args().host)
