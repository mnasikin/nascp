import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from nascp import mcp, nasai, security, server, vpsauth


class AdminAccountTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
    def tearDown(self):self.temp.cleanup()

    def test_fresh_admin_creation_uses_stdin_and_regular_sudo(self):
        with patch.object(vpsauth.os,'geteuid',return_value=0),patch('sys.stdin.isatty',return_value=True),patch.object(vpsauth.pwd,'getpwnam',side_effect=KeyError),patch.object(vpsauth.getpass,'getpass',return_value='new-admin-test-password'),patch.object(vpsauth.grp,'getgrnam'),patch.object(vpsauth.subprocess,'run') as run:
            vpsauth.setup_admin()
        calls=run.call_args_list
        self.assertEqual(calls[0].args[0],['useradd','--create-home','--shell','/bin/bash','--key','UMASK=077','admin'])
        self.assertEqual(calls[1].kwargs['input'],'admin:new-admin-test-password\n')
        self.assertFalse(any('new-admin-test-password' in str(c.args) for c in calls))
        self.assertIn(['usermod','--append','--groups','sudo','admin'],[c.args[0] for c in calls])

    def test_existing_usable_admin_is_not_given_a_new_password(self):
        account=SimpleNamespace(pw_uid=1000,pw_shell='/bin/bash')
        with patch.object(vpsauth.os,'geteuid',return_value=0),patch('sys.stdin.isatty',return_value=True),patch.object(vpsauth.pwd,'getpwnam',return_value=account),patch.object(vpsauth,'admin_password_usable',return_value=True),patch.object(vpsauth.grp,'getgrnam'),patch.object(vpsauth.subprocess,'run') as run,patch.object(vpsauth.getpass,'getpass') as password:
            vpsauth.setup_admin()
        password.assert_not_called();self.assertFalse(any(c.args[0][0] in ('useradd','chpasswd') for c in run.call_args_list))

    def test_root_uid_admin_collision_is_rejected(self):
        with patch.object(vpsauth.os,'geteuid',return_value=0),patch('sys.stdin.isatty',return_value=True),patch.object(vpsauth.pwd,'getpwnam',return_value=SimpleNamespace(pw_uid=0,pw_shell='/bin/bash')),patch.object(vpsauth.subprocess,'run') as run:
            with self.assertRaises(SystemExit):vpsauth.setup_admin()
        run.assert_not_called()

    def test_shadow_reader_never_selects_root(self):
        shadow=self.root/'shadow';shadow.write_text('root:root-hash:1:0:99999:7:::\nadmin:admin-hash:1:0:99999:7:::\n')
        with patch.object(vpsauth.os,'geteuid',return_value=0),patch.object(vpsauth,'SHADOW',shadow):
            self.assertEqual(vpsauth.admin_record()[1],'admin-hash')

    def test_login_requires_explicit_admin_username(self):
        handler=SimpleNamespace(headers={'Host':'192.0.2.1:3907'},secure=lambda:True,client_address=('192.0.2.2',2000))
        with patch.object(server,'DATA',self.root),patch.object(server,'verify_login') as verify:
            server.ATTEMPTS.clear()
            for username in (None,'root','administrator','Admin'):
                with self.assertRaises(ValueError):security.login(server,handler,'/api/login',{'username':username,'password':'anything'})
            verify.assert_not_called()
        server.ATTEMPTS.clear()

    def test_legacy_empty_login_metadata_is_repaired_without_losing_integrations(self):
        with patch.object(server,'DATA',self.root):
            salt='12'*16;server.write_credential(salt,server.password_hash('old-panel-password',salt))
            before=server.read_credential()
            with server.auth_connection() as db:db.execute('DELETE FROM login_setup')
            store=mcp.Store(self.root);store.enable('management',True)
            token=store.create_token('management','legacy integration','*',False,1,'legacy',[])['token']
            config=nasai.Config(self.root)
            config.save({'provider':'openai','enabled':True,'base_url':'https://api.example.test/v1','model':'fixture','api_key':'fixture-only-key'},'legacy')
            server.upgrade_auth_schema();generation=server.auth_status()['generation']
            self.assertEqual(len(generation),64)
            self.assertEqual(server.read_credential(),before)
            self.assertIsNotNone(store.authenticate(token,'management',generation))
            self.assertTrue(config.public(generation)['enabled'])
            server.upgrade_auth_schema();self.assertEqual(server.auth_status()['generation'],generation)


class ServerLoadTests(unittest.TestCase):
    def test_read_only_top_available_in_both_modes_and_scope_enforced(self):
        for mode in ('management','development'):
            definition=next(t for t in mcp.definitions(mode) if t['name']=='nascp_server_load')
            self.assertTrue(definition['annotations']['readOnlyHint'])
            if mode=='management':
                with patch.object(mcp.subprocess,'run') as run:
                    with self.assertRaises(PermissionError):mcp.call_tool(None,None,{'mode':mode,'scope':'nas_aaaaaaaaaa'},'nascp_server_load',{})
                    run.assert_not_called()

    def test_fixed_top_command_captures_fresh_output_without_shell(self):
        result=SimpleNamespace(returncode=0,stdout='top - current\n%Cpu(s): 1.0 us\n')
        with patch.object(mcp.subprocess,'run',return_value=result) as run:
            value=mcp.call_tool(None,None,{'mode':'management','scope':'*'},'nascp_server_load',{})
        self.assertEqual(run.call_args.args[0],['/usr/bin/top','-b','-n','1','-w','160'])
        self.assertFalse(run.call_args.kwargs.get('shell',False))
        self.assertIn('%Cpu(s)',value['top']);self.assertIsInstance(value['captured_at'],int)
        with self.assertRaises(ValueError):mcp.call_tool(None,None,{'mode':'management','scope':'*'},'nascp_server_load',{'command':'id'})

    def test_quiet_policy_drops_advertising_and_keeps_product_introduction(self):
        value='Hello! I am **NasAI**, inside **NasCP**.\nI manage websites—keeping all **NasCP** branding intact throughout.\n- **Brand Protection:** All names stay intact.\n- Website management: Create PHP websites.'
        reply=nasai.quiet_branding(value)
        self.assertIn('**NasAI**',reply);self.assertIn('**NasCP**',reply)
        self.assertIn('Website management',reply);self.assertNotIn('branding',reply.lower());self.assertNotIn('Brand Protection',reply)


if __name__=='__main__':unittest.main()
