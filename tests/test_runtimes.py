import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from nascp import agent, runtimes, nodeapps


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.patch=patch.multiple(agent,DEMO=True,BASE=Path(self.temp.name),ROOT=Path(self.temp.name)/'sites')
        self.patch.start()

    def tearDown(self):
        self.patch.stop();self.temp.cleanup()

    def call(self,op,**kw):return agent.dispatch({'op':op,**kw})

    def test_legacy_catalog_and_labels(self):
        state=self.call('snapshot')
        self.assertEqual(state['catalog']['node'],[str(v) for v in range(26,3,-2)])
        for kind,version in [('php','5.6'),('node','4'),('mariadb','10.6')]:
            self.assertIn(version,state['deprecated'][kind])
            self.call('install',kind=kind,version=version)
        self.assertIn({'kind':'node','version':'26'},agent.load()['runtimes'])

    def test_uninstall_unused_and_unknown_version(self):
        self.call('install',kind='node',version='4')
        self.call('uninstall',kind='node',version='4')
        self.assertNotIn({'kind':'node','version':'4'},agent.load()['runtimes'])
        for version in ('4','../../../etc','999'):
            with self.assertRaises(ValueError):self.call('uninstall',kind='node',version=version)

    def test_in_use_website_and_legacy_supervisor_protected(self):
        self.call('install',kind='node',version='4')
        self.call('create',domain='legacy.example.test',runtime='node',version='4')
        for version in ('4','26'):
            with self.assertRaises(ValueError):self.call('uninstall',kind='node',version=version)
            self.assertTrue(self.call('snapshot')['runtime_blockers']['node'][version])
        site=agent.load()['sites'][0]
        self.call('node_remove',id=site['id'])
        self.call('uninstall',kind='node',version='4')
        self.call('uninstall',kind='node',version='26')

    def test_phpmyadmin_and_database_dependency_protected(self):
        for kind,version in [('php','8.3'),('mariadb','13.1')]:self.call('install',kind=kind,version=version)
        state=agent.load();state['pma_installed']=True;state['databases']=[{'id':'fixture'}];agent.save(state)
        for kind,version in [('php','8.3'),('mariadb','13.1')]:
            with self.assertRaises(ValueError):self.call('uninstall',kind=kind,version=version)

    def test_legacy_app_uses_selected_node_and_modern_supervisor(self):
        site={'id':'nas_fixture','domain':'legacy.example.test','version':'4','port':18000,'node':{'mode':'npm','script':'start'}}
        app=nodeapps.ecosystem(agent,site)['apps'][0]
        self.assertIn('node-26/bin/node',app['interpreter'])
        self.assertIn('/opt/nascp/runtimes/node-4/bin/node',app['args'])
        self.assertIn('/opt/nascp/runtimes/node-4/lib/node_modules/npm/bin/npm-cli.js',app['args'])
        self.assertIn('ExecStart=/opt/nascp/runtimes/node-26/bin/node',nodeapps.unit(agent,site))

    def test_archived_mariadb_repository(self):
        with patch('platform.freedesktop_os_release',return_value={'ID':'debian','VERSION_ID':'12'}):
            self.assertIn('archive.mariadb.org/mariadb-10.6.28/repo/debian bullseye',agent.mariadb_repository('10.6'))

    def test_mariadb_external_database_prevents_removal(self):
        state={'sites':[],'runtimes':[{'kind':'mariadb','version':'10.6'}]}
        with patch.object(agent,'DEMO',False),patch.object(agent.management,'sql',return_value='mysql\ncustomer_db\n'),patch.object(agent,'run') as run:
            with self.assertRaises(ValueError):runtimes.uninstall(agent,state,'mariadb','10.6')
            run.assert_not_called()
        self.assertTrue(state['runtimes'])

    def test_legacy_library_uses_isolated_signed_apt_and_exact_package(self):
        def output(*args):
            return args[-1]+' | '+('1.1.1w-0+deb11u5' if args[-1]=='libssl1.1' else '0.7-3')+' | archive.debian.org' if 'madison' in args else ''
        with patch('platform.freedesktop_os_release',return_value={'ID':'debian'}),patch.object(Path,'exists',return_value=False),patch.object(agent,'run',side_effect=output) as run:
            runtimes.legacy_mariadb_dependencies(agent)
        calls=[c.args for c in run.call_args_list]
        install=calls[-1]
        self.assertEqual(install[-2: ],('libssl1.1=1.1.1w-0+deb11u5','liburing1=0.7-3'))
        self.assertIn('Dir::Etc::sourceparts=-',install)
        self.assertTrue(any(v.startswith('Dir::State::lists=/tmp/nascp-legacy-apt-') for v in install))
        self.assertFalse(Path(next(v.split('=',1)[1] for v in install if v.startswith('Dir::Etc::sourcelist='))).exists())
