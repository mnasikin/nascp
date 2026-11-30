"""Security regression cases, to run with the deferred validation batch."""
import base64
import hashlib
import json
import secrets
import sqlite3
import struct
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from nascp import security, server


class SecurityTests(unittest.TestCase):
    def test_fido_response_api_recognizes_overloaded_1x_and_named_2x(self):
        def legacy(state, client_data, attestation_object):pass
        def overloaded(state, *args, **kwargs):pass
        def modern(state, response):pass
        self.assertFalse(security.response_api(legacy))
        self.assertTrue(security.response_api(overloaded))
        self.assertTrue(security.response_api(modern))

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.data = patch.object(server, 'DATA', Path(self.temp.name));self.data.start()
        self.clock_patch = patch.object(security.time, 'time', return_value=1700000010);self.clock=self.clock_patch.start()
        self.password = 'test-panel-password'
        salt = '01'*16
        server.write_credential(salt, server.password_hash(self.password, salt))
        server.SESSIONS.clear();server.ATTEMPTS.clear();security.PENDING.clear()
        self.handler = SimpleNamespace(headers={'Host':'panel.example.com'}, secure=lambda:True, client_address=('192.0.2.8',12345))
        self.session = security.fresh_session(server, server.auth_status())
        self.session = server.SESSIONS[self.session['_cookie_token']]

    def tearDown(self):
        server.SESSIONS.clear();server.ATTEMPTS.clear();security.PENDING.clear()
        self.clock_patch.stop();self.data.stop();self.temp.cleanup()

    def enroll(self):
        result = security.configure(server, self.handler, self.session, '/api/security/totp/begin', {'username':'admin','password':self.password})
        code = security.totp(result['secret'], int(time.time())//30)
        security.configure(server, self.handler, self.session, '/api/security/totp/finish', {'challenge':result['challenge'],'code':code})
        return result['secret']

    def test_rfc6238_six_digit_vectors(self):
        secret = base64.b32encode(b'12345678901234567890').decode()
        for stamp, expected in ((59,'287082'),(1111111109,'081804'),(1111111111,'050471'),(1234567890,'005924'),(2000000000,'279037'),(20000000000,'353130')):
            self.assertEqual(security.totp(secret, stamp//30), expected)

    def test_setup_is_not_enabled_until_code_verified(self):
        result = security.configure(server, self.handler, self.session, '/api/security/totp/begin', {'username':'admin','password':self.password})
        self.assertIsNone(security.row(server)[0])
        self.assertNotIn(result['secret'], json.dumps(security.public(server,'https://panel.example.com')))
        self.assertEqual((server.DATA/'auth.sqlite3').stat().st_mode & 0o777, 0o600)

    def test_password_does_not_create_a_session_when_2fa_enabled(self):
        self.enroll();server.SESSIONS.clear()
        result = security.login(server, self.handler, '/api/login', {'username':'admin','password':self.password})
        self.assertTrue(result['requires_2fa']);self.assertNotIn('csrf', result)
        self.assertEqual(server.SESSIONS, {})

    def test_used_totp_is_rejected_and_fresh_code_creates_session(self):
        secret = self.enroll();server.SESSIONS.clear()
        result = security.login(server, self.handler, '/api/login', {'username':'admin','password':self.password})
        with self.assertRaises(ValueError):
            security.login(server, self.handler, '/api/login/totp', {'challenge':result['challenge'],'code':security.totp(secret,int(time.time())//30)})
        self.assertEqual(server.SESSIONS, {})
        self.clock.return_value += 30
        result = security.login(server, self.handler, '/api/login', {'username':'admin','password':self.password})
        payload = {'challenge':result['challenge'],'code':security.totp(secret,int(time.time())//30)}
        completed = security.login(server, self.handler, '/api/login/totp', payload)
        self.assertIn(completed['_cookie_token'], server.SESSIONS)
        with self.assertRaises(ValueError):security.login(server,self.handler,'/api/login/totp',payload)

    def test_enrollment_rejects_wrong_password(self):
        with self.assertRaises(ValueError):security.configure(server,self.handler,self.session,'/api/security/totp/begin',{'username':'admin','password':'wrong'})
        self.assertFalse(security.PENDING)

    def test_enrollment_challenge_is_session_and_origin_bound(self):
        result = security.configure(server,self.handler,self.session,'/api/security/totp/begin',{'username':'admin','password':self.password})
        with self.assertRaises(ValueError):security.take(server,result['challenge'],'enroll-totp','https://other.example.com',session=self.session)
        self.assertIsNone(security.row(server)[0])

    def test_cli_reset_preserves_password_and_revokes_stale_session(self):
        self.enroll();credential=server.read_credential();session=dict(self.session)
        security.reset(server,'all')
        self.assertEqual(server.read_credential(),credential)
        self.assertIsNone(security.row(server)[0])
        server.SESSIONS['stale']=session
        handler=SimpleNamespace(headers={'Cookie':'nascp_session=stale'})
        self.assertIsNone(server.Handler.session(handler))

    def test_passkey_only_reset_preserves_totp(self):
        secret=self.enroll();security.reset(server,'passkeys')
        self.assertEqual(security.row(server)[0],secret)

    def test_security_change_revokes_other_sessions(self):
        other=security.fresh_session(server,server.auth_status())['_cookie_token']
        self.enroll()
        self.assertNotIn(other,server.SESSIONS)
        self.assertIn(self.session,server.SESSIONS.values())

    def test_missing_security_table_fails_closed(self):
        with sqlite3.connect(server.DATA/'auth.sqlite3') as db:db.execute('DROP TABLE security_settings')
        with self.assertRaises(sqlite3.OperationalError):security.login(server,self.handler,'/api/login',{'username':'admin','password':self.password})
        self.assertEqual(len(server.SESSIONS),1)

    def test_passkey_does_not_accept_ip_or_http_origin(self):
        for value in ('https://192.0.2.10:3907','http://panel.example.com','https://[2001:db8::1]:3907'):
            with self.assertRaises(ValueError):security.rp_id(value)

    @unittest.skipUnless(security.available(), 'Install python3-fido2 for passkey verification fixtures')
    def test_real_signed_passkey_ceremony_and_tampered_signature(self):
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives import hashes
        from fido2 import cbor
        from fido2.cose import ES256
        private=ec.generate_private_key(ec.SECP256R1());identifier=secrets.token_bytes(32)
        cred=security.credential_type().create(b'\0'*16,identifier,ES256.from_cryptography_key(private.public_key()))
        begin=security.configure(server,self.handler,self.session,'/api/security/passkey/begin',{'username':'admin','password':self.password,'label':'Test device'})
        item=security.PENDING[begin['challenge']]
        client=json.dumps({'type':'webauthn.create','challenge':item['state']['challenge'],'origin':'https://panel.example.com','crossOrigin':False}).encode()
        auth=hashlib.sha256(b'panel.example.com').digest()+b'\x45'+struct.pack('>I',0)+bytes(cred)
        response={'id':security.b64(identifier),'rawId':security.b64(identifier),'type':'public-key','response':{'clientDataJSON':security.b64(client),'attestationObject':security.b64(cbor.encode({'fmt':'none','authData':auth,'attStmt':{}}))}}
        security.configure(server,self.handler,self.session,'/api/security/passkey/finish',{'challenge':begin['challenge'],'credential':response})
        begin=security.login(server,self.handler,'/api/login/passkey/begin',{})
        item=security.PENDING[begin['challenge']]
        client=json.dumps({'type':'webauthn.get','challenge':item['state']['challenge'],'origin':'https://panel.example.com','crossOrigin':False}).encode()
        auth=hashlib.sha256(b'panel.example.com').digest()+b'\x05'+struct.pack('>I',1)
        signature=private.sign(auth+hashlib.sha256(client).digest(),ec.ECDSA(hashes.SHA256()))
        response['response']={'clientDataJSON':security.b64(client),'authenticatorData':security.b64(auth),'signature':security.b64(signature),'userHandle':security.b64(security.row(server)[3])}
        with self.assertRaises(ValueError):
            wrong=json.loads(json.dumps(response));wrong['response']['signature']=security.b64(b'invalid')
            security.verify_assertion(server,'https://panel.example.com',item,wrong)
        result=security.login(server,self.handler,'/api/login/passkey/finish',{'challenge':begin['challenge'],'credential':response})
        self.assertIn(result['_cookie_token'],server.SESSIONS)


if __name__=='__main__':unittest.main()
