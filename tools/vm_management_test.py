"""Disposable VM integration test. Never changes the production admin password.

Uses an isolated authenticated test listener, real helper/services, and cleans all
fixture websites, databases, users, certificates and the listener in finally.
"""
import argparse
import base64
import io
import zipfile
import signal
import http.client
import http.cookiejar
from html.parser import HTMLParser
import ipaddress
import json
import os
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
from urllib.parse import urlencode
from pathlib import Path

sys.path.insert(0, '/opt/nascp')
from nascp import server, agent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import vm_smoke_test as fixtures


def main(host):
    if os.geteuid() != 0 or ipaddress.ip_address(host).is_loopback:
        raise SystemExit('Run as root on the test VM with --host set to its non-loopback IP.')
    test_directory = Path(tempfile.mkdtemp(prefix='nascp-validation-', dir='/var/lib'))
    account = pwd.getpwnam('nascp')
    os.chown(test_directory, account.pw_uid, account.pw_gid)
    password, salt = secrets.token_urlsafe(32), secrets.token_hex(16)
    test_password=password
    previous_data = server.DATA
    server.DATA = test_directory
    server.write_credential(salt, server.password_hash(password, salt))
    server.DATA = previous_data
    process = None
    added_php_extensions=[]
    base = 'https://' + host + ':4910'
    context = ssl.create_default_context(cafile='/etc/nascp/panel.crt')
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=context), urllib.request.HTTPCookieProcessor(jar))
    csrf = ''
    prefix = 'management-' + secrets.token_hex(6)
    def request(method, path, payload=None, expected=200):
        headers = {'Origin': base, 'X-CSRF-Token': csrf, 'Content-Type': 'application/json'}
        body = json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(base+path, data=body, headers=headers, method=method)
        try:
            response = opener.open(req, timeout=60)
        except urllib.error.HTTPError as exc:
            response = exc
        data = response.read()
        if response.status != expected:
            raise RuntimeError(f'{method} {path.split("?")[0]}: HTTP {response.status}: {data[:1000]!r}')
        return json.loads(data) if response.headers.get_content_type() == 'application/json' else data
    def snapshot():return request('GET','/api/state')
    def job(payload):
        key = request('POST','/api/action',payload,202)['job']
        deadline = time.monotonic()+120
        while time.monotonic()<deadline:
            state=snapshot();current=next(j for j in state['jobs'] if j['id']==key)
            if current['status']=='error':raise RuntimeError(payload['op']+': '+current.get('error','failed'))
            if current['status']=='done':
                print('PASS',payload['op'],flush=True);return snapshot()
            time.sleep(.2)
        raise RuntimeError('Job timeout: '+payload['op'])
    def web(site,path='/',secure=False):
        conn = http.client.HTTPSConnection(host,443,context=context,timeout=10) if secure else http.client.HTTPConnection(host,80,timeout=10)
        conn.request('GET',path,headers={'Host':site['domain']});response=conn.getresponse()
        data=response.read();code=response.status;conn.close();return code,data
    def expect_web(site, expected, path='/', secure=False):
        deadline=time.monotonic()+10
        while time.monotonic()<deadline:
            code,body=web(site,path,secure)
            if code==expected:return body
            time.sleep(.2)
        raise RuntimeError(f'Website config did not settle: expected HTTP {expected}, got {code}: {body[:200]!r}')
    def database_probe(db, password, other=None, table=False):
        code = '''$d=json_decode(stream_get_contents(STDIN),true); mysqli_report(MYSQLI_REPORT_ERROR|MYSQLI_REPORT_STRICT); $m=new mysqli('localhost',$d['user'],$d['password'],$d['database']);
if(isset($d['other'])){try{$m->select_db($d['other']);exit(9);}catch(mysqli_sql_exception $e){echo 'ISOLATED';}}
elseif(isset($d['table'])){echo $m->query("SHOW TABLES LIKE 'nascp_fixture_table'")->fetch_row()[0];}
else{echo $m->query('SELECT CURRENT_USER()')->fetch_row()[0];}'''
        values={'user':db['user'],'password':password,'database':db['name']}
        if other:values['other']=other
        if table:values['table']=True
        result=subprocess.run(['php8.3','-r',code],input=json.dumps(values),text=True,capture_output=True,timeout=10)
        if result.returncode:raise RuntimeError('Database authentication probe failed: '+result.stderr[:500])
        return result.stdout
    try:
        log = tempfile.TemporaryFile()
        process = subprocess.Popen(['runuser','-u','nascp','--','env','NASCP_DATA='+str(test_directory),'/usr/bin/python3','-I','/opt/nascp/nascp/server.py','--listen','0.0.0.0','--port','4910','--https'],stdout=log,stderr=log)
        for attempt in range(50):
            try:request('GET','/api/session');break
            except OSError:time.sleep(.2)
        csrf=request('POST','/api/login',{'username':'admin','password':password})['csrf'];del password
        import hashlib
        owner=hashlib.sha256(csrf.encode()).hexdigest()
        print('PASS isolated authenticated listener via VM IP:4910; production password unchanged',flush=True)
        sites=[]
        for runtime in ('node','php'):
            domain=prefix+'-'+runtime+'.nascp.test';fixtures.CREATED_DOMAINS.add(domain)
            state=job({'op':'create','domain':domain,'runtime':runtime,'version':'26' if runtime=='node' else '8.6'})
            sites.append(next(s for s in state['sites'] if s['domain']==domain))
        node,php=sites
        assert node['document_root']=='public' and node['node']['cwd']=='public'
        assert (Path('/srv/nascp')/node['id']/'public/package.json').is_file()
        assert node['node_running'] is False
        job({'op':'node_control','id':node['id'],'command':'start'})
        assert expect_web(node,200)==b'Hello from NasCP'
        print('PASS new Node.js document root and npm project default to public',flush=True)
        source="require('http').createServer((q,r)=>r.end(JSON.stringify({uid:process.getuid(),name:process.env.APP_NAME,pid:process.pid}))).listen(Number(process.env.PORT),'127.0.0.1');"
        request('POST','/api/action',{'op':'write','id':node['id'],'path':'server.js','content':source})
        request('POST','/api/action',{'op':'write','id':node['id'],'path':'.env','content':'APP_NAME=nascp-management-test\n'})
        job({'op':'website_update','id':node['id'],'runtime':'node','version':'26','node':{'mode':'file','entry':'server.js','cwd':''}})
        deadline=time.monotonic()+45
        while time.monotonic()<deadline:
            code,data=web(node)
            if code==200:
                try:
                    output=json.loads(data)
                    if output.get('name')=='nascp-management-test':break
                except ValueError:pass
            time.sleep(.5)
        else:
            detail=request('POST','/api/action',{'op':'website_detail','id':node['id']})
            raise RuntimeError('Node startup did not become ready: HTTP '+str(code)+' '+data[:200].decode(errors='replace')+'\n'+detail['log'])
        assert output['name']=='nascp-management-test' and output['uid']==pwd.getpwnam(node['id']).pw_uid
        print('PASS Node startup file, runtime, environment and HTTP via VM IP',flush=True)
        job({'op':'node_control','id':node['id'],'command':'stop'})
        expect_web(node,502)
        for command in ('start','restart'):job({'op':'node_control','id':node['id'],'command':command})
        package={'name':'nascp-fixture','version':'1.0.0','scripts':{'start':'node server.js','postinstall':'node -e "require(\'fs\').writeFileSync(\'install.uid\',String(process.getuid()))"'},'dependencies':{}}
        request('POST','/api/action',{'op':'write','id':node['id'],'path':'package.json','content':json.dumps(package)})
        job({'op':'node_install','id':node['id'],'packages':[],'development':False})
        uid=request('POST','/api/action',{'op':'read','id':node['id'],'path':'install.uid'})
        assert uid==str(pwd.getpwnam(node['id']).pw_uid)
        print('PASS npm lifecycle runs as website UID, never root',flush=True)
        job({'op':'website_update','id':node['id'],'node':{'mode':'npm','entry':'','script':'start','cwd':''}})
        output=json.loads(expect_web(node,200))
        for attempt in range(40):
            if output.get('pid') and output['pid']!=0:break
            time.sleep(.2);output=json.loads(expect_web(node,200))
        pid=output['pid'];assert Path('/proc/'+str(pid)).stat().st_uid==pwd.getpwnam(node['id']).pw_uid
        os.kill(pid,signal.SIGKILL)
        deadline=time.monotonic()+40
        while time.monotonic()<deadline:
            code,body=web(node)
            if code==200:
                output=json.loads(body)
                if output.get('pid')!=pid:break
            time.sleep(.5)
        assert code==200 and output['pid']!=pid and output['name']=='nascp-management-test'
        assert 'nascp-management-test' not in json.dumps(snapshot())
        print('PASS npm run start without startup file, private .env and PM2 crash recovery',flush=True)
        detail=request('POST','/api/action',{'op':'website_detail','id':node['id']})
        assert detail['node_state']=='active'
        request('POST','/api/action',{'op':'write','id':php['id'],'path':'public/index.php','content':'<?php echo "PHP-".PHP_VERSION;'})
        assert b'PHP-8.6' in web(php,'/index.php')[1]
        # PHP limits must affect the actual FPM request, isolated from a sibling pool.
        sibling_domain=prefix+'-php-sibling.nascp.test';fixtures.CREATED_DOMAINS.add(sibling_domain)
        state=job({'op':'create','domain':sibling_domain,'runtime':'php','version':'8.6'})
        sibling=next(s for s in state['sites'] if s['domain']==sibling_domain)
        probe='<?php echo json_encode(array("memory"=>ini_get("memory_limit"),"upload"=>ini_get("upload_max_filesize"),"post"=>ini_get("post_max_size"),"execution"=>ini_get("max_execution_time"),"input"=>ini_get("max_input_time"),"timezone"=>ini_get("date.timezone"),"size"=>isset($_FILES["probe"])?$_FILES["probe"]["size"]:0,"bcmath"=>extension_loaded("bcmath"),"gmp"=>extension_loaded("gmp"),"bz2"=>extension_loaded("bz2")));'
        for target in (php,sibling):request('POST','/api/action',{'op':'write','id':target['id'],'path':'public/nascp-ini.php','content':probe})
        baseline_sibling=json.loads(expect_web(sibling,200,'/nascp-ini.php'))
        cli_before=subprocess.check_output(['php8.6','-r','echo ini_get("memory_limit");'],text=True)
        job({'op':'php_settings','id':php['id'],'settings':{'memory_limit_mb':128,'upload_max_filesize_mb':12,'post_max_size_mb':16,'max_execution_time':17,'max_input_time':21,'request_terminate_timeout':30,'fastcgi_read_timeout':35,'pm_max_children':1,'timezone':'Asia/Makassar'}})
        deadline=time.monotonic()+15
        while True:
            values=json.loads(expect_web(php,200,'/nascp-ini.php'))
            if values['memory']=='128M' and values['execution']=='17':break
            if time.monotonic()>deadline:raise AssertionError('PHP settings did not reach FPM')
            time.sleep(.2)
        assert values['upload']=='12M' and values['post']=='16M' and values['input']=='21' and values['timezone']=='Asia/Makassar'
        assert json.loads(expect_web(sibling,200,'/nascp-ini.php'))==baseline_sibling
        assert subprocess.check_output(['php8.6','-r','echo ini_get("memory_limit");'],text=True)==cli_before
        pool=(Path('/etc/php/8.6/fpm/pool.d')/(php['id']+'.conf')).read_text()
        assert 'pm.max_children = 1' in pool and 'request_terminate_timeout = 30s' in pool
        nginx=(Path('/etc/nginx/conf.d')/('nascp-'+php['id']+'.conf')).read_text()
        assert 'client_max_body_size 16m' in nginx and 'fastcgi_read_timeout 35s' in nginx
        boundary='nascp-upload-boundary'
        body=(f'--{boundary}\r\nContent-Disposition: form-data; name="probe"; filename="probe.bin"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode()+b'x'*(11*1024*1024)+f'\r\n--{boundary}--\r\n'.encode())
        connection=http.client.HTTPConnection(host,80,timeout=30)
        connection.request('POST','/nascp-ini.php',body=body,headers={'Host':php['domain'],'Content-Type':'multipart/form-data; boundary='+boundary})
        response=connection.getresponse();assert response.status==200
        assert json.loads(response.read())['size']==11*1024*1024;connection.close();del body
        connection=http.client.HTTPConnection(host,80,timeout=10)
        connection.putrequest('POST','/nascp-ini.php',skip_host=True);connection.putheader('Host',php['domain']);connection.putheader('Content-Length',str(17*1024*1024));connection.endheaders()
        response=connection.getresponse();assert response.status==413;response.read();connection.close()
        print('PASS real PHP ini settings, sibling/CLI isolation, 11 MiB multipart upload and Nginx POST limit',flush=True)
        inventory=request('POST','/api/action',{'op':'php_extensions','version':'8.6'})
        selected=next((e for name in ('bcmath','gmp','bz2') for e in inventory['extensions'] if e['name']==name and e['available'] and not e['installed']),None)
        if selected is None:raise AssertionError('No disposable PHP extension candidate')
        extension=selected['name'];added_php_extensions.append(('8.6',extension))
        job({'op':'php_extension','version':'8.6','extension':extension,'command':'install'})
        def extension_state(expected):
            deadline=time.monotonic()+15
            while True:
                value=json.loads(expect_web(php,200,'/nascp-ini.php'))[extension]
                if value is expected:break
                if time.monotonic()>deadline:raise AssertionError('FPM extension state did not settle')
                time.sleep(.2)
            code='echo extension_loaded("'+extension+'")?"yes":"no";'
            assert subprocess.check_output(['php8.6','-r',code],text=True)==('yes' if expected else 'no')
        extension_state(True)
        job({'op':'php_extension','version':'8.6','extension':extension,'command':'disable'});extension_state(False)
        job({'op':'php_extension','version':'8.6','extension':extension,'command':'enable'});extension_state(True)
        job({'op':'php_extension','version':'8.6','extension':extension,'command':'uninstall'});extension_state(False)
        added_php_extensions.remove(('8.6',extension))
        print('PASS real PHP extension install/disable/enable/uninstall on FPM and CLI',flush=True)
        def upload_bytes(site,path,content):
            start=request('POST','/api/action',{'op':'upload_begin','id':site['id'],'path':path,'total':len(content)})
            offset=0
            while True:
                chunk=content[offset:offset+start['chunk_size']]
                request('POST','/api/action',{'op':'upload_chunk','id':site['id'],'upload':start['upload'],'offset':offset,'content':base64.b64encode(chunk).decode(),'final':offset+len(chunk)==len(content)})
                offset+=len(chunk)
                if offset==len(content):break
        binary=bytes(range(256))*2000
        upload_bytes(php,'public/upload.bin',binary)
        assert expect_web(php,200,'/upload.bin')==binary
        assert (Path('/srv/nascp')/php['id']/'public/upload.bin').stat().st_uid==pwd.getpwnam(php['id']).pw_uid
        assert request('GET','/api/files/download?id='+php['id']+'&path=public/upload.bin')==binary
        request('POST','/api/action',{'op':'mkdir','id':php['id'],'path':'public/extracted'})
        archive=io.BytesIO()
        with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED) as package:
            package.writestr('index.html','archive-deployment')
            package.writestr('nested/config.txt','copied')
            package.writestr('.env','TOKEN=archive-private')
        upload_bytes(php,'private/source.zip',archive.getvalue())
        job({'op':'extract','id':php['id'],'path':'private/source.zip','destination':'public/extracted'})
        assert expect_web(php,200,'/extracted/index.html')==b'archive-deployment'
        assert web(php,'/extracted/.env')[0]==403
        job({'op':'copy','id':php['id'],'path':'public/extracted','destination':'public/copied'})
        request('POST','/api/action',{'op':'rename','id':php['id'],'path':'public/copied/nested/config.txt','destination':'public/copied/nested/renamed.txt'})
        request('POST','/api/action',{'op':'chmod','id':php['id'],'path':'public/copied/nested/renamed.txt','mode':'600'})
        for extension in ('zip','tar.gz'):
            job({'op':'compress','id':php['id'],'paths':['public/copied'],'destination':'private/bundle.'+extension})
            job({'op':'extract','id':php['id'],'path':'private/bundle.'+extension,'destination':'private/unpacked-'+extension})
        job({'op':'file_batch','id':php['id'],'operation':'delete','paths':['public/copied'],'confirm':'DELETE'})
        assert not (Path('/srv/nascp')/php['id']/'public/copied').exists()
        print('PASS binary upload/download, public ACL, ZIP/TAR.GZ, copy/rename/chmod and delete via VM IP',flush=True)
        # A temporary local certificate tests serving both protocols and redirects.
        live=Path('/etc/letsencrypt/live')/php['id'];live.mkdir(parents=True)
        (live/'.nascp-test-fixture').touch()
        shutil.copy('/etc/nascp/panel.crt',live/'fullchain.pem');shutil.copy('/etc/nascp/panel.key',live/'privkey.pem')
        state=agent.load();fixture=next(s for s in state['sites'] if s['id']==php['id']);fixture['tls']={'enabled':True};agent.save(state)
        job({'op':'website_update','id':php['id'],'force_https':False})
        expect_web(php,200,'/index.php');expect_web(php,200,'/index.php',True)
        job({'op':'website_update','id':php['id'],'force_https':True});expect_web(php,308,'/index.php')
        job({'op':'website_update','id':php['id'],'force_https':False});expect_web(php,200,'/index.php')
        print('PASS HTTPS certificate with independent force-HTTPS enable/disable via VM IP',flush=True)
        secret=secrets.token_urlsafe(24)
        databases=[]
        for site in sites:
            state=job({'op':'database_create','id':site['id'],'name':'fixture_app','password':secret})
            databases.append(next(d for d in state['databases'] if d['site_id']==site['id']))
        first,second=databases
        assert database_probe(first,secret).startswith(first['user']+'@')
        assert database_probe(first,secret,second['name'])=='ISOLATED'
        print('PASS real database login and denied access to other website database',flush=True)
        ticket=request('POST','/api/pma/login',{'database':first['id']})
        html=request('GET',ticket['url'])
        Path('/tmp/nascp-pma-validation.html').write_bytes(html)
        assert b'phpMyAdmin' in html and first['name'].encode() in html
        assert b'id="pma_navigation"' in html
        assert b'Cannot log in to the MySQL server' not in html and b'Access denied for user' not in html
        class TokenParser(HTMLParser):
            token = ''
            def handle_starttag(self, tag, attrs):
                values = dict(attrs)
                if tag == 'input' and values.get('name') == 'token':
                    self.token = values.get('value', '')
        parsed = TokenParser(); parsed.feed(html.decode())
        assert parsed.token, 'phpMyAdmin CSRF token missing'
        form = urlencode({'token': parsed.token, 'server':'1', 'db':first['name'],
                          'sql_query':'CREATE TABLE nascp_fixture_table (id INT PRIMARY KEY);',
                          'ajax_request':'1'}).encode()
        req = urllib.request.Request(base+'/database-admin/index.php?route=/sql',data=form,
                                     headers={'Origin':base,'Content-Type':'application/x-www-form-urlencoded','X-Requested-With':'XMLHttpRequest'})
        with opener.open(req,timeout=30) as result:
            assert result.status == 200
            result.read()
        assert database_probe(first,secret,table=True)=='nascp_fixture_table'
        print('PASS SQL table creation through authenticated phpMyAdmin proxy',flush=True)
        request('GET',ticket['url'],expected=403)
        before=agent.load()['pma_sessions']
        assert any(r['database']==first['id'] for r in before)
        print('PASS actual phpMyAdmin signon, scoped account and single-use exchange via VM IP',flush=True)
        replacement=secrets.token_urlsafe(24)
        job({'op':'database_password','database':first['id'],'password':replacement})
        assert database_probe(first,replacement).startswith(first['user']+'@')
        request('POST','/api/logout',{})
        request('GET','/database-admin/index.php',expected=401)
        for attempt in range(30):
            if not any(r['owner']==owner for r in agent.load().get('pma_sessions',[])):break
            time.sleep(.2)
        assert not any(r['owner']==owner for r in agent.load().get('pma_sessions',[]))
        print('PASS password reset, logout proxy rejection and temporary account revocation',flush=True)
        csrf=request('POST','/api/login',{'username':'admin','password':test_password})['csrf']
        job({'op':'node_remove','id':node['id']})
        assert (Path('/srv/nascp')/node['id']/'.env').exists()
        assert not Path('/etc/nascp/sites/'+node['id']+'.pm2.json').exists()
        assert not Path('/etc/systemd/system/nascp-'+node['id']+'.service').exists()
        assert not (Path('/srv/nascp')/node['id']/'private/.nascp-pm2').exists()
        expect_web(node,503)
        print('PASS app removal clears PM2/unit/state while retaining project files',flush=True)
        job({'op':'website_update','id':node['id'],'runtime':'node','version':'26','node':{'mode':'npm','script':'start','entry':''}})
        job({'op':'toggle','id':node['id']})
        job({'op':'node_control','id':node['id'],'command':'start'})
        expect_web(node,200)
        job({'op':'website_delete','id':node['id'],'confirm':node['domain'],'delete_databases':True})
        assert not (Path('/srv/nascp')/node['id']).exists()
        assert not Path('/etc/nascp/sites/'+node['id']+'.pm2.json').exists()
        assert not any(site['id']==node['id'] for site in agent.load()['sites'])
        print('PASS deleting a running website clears PM2, user, project and linked database',flush=True)
        print('VM_MANAGEMENT_TEST_OK',flush=True)
    finally:
        if process is not None:
            subprocess.run(['pkill','-TERM','-P',str(process.pid)],capture_output=True)
            process.terminate()
            try:process.wait(timeout=10)
            except subprocess.TimeoutExpired:process.kill();process.wait()
        for version,extension in added_php_extensions:
            inventory=agent.phpconfig.inventory(agent,agent.load(),version)
            if next(e for e in inventory['extensions'] if e['name']==extension)['installed']:
                agent.dispatch({'op':'php_extension','version':version,'extension':extension,'command':'uninstall'})
        fixtures.cleanup()
        shutil.rmtree(test_directory)
        Path('/tmp/nascp-pma-validation.html').unlink(missing_ok=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--host',required=True)
    main(parser.parse_args().host)
