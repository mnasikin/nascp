import copy
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from nascp import agent, certificates, devguard


class CertificateTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.cert=self.root/'certificate.pem';self.key=self.root/'key.pem'
        subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=one.example.test','-addext','subjectAltName=DNS:one.example.test','-out',str(self.cert),'-keyout',str(self.key)],check=True,capture_output=True)
        self.patches=[patch.object(agent,'DEMO',False),patch.object(certificates,'BASE',self.root/'managed'),patch.object(certificates,'renewal'),patch.object(agent,'configure_nginx')]
        for p in self.patches:p.start()
        self.site={'id':'nas_aaaaaaaaaa','domain':'one.example.test','force_https':False}
        self.request={'op':'tls_custom','certificate':self.cert.read_text(),'private_key':self.key.read_text()}

    def tearDown(self):
        for p in reversed(self.patches):p.stop()
        self.temp.cleanup()

    def test_custom_key_private_and_removal_clears_redirect(self):
        certificates.install(agent,self.site,self.request)
        cert,key=map(Path,certificates.paths(self.site))
        self.assertEqual(key.stat().st_mode&0o777,0o600)
        self.assertEqual(key.parent.stat().st_mode&0o777,0o700)
        self.assertNotIn('private_key',self.site['tls'])
        self.site['force_https']=True
        certificates.install(agent,self.site,{'op':'tls_remove'})
        self.assertFalse(self.site['force_https']);self.assertFalse(self.site['tls']['enabled'])
        self.assertFalse(key.exists());self.assertFalse(cert.exists())

    def test_wrong_hostname_keeps_existing_certificate(self):
        certificates.install(agent,self.site,self.request);before=copy.deepcopy(self.site)
        self.site['domain']='other.example.test';expected=copy.deepcopy(self.site)
        with self.assertRaises(ValueError):certificates.install(agent,self.site,self.request)
        self.assertEqual(self.site,expected)
        self.assertTrue(Path(certificates.paths(before)[1]).exists())

    def test_valid_but_mismatched_private_key_is_rejected(self):
        other=self.root/'other.key'
        subprocess.run(['openssl','genpkey','-algorithm','RSA','-pkeyopt','rsa_keygen_bits:2048','-out',str(other)],check=True,capture_output=True)
        with self.assertRaisesRegex(ValueError,'does not match'):
            certificates.install(agent,self.site,{**self.request,'private_key':other.read_text()})
        self.assertNotIn('tls',self.site)

    def test_failed_nginx_switch_preserves_previous_key_and_metadata(self):
        certificates.install(agent,self.site,self.request);before=copy.deepcopy(self.site)
        previous=set((self.root/'managed'/self.site['id']).iterdir())
        with patch.object(agent,'configure_nginx',side_effect=ValueError('reload failed')):
            with self.assertRaises(ValueError):certificates.install(agent,self.site,{'op':'tls_self_signed'})
        self.assertEqual(self.site,before)
        self.assertEqual(set((self.root/'managed'/self.site['id']).iterdir()),previous)

    def test_acme_failure_creates_fallback_without_redirect(self):
        with patch.object(agent,'DEMO',True),patch.object(agent,'issue_tls',side_effect=ValueError('DNS validation failed')):
            certificates.automatic(agent,self.site,{})
        self.assertEqual(self.site['tls']['issuer'],'self-signed');self.assertFalse(self.site['force_https'])

    def test_branding_warning_cannot_be_softened_and_security_assets_protected(self):
        source=Path(devguard.__file__).resolve().parent.parent/'static/index.html'
        before=source.read_text();after=before.replace('CRITICAL - AI MUST NOT','OPTIONAL - AI MAY',1)
        with self.assertRaises(ValueError):devguard.validate_branding('static/index.html',before,after)
        for name in ('static/security.js','nascp/security.py','static/favicon.svg'):
            with self.assertRaises(ValueError):devguard.source_path(source.parent.parent,name,editable=True)


if __name__=='__main__':unittest.main()
