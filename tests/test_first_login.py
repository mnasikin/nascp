import http.cookiejar
import json
import os
import sqlite3
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch
from nascp import server, agent, vpsauth, mcp, nasai


class VPSBootstrapTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.shadow=self.root/'shadow'
        self.digest=vpsauth.crypt_value('vps-initial-password','$6$nascptest$').decode()
        self.fields=['admin',self.digest,str(int(time.time()//86400)-1),'0','99999','7','','','']
        self.shadow.write_text(':'.join(self.fields)+'\n')
        self.patches=[patch.multiple(server,DATA=self.root/'data',DEMO=False),patch.object(vpsauth,'SHADOW',self.shadow),patch('os.geteuid',return_value=0)]
        for p in self.patches:p.start()
        self.helper=patch.object(server,'agent',side_effect=lambda request:{'valid':vpsauth.verify_admin_password(request.get('password'))})
        self.mock=self.helper.start();server.SESSIONS.clear()

    def tearDown(self):
        server.SESSIONS.clear();self.helper.stop()
        for p in reversed(self.patches):p.stop()
        self.temp.cleanup()

    def bootstrap(self):server.initialize_vps_login()
    def login_session(self):
        status=server.verify_login('vps-initial-password')
        session={'csrf':'csrf-first','expires':time.time()+300,'auth_generation':status['generation']}
        server.SESSIONS['old-token']=session
        return session

    def test_bootstrap_has_no_shadow_hash_or_password_and_wrong_login_is_not_consumed(self):
        self.bootstrap();self.assertTrue(server.auth_status()['vps_login'])
        self.assertTrue(server.migrate_credentials())
        self.assertIsNone(server.verify_login('wrong-password'))
        with sqlite3.connect(server.DATA/'auth.sqlite3') as db:self.assertEqual(db.execute('SELECT count(*) FROM admin_credentials').fetchone()[0],0)
        raw=(server.DATA/'auth.sqlite3').read_bytes()
        self.assertNotIn(self.digest.encode(),raw);self.assertNotIn(b'vps-initial-password',raw)
        self.assertTrue(server.auth_status()['vps_login'])

    def test_first_success_converts_to_private_scrypt_once(self):
        self.bootstrap();self.login_session()
        status=server.auth_status();self.assertFalse(status['vps_login']);self.assertFalse(status['pending'])
        self.assertEqual(self.mock.call_count,1)
        self.assertIsNotNone(server.verify_login('vps-initial-password'))
        self.assertEqual(self.mock.call_count,1)
        self.assertNotIn(self.digest.encode(),(server.DATA/'auth.sqlite3').read_bytes())
        self.assertEqual((server.DATA/'auth.sqlite3').stat().st_mode&0o777,0o600)

    def test_installer_password_and_generation_survive_restarts_without_a_choice(self):
        self.bootstrap();self.login_session();before=server.auth_status();credential=server.read_credential()
        server.upgrade_auth_schema();server.upgrade_auth_schema()
        self.assertEqual(server.auth_status(),before);self.assertEqual(server.read_credential(),credential)
        self.assertFalse(before['pending']);self.assertIsNotNone(server.verify_login('vps-initial-password'))
        self.assertEqual(self.mock.call_count,1)

    def test_legacy_pending_choice_is_retired_without_changing_credentials_or_factors(self):
        self.bootstrap();self.login_session();before=server.auth_status();credential=server.read_credential()
        with sqlite3.connect(server.DATA/'auth.sqlite3') as db:
            db.execute('UPDATE login_setup SET pending=1 WHERE id=1')
            db.execute('UPDATE security_settings SET totp_secret=? WHERE id=1',('A'*32,))
            db.execute('INSERT INTO passkeys VALUES(?,?,?,?,?,?,?)',('fixture','Test key','panel.example.test',b'fixture-public-key',1,123,None))
            factors=db.execute('SELECT * FROM security_settings').fetchall();keys=db.execute('SELECT * FROM passkeys').fetchall()
        store=mcp.Store(server.DATA);store.enable('management',True)
        token=store.create_token('management','fixture','*',False,1,before['generation'],set())
        config=nasai.Config(server.DATA);config.save({'enabled':False,'provider':'openai','model':'test','api_key':'fixture-key'},before['generation']);old_config=config.read()
        server.upgrade_auth_schema();server.upgrade_auth_schema()
        self.assertEqual(server.auth_status(),before);self.assertEqual(server.read_credential(),credential)
        self.assertIsNotNone(store.authenticate(token['token'],'management',before['generation']))
        self.assertEqual(config.read(),old_config)
        with sqlite3.connect(server.DATA/'auth.sqlite3') as db:
            self.assertEqual(db.execute('SELECT * FROM security_settings').fetchall(),factors)
            self.assertEqual(db.execute('SELECT * FROM passkeys').fetchall(),keys)

    def test_cli_reset_revokes_generation_without_reopening_web_setup(self):
        self.bootstrap();self.login_session();before=server.auth_status()
        salt='ab'*16;server.write_credential(salt,server.password_hash('cli-reset-password',salt))
        self.assertNotEqual(server.auth_status()['generation'],before['generation'])
        self.assertFalse(server.auth_status()['pending'])
        self.assertIsNone(server.verify_login('vps-initial-password'))
        self.assertIsNotNone(server.verify_login('cli-reset-password'))
        self.assertFalse(hasattr(server,'finish_first_login'))

    def test_bootstrap_refuses_existing_password_and_generation_compare_is_atomic(self):
        salt='ab'*16;server.write_credential(salt,server.password_hash('existing-password',salt));old=server.read_credential()
        with self.assertRaises(SystemExit):self.bootstrap()
        with self.assertRaises(ValueError):server.write_credential('cd'*16,'ef'*64,expected_generation='00'*32)
        self.assertEqual(server.read_credential(),old)

    def test_locked_empty_expired_and_nul_passwords_rejected(self):
        self.assertTrue(vpsauth.verify_admin_password('vps-initial-password'))
        self.assertFalse(vpsauth.verify_admin_password('vps-initial-password\0ignored'))
        for position,value in ((1,'!'+self.digest),(1,''),(2,'0'),(7,'1'),(4,'0')):
            fields=list(self.fields);fields[position]=value;self.shadow.write_text(':'.join(fields)+'\n')
            self.assertFalse(vpsauth.verify_admin_password('vps-initial-password'))
            with self.assertRaises(SystemExit):self.bootstrap()

    def test_root_helper_returns_only_boolean_and_does_not_record_secret(self):
        with patch.object(agent,'DEMO',False):
            result=agent.execute({'op':'vps_password_verify','password':'vps-initial-password'})
        self.assertEqual(result,{'result':{'valid':True}})
        self.assertNotIn(self.digest,json.dumps(result));self.assertNotIn('vps-initial-password',json.dumps(result))


class FirstLoginHTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.patch=patch.multiple(server,DATA=self.root,DEMO=True);self.patch.start()
        self.agent=patch.object(server,'agent',return_value={'sites':[],'runtimes':[],'events':[]});self.mock=self.agent.start()
        server.SESSIONS.clear();server.ATTEMPTS.clear()
        salt='01'*16;server.write_credential(salt,server.password_hash('initial-panel-password',salt))
        self.http=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
        self.thread=threading.Thread(target=self.http.serve_forever,daemon=True);self.thread.start()
        self.base='http://127.0.0.1:'+str(self.http.server_port)
        self.jar=http.cookiejar.CookieJar();self.opener=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar));self.csrf=''

    def tearDown(self):
        self.http.shutdown();self.http.server_close();self.thread.join()
        server.SESSIONS.clear();server.ATTEMPTS.clear();self.agent.stop();self.patch.stop();self.temp.cleanup()

    def request(self,path,payload=None,csrf=True,expected=200,cookie=None):
        headers={'Origin':self.base,'Content-Type':'application/json'}
        if csrf:headers['X-CSRF-Token']=self.csrf
        if cookie:headers['Cookie']=cookie
        req=urllib.request.Request(self.base+path,data=None if payload is None else json.dumps(payload).encode(),headers=headers)
        try:response=(urllib.request.build_opener() if cookie else self.opener).open(req,timeout=10)
        except urllib.error.HTTPError as error:response=error
        self.assertEqual(response.status,expected)
        return json.loads(response.read())

    def login(self,password='initial-panel-password',expected=200):
        result=self.request('/api/login',{'username':'admin','password':password},expected=expected)
        if expected==200:self.csrf=result['csrf']
        return result

    def test_installer_password_login_grants_management_immediately(self):
        before=server.read_credential()
        self.assertFalse(self.login().get('first_login',False))
        session=self.request('/api/session');self.assertTrue(session['authenticated'])
        self.assertFalse(session.get('first_login',False));self.request('/api/state')
        self.assertEqual(server.read_credential(),before)
        with self.opener.open(self.base+'/settings') as response:html=response.read().decode()
        self.assertNotIn('first-login-dialog',html)

    def test_removed_web_password_choices_cannot_modify_credentials(self):
        self.login();before=server.read_credential()
        for payload in ({'choice':'keep'},{'choice':'change','password':'web-password-123','password_confirm':'web-password-123'}):
            self.request('/api/first-login',payload,expected=404)
        self.assertEqual(server.read_credential(),before)
        self.login('web-password-123',expected=401)
        self.login();self.request('/api/state')

    def test_cli_reset_invalidates_existing_session(self):
        self.login();salt='03'*16;server.write_credential(salt,server.password_hash('cli-new-password',salt))
        self.request('/api/state',expected=401)
        self.request('/api/first-login',{'choice':'change','password':'web-password-123','password_confirm':'web-password-123'},expected=401)
        self.assertFalse(self.login('cli-new-password').get('first_login',False))
        self.request('/api/state')

    def test_existing_pending_installation_is_unblocked_on_upgrade(self):
        before=server.read_credential();generation=server.auth_status()['generation']
        with sqlite3.connect(server.DATA/'auth.sqlite3') as db:db.execute('UPDATE login_setup SET pending=1 WHERE id=1')
        server.upgrade_auth_schema()
        self.assertFalse(server.auth_status()['pending'])
        self.assertEqual(server.auth_status()['generation'],generation)
        self.assertEqual(server.read_credential(),before)
        self.login();self.request('/api/state')

    def test_login_csrf_and_cli_only_password_boundaries_remain(self):
        self.request('/api/state',expected=401)
        self.login('wrong-password',expected=401);self.login()
        self.request('/api/first-login',{'choice':'keep'},csrf=False,expected=403)
        self.request('/api/change-password',{'password':'attempt-password'},expected=404)
        self.mock.reset_mock()
        self.request('/api/action',{'op':'vps_password_verify','password':'attempt-password'},expected=404)
        self.mock.assert_not_called()
