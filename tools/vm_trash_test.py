"""Real HTTPS trash regression using a disposable login and website; no production credentials."""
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
    temp=Path(tempfile.mkdtemp(prefix='nascp-trash-test-',dir='/var/lib'));account=pwd.getpwnam('nascp');os.chown(temp,account.pw_uid,account.pw_gid)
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
        domain='trash-'+secrets.token_hex(5)+'.example.test'
        job({'op':'create','domain':domain,'runtime':'static','version':''})
        site=next(s for s in request('/api/state')['sites'] if s['domain']==domain)
        home=Path('/srv/nascp')/site['id'];uid=pwd.getpwnam(site['id']).pw_uid
        action('create_file',path='public/old.txt',content='preserve bytes')
        os.utime(home/'public/old.txt',(1,1))
        job({'op':'delete','id':site['id'],'path':'public/old.txt','confirm':True})
        containers=list((home/'.trash').iterdir());assert len(containers)==1
        container=containers[0];stored=container/'files/old.txt'
        assert stored.read_text()=='preserve bytes' and stored.stat().st_uid==uid
        assert not (home/'public/old.txt').exists()
        assert json.loads((container/'original-path.json').read_text())['path']=='public/old.txt'
        assert (home/'.trash').stat().st_mode&0o777==0o700
        # The real systemd entry point must keep files just deleted, even with ancient source mtime.
        subprocess.run(['systemctl','start','nascp-trash-cleanup.service'],check=True)
        assert stored.exists()
        action('create_file',path='public/old.txt',content='second copy')
        job({'op':'file_batch','id':site['id'],'operation':'delete','paths':['public/old.txt'],'confirm':True})
        assert len(list((home/'.trash').iterdir()))==2
        action('create_file',path='public/permanent.txt',content='remove now')
        job({'op':'file_batch','id':site['id'],'operation':'delete','paths':['public/permanent.txt'],'confirm':True,'permanent':True})
        assert not (home/'public/permanent.txt').exists() and len(list((home/'.trash').iterdir()))==2
        print('PASS HTTPS deletion defaults to UID-owned private trash, preserves bytes, handles duplicate names, and explicit permanent batch removal.',flush=True)
        # Age one container, preserving the other; exercise service, not a mock clock.
        aged=home/'.trash'/(str(int(time.time())-filemanager.TRASH_RETENTION-60)+'-'+secrets.token_hex(16))
        container.rename(aged)
        subprocess.run(['systemctl','start','nascp-trash-cleanup.service'],check=True)
        assert not aged.exists() and len(list((home/'.trash').iterdir()))==1
        recent=next((home/'.trash').iterdir());source=recent/'files/old.txt'
        relative=str(source.relative_to(home))
        job({'op':'move','id':site['id'],'path':relative,'destination':'public/restored.txt'})
        assert (home/'public/restored.txt').read_text()=='second copy'
        assert subprocess.check_output(['systemctl','is-enabled','nascp-trash-cleanup.timer'],text=True).strip()=='enabled'
        assert subprocess.check_output(['systemctl','is-active','nascp-trash-cleanup.timer'],text=True).strip()=='active'
        print('PASS real timer service expires only 30-day trash, preserves recent items, restore via move works, timer enabled across reboot.',flush=True)
    finally:
        if site:
            job({'op':'website_delete','id':site['id'],'confirm':site['domain'],'delete_databases':True})
        if process:process.terminate();process.wait(timeout=15)
        log.close();shutil.rmtree(temp)
    assert agent.load()['sites']==before
    assert hashlib.sha256(Path('/var/lib/nascp/auth.sqlite3').read_bytes()).hexdigest()==auth
    print('VM_TRASH_TEST_OK — fixture removed, production websites and password unchanged.',flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--host',required=True);args=parser.parse_args();main(args.host)
