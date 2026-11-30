import hashlib
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from nascp import agent, management


class ManagementTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.patch = patch.multiple(agent, DEMO=True, BASE=self.base, ROOT=self.base / 'websites')
        self.patch.start()
        agent.dispatch({'op':'install','kind':'node','version':'26'})
        agent.dispatch({'op':'install','kind':'php','version':'8.6'})
        agent.dispatch({'op':'install','kind':'mariadb','version':'13.1'})
        agent.dispatch({'op':'create','domain':'one.example.com','runtime':'node','version':'26'})
        self.site = agent.load()['sites'][0]
        self.ident = self.site['id']

    def tearDown(self):
        self.patch.stop(); self.temp.cleanup()

    def call(self, op, **values):
        return agent.dispatch({'op':op, 'id':self.ident, **values})

    def test_certificate_does_not_enable_redirect(self):
        self.call('tls_issue', email='admin@example.com', agree_tos=True)
        site = agent.load()['sites'][0]
        self.assertTrue(site['tls']['enabled'])
        self.assertNotIn('return 308', agent.nginx(site))
        self.call('website_update', force_https=True)
        self.assertIn('return 308', agent.nginx(agent.load()['sites'][0]))
        self.call('website_update', force_https=False)
        config = agent.nginx(agent.load()['sites'][0])
        self.assertNotIn('return 308', config)
        self.assertIn('listen 443 ssl', config)

    def test_force_https_requires_certificate_and_boolean(self):
        self.call('tls_remove')
        for value in ('yes', True):
            with self.assertRaises(ValueError):
                self.call('website_update', force_https=value)

    def test_runtime_changes_require_installed_versions_and_preserve_files(self):
        marker = agent.ROOT / self.ident / 'public/index.html'
        marker.write_text('my application')
        self.call('website_update', runtime='php', version='8.6', document_root='public')
        self.assertEqual(agent.load()['sites'][0]['version'], '8.6')
        self.assertEqual(marker.read_text(), 'my application')
        with self.assertRaises(ValueError):
            self.call('website_update', runtime='node', version='999')
        self.assertEqual(agent.load()['sites'][0]['runtime'], 'php')

    def test_document_root_is_public_only(self):
        for root in ('private', '../public', '/tmp', 'public/../private', 'public//dist', 'public;id'):
            with self.subTest(root=root), self.assertRaises(ValueError):
                self.call('website_update', document_root=root)
        self.call('website_update', document_root='public/dist')

    def test_environment_and_node_paths_are_validated(self):
        self.call('website_update', node={'mode':'file','entry':'dist/server.js','cwd':'app'})
        site = agent.load()['sites'][0]
        config = management.node_unit(agent, site)
        self.assertIn(str(agent.ROOT/self.ident/'dist/server.js'),management.nodeapps.ecosystem(agent,site)['apps'][0]['args'])
        self.assertNotIn('EnvironmentFile=',config)
        self.assertIn('pm2-runtime',config)
        with self.assertRaises(ValueError):self.call('website_update',node={'env':{'TOKEN':'secret'}})
        self.assertIn('WorkingDirectory=' + str(agent.ROOT / self.ident / 'app'), config)
        for key in ('PORT', 'PATH', 'NODE_OPTIONS', 'LD_AUDIT', 'KEY\nUser=root'):
            with self.subTest(key=key), self.assertRaises(ValueError):
                management.environment({key:'value'})
        for path in ('../x','/usr/bin/x','app.js\nUser=root','bad\\file'):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.call('website_update', node={'entry':path})

    def test_node_controls_and_npm_reject_arbitrary_commands(self):
        self.call('node_control', command='stop')
        self.assertFalse(agent.load()['sites'][0]['node_running'])
        self.call('node_control', command='start')
        self.assertTrue(agent.load()['sites'][0]['node_running'])
        self.call('node_install', packages=['express@5','@scope/package@^1.2.0'])
        for command in ('reload;id', 'enable', '/bin/sh'):
            with self.assertRaises(ValueError):self.call('node_control', command=command)
        for package in ('--prefix=/root', 'file:/root', 'https://example.com/x', '../../x', 'x;id', 'x$(id)', 'git+ssh://host/x'):
            with self.subTest(package=package), self.assertRaises(ValueError):
                self.call('node_install', packages=[package])
        with self.assertRaises(ValueError):self.call('node_install', mode='ci', packages=['express'])

    def test_install_and_build_preserve_stopped_app_and_build_is_fixed_command(self):
        state=agent.load();site=state['sites'][0]
        self.assertFalse(site['node_running'])
        for op in ('node_install','node_build'):
            with patch.object(agent,'DEMO',False),patch.object(management,'user_command') as command:
                management.dispatch(agent,state,{'op':op,'id':self.ident})
            self.assertFalse(site['node_running'])
            args=command.call_args.args[2]
            self.assertEqual(args[-2:],['run','build']) if op=='node_build' else self.assertIn('--loglevel=http',args)
        site['node_running']=True
        with patch.object(agent,'DEMO',False),patch.object(management,'user_command'):
            management.dispatch(agent,state,{'op':'node_build','id':self.ident})
        self.assertTrue(site['node_running'])

    def test_npm_runs_in_unprivileged_systemd_service(self):
        with patch.object(management, 'account_for'), patch.object(agent, 'run') as command:
            management.user_command(agent, self.site, ['/fixed/node','/fixed/npm','install'], 'app')
        args = command.call_args.args
        self.assertIn('--property=User=' + self.ident, args)
        self.assertIn('--property=NoNewPrivileges=yes', args)
        self.assertIn('--property=ProtectSystem=strict', args)
        self.assertIn('--property=ReadWritePaths=' + str(agent.ROOT / self.ident), args)
        self.assertEqual(args[-3:], ('/fixed/node','/fixed/npm','install'))
        self.assertIn('--', args)

    def test_scoped_database_create_password_and_delete(self):
        secret='test-database-password-123'
        self.call('database_create', name='app', password=secret)
        db = agent.load()['databases'][0]
        self.assertEqual(db['site_id'],self.ident)
        self.assertNotIn(secret, (self.base/'state.json').read_text())
        self.assertNotIn('password', db)
        with self.assertRaises(ValueError):self.call('database_create',name='app',password=secret)
        self.call('database_password',database=db['id'],password='replacement-secret-123')
        with self.assertRaises(ValueError):self.call('database_delete',database=db['id'],confirm='wrong')
        self.assertEqual(len(agent.load()['databases']),1)
        self.call('database_delete',database=db['id'],confirm=db['name'])
        self.assertEqual(agent.load()['databases'],[])

    def test_database_sql_uses_hash_and_escaped_scoped_grant(self):
        statements=[]
        with patch.object(management, 'sql', side_effect=lambda a,s:statements.append(s) or ''):
            self.call('database_create',name='my_app',password='private-password-123')
        text='\n'.join(statements)
        self.assertNotIn('private-password-123',text)
        self.assertIn('IDENTIFIED BY PASSWORD',text)
        self.assertIn('\\_',statements[-1])
        self.assertNotIn(' ON *.* ',text)
        self.assertNotIn('GRANT OPTION',text)

    def test_database_failure_rolls_back_only_created_resources(self):
        statements=[]
        def fail(a,statement):
            statements.append(statement)
            if statement.startswith('CREATE USER'):raise ValueError('existing user')
            return ''
        with patch.object(management,'sql',side_effect=fail), self.assertRaises(ValueError):
            self.call('database_create',name='app',password='private-password-123')
        self.assertTrue(statements[-1].startswith('DROP DATABASE'))
        self.assertFalse(any(s.startswith('DROP USER') for s in statements))
        self.assertFalse(agent.load().get('databases'))

    def test_database_input_and_owner_validation(self):
        for name in ('a;drop', 'UPPER', '../x','a`b','a'*25):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.call('database_create',name=name,password='private-password-123')
        self.call('database_create',name='app',password='private-password-123')
        db = agent.load()['databases'][0]
        with self.assertRaises(ValueError):
            management.db_for(agent.load(),{'database':db['id'],'id':'another-site'})

    def test_pma_temporary_account_cleanup_and_snapshot_no_secrets(self):
        self.call('database_create',name='app',password='private-password-123')
        db = agent.load()['databases'][0]
        self.call('pma_setup')
        self.call('pma_login',database=db['id'],owner='ab'*32)
        snapshot=agent.dispatch({'op':'snapshot'})
        self.assertNotIn('pma_sessions',snapshot)
        self.assertTrue(snapshot['phpmyadmin']['installed'])
        self.assertEqual(len(agent.load()['pma_sessions']),1)
        self.call('pma_revoke',owner='ab'*32)
        self.assertEqual(agent.load()['pma_sessions'],[])

        state=agent.load();state['pma_sessions']=[{'user':'npma_'+'ab'*8,'owner':'cd'*32,'database':db['id'],'expires':time.time()-1}]
        agent.save(state);self.call('pma_cleanup')
        self.assertEqual(agent.load()['pma_sessions'],[])

    def test_pma_access_default_persistent_toggle_and_independent_database(self):
        self.assertTrue(agent.dispatch({'op': 'snapshot'})['phpmyadmin']['enabled'])
        self.call('pma_setup')
        with patch.object(management, 'sql', side_effect=AssertionError('Toggle must not require MariaDB')):
            self.call('pma_settings', enabled=False)
        self.assertFalse(agent.dispatch({'op': 'pma_status'})['enabled'])
        self.assertTrue(agent.dispatch({'op': 'snapshot'})['phpmyadmin']['installed'])
        self.call('database_create', name='disabled_pma', password='database-test-password')
        db = agent.load()['databases'][0]
        self.call('database_password', database=db['id'], password='new-database-test-password')
        with self.assertRaisesRegex(ValueError, 'disabled'):
            self.call('pma_login', database=db['id'], owner='ab' * 32)
        self.call('pma_settings', enabled=True)
        self.assertTrue(agent.dispatch({'op': 'pma_status'})['enabled'])
        self.assertTrue(self.call('pma_login', database=db['id'], owner='ab' * 32)['demo'])
        for invalid in ('false', 0, None):
            with self.assertRaises(ValueError):
                self.call('pma_settings', enabled=invalid)

    def test_sql_never_emits_command_or_rows_to_progress_log(self):
        messages=[]
        with patch.multiple(agent, DEMO=False, PROGRESS=messages.append), patch.object(agent,'run',return_value='private rows'):
            self.assertEqual(management.sql(agent,'SELECT private;'),'private rows')
        self.assertEqual(messages,[])

    def test_detail_and_logs_require_known_site(self):
        self.assertEqual(self.call('website_detail')['site']['id'], self.ident)
        with self.assertRaises(ValueError):self.call('website_detail',id='nas_invalid')

    def test_force_https_change_does_not_restart_node_app(self):
        state = agent.load(); site = state['sites'][0]; site['tls'] = {'enabled': True}
        with patch.object(agent, 'DEMO', False), patch.object(management, 'account_for'), patch.object(agent, 'run') as command, patch.object(agent, 'configure_nginx') as nginx:
            management.update_website(agent, state, site, {'force_https': True})
        self.assertTrue(site['force_https'])
        command.assert_not_called()
        nginx.assert_called_once()

    def test_php_switch_releases_old_pool_before_new_master_starts(self):
        state = agent.load(); site = state['sites'][0]
        site.update(runtime='php',version='8.6')
        state['runtimes'].append({'kind':'php','version':'8.5'})
        root = self.base / 'system'
        def mapped(value):
            path = Path(value)
            return root / str(path).lstrip('/') if str(path).startswith(('/etc/', '/run/')) else path
        old = mapped(f'/etc/php/8.6/fpm/pool.d/{self.ident}.conf')
        old.parent.mkdir(parents=True);old.write_text('old pool')
        (old.parent/'other-website.conf').write_text('keep serving')
        sock = mapped('/run/php/nascp-' + self.ident + '.sock')
        sock.parent.mkdir(parents=True);sock.touch()
        calls=[]
        def run(*args,**kwargs):
            calls.append(args)
            if args == ('systemctl','reload','php8.6-fpm'):sock.unlink(missing_ok=True)
            return ''
        with patch.object(agent,'DEMO',False), patch.object(management,'Path',side_effect=mapped), patch.object(management,'account_for'), patch.object(agent,'run',side_effect=run), patch.object(agent,'configure_nginx'), patch.object(agent.wordpress,'cli_mapping'):
            management.update_website(agent,state,site,{'runtime':'php','version':'8.5'})
        self.assertLess(calls.index(('systemctl','reload','php8.6-fpm')),calls.index(('systemctl','enable','--now','php8.5-fpm')))
        self.assertEqual(site['version'],'8.5')
        self.assertTrue((old.parent/'other-website.conf').exists())
