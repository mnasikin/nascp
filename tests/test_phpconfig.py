import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from nascp import agent, management, phpconfig


class PHPConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.patches=patch.multiple(agent,DEMO=True,BASE=self.root,ROOT=self.root/'sites');self.patches.start()
        agent.dispatch({'op':'install','kind':'php','version':'8.6'})
        for host in ('one.php.test','two.php.test'):agent.dispatch({'op':'create','domain':host,'runtime':'php','version':'8.6'})
        self.site=agent.load()['sites'][0]

    def tearDown(self):self.patches.stop();self.temp.cleanup()
    def call(self,op,**values):return agent.dispatch({'op':op,'id':self.site['id'],**values})

    def test_low_memory_defaults_and_bounded_settings(self):
        values=phpconfig.settings(self.site)
        self.assertEqual(values['memory_limit_mb'],96);self.assertEqual(values['pm_max_children'],2)
        values=phpconfig.settings(self.site,{'memory_limit_mb':128,'post_max_size_mb':16,'upload_max_filesize_mb':12,'timezone':'Asia/Makassar'})
        self.assertEqual(values['timezone'],'Asia/Makassar')
        for key,(_,low,high) in phpconfig.FIELDS.items():
            for value in (low-1,high+1,True,'128',1.5):
                with self.subTest(key=key,value=value),self.assertRaises(ValueError):phpconfig.settings(self.site,{key:value})

    def test_no_arbitrary_ini_or_config_injection(self):
        for values in ({'extension':'/tmp/plugin.so'},{'memory_limit_mb':'128\nuser=root'},{'timezone':'UTC\nuser=root'},{'timezone':'../../etc/passwd'},{'timezone':'Missing/Timezone'},{'display_errors':'on'},{'log_errors':1},{'file_uploads':0}):
            with self.subTest(values=values),self.assertRaises(ValueError):phpconfig.settings(self.site,values)

    def test_post_upload_memory_relationship(self):
        for values in ({'post_max_size_mb':2},{'post_max_size_mb':128},{'memory_limit_mb':16,'post_max_size_mb':16,'upload_max_filesize_mb':16}):
            with self.assertRaises(ValueError):phpconfig.settings(self.site,values)

    def test_site_scope_persistence_and_version_switch(self):
        self.call('php_settings',settings={'memory_limit_mb':128,'max_execution_time':17,'fastcgi_read_timeout':35})
        first,second=agent.load()['sites']
        self.assertEqual(first['php']['memory_limit_mb'],128);self.assertNotIn('php',second)
        agent.dispatch({'op':'install','kind':'php','version':'8.5'})
        self.call('website_update',version='8.5')
        self.assertEqual(agent.load()['sites'][0]['php']['max_execution_time'],17)
        self.assertEqual(phpconfig.settings(second)['memory_limit_mb'],96)

    def test_pool_and_nginx_apply_same_effective_limits(self):
        self.call('php_settings',settings={'memory_limit_mb':128,'post_max_size_mb':16,'upload_max_filesize_mb':12,'max_execution_time':17,'fastcgi_read_timeout':35,'pm_max_children':1})
        site=agent.load()['sites'][0];pool=management.php_pool(agent,site);nginx=agent.nginx(site)
        self.assertIn('php_admin_value[memory_limit] = 128M',pool)
        self.assertIn('php_admin_value[post_max_size] = 16M',pool)
        self.assertIn('php_admin_value[upload_max_filesize] = 12M',pool)
        self.assertIn('php_admin_value[max_execution_time] = 17',pool)
        self.assertIn('pm.max_children = 1',pool)
        self.assertIn('client_max_body_size 16m',nginx);self.assertIn('fastcgi_read_timeout 35s',nginx)
        self.assertNotIn('client_max_body_size 16m',agent.nginx(agent.load()['sites'][1]))

    def test_non_php_site_cannot_change_php(self):
        self.call('website_update',runtime='static',version='')
        with self.assertRaises(ValueError):self.call('php_settings',settings={'memory_limit_mb':128})
        with self.assertRaises(ValueError):self.call('website_update',php={'memory_limit_mb':128})

    def test_invalid_settings_do_not_change_saved_site(self):
        before=agent.load()
        with self.assertRaises(ValueError):self.call('php_settings',settings={'memory_limit_mb':-1})
        self.assertEqual(agent.load(),before)

    def test_failed_nginx_update_restores_php_pool_and_metadata(self):
        before=agent.load();site=before['sites'][0]
        etc=self.root/'etc-php';pool=etc/'8.6/fpm/pool.d'/(site['id']+'.conf')
        pool.parent.mkdir(parents=True);pool.write_text('; original pool');pool.chmod(0o640)
        realpath=Path
        def path(value):
            text=str(value)
            return etc/text.removeprefix('/etc/php/') if text.startswith('/etc/php/') else realpath(value)
        with patch.object(agent,'DEMO',False),patch.object(management,'Path',side_effect=path),patch.object(management,'account_for'),patch.object(agent,'run'),patch.object(agent,'configure_nginx',side_effect=[ValueError('nginx rejected update'),None]):
            with self.assertRaises(ValueError):self.call('php_settings',settings={'memory_limit_mb':128})
        self.assertEqual(pool.read_text(),'; original pool');self.assertEqual(pool.stat().st_mode&0o777,0o640)
        self.assertEqual(agent.load(),before)

    def test_extension_inventory_and_demo_lifecycle(self):
        items=self.call('php_extensions',version='8.6')['extensions']
        self.assertTrue(next(x for x in items if x['name']=='mysql')['fpm'])
        for command in ('install','disable','enable','uninstall'):
            self.call('php_extension',version='8.6',extension='bcmath',command=command)
            item=next(x for x in self.call('php_extensions',version='8.6')['extensions'] if x['name']=='bcmath')
            self.assertEqual(item['installed'],command!='uninstall')
            self.assertEqual(item['fpm'],command in ('install','enable'));self.assertEqual(item['cli'],item['fpm'])

    def test_extension_requests_are_allowlisted_and_version_scoped(self):
        for values in ({'version':'8.6;id'},{'version':'8.4'},{'extension':'curl;id'},{'extension':'../curl'},{'extension':'fpm'},{'command':'purge'},{'extension':['curl']}):
            request={'version':'8.6','extension':'curl','command':'install',**values}
            with self.subTest(values=values),self.assertRaises(ValueError):self.call('php_extension',**request)

    def test_phpmyadmin_extensions_and_opcache_package_protected(self):
        state=agent.load();state['pma_installed']=True;agent.save(state)
        self.assertIn('8.3',self.call('snapshot')['php']['versions'])
        for name in ('mysql','mbstring','xml'):
            for command in ('disable','uninstall'):
                with self.assertRaises(ValueError):self.call('php_extension',version='8.3',extension=name,command=command)
        with self.assertRaises(ValueError):self.call('php_extension',version='8.6',extension='opcache',command='uninstall')

    def test_mysql_extension_guard_for_linked_database(self):
        state=agent.load();state['databases']=[{'site_id':self.site['id']}];agent.save(state)
        for command in ('disable','uninstall'):
            with self.assertRaises(ValueError):self.call('php_extension',version='8.6',extension='mysql',command=command)

    def test_uninstall_rejects_removing_other_packages(self):
        item={'name':'curl','installed':True,'available':True,'modules':['curl']}
        with patch.object(agent,'DEMO',False),patch.object(phpconfig,'inventory',return_value={'extensions':[item]}),patch.object(agent,'run',return_value='Remv php8.6-curl\nRemv php8.6-fpm\n') as run:
            with self.assertRaises(ValueError):self.call('php_extension',version='8.6',extension='curl',command='uninstall')
            self.assertEqual(run.call_count,1)
            self.assertIn('-s',run.call_args.args)

    def test_toggle_restores_exact_conf_on_reload_failure(self):
        etc=self.root/'etc-php';version=etc/'8.6'
        for sapi in ('fpm','cli'):
            directory=version/sapi/'conf.d';directory.mkdir(parents=True)
            (directory/'20-curl.ini').symlink_to('../../mods-available/curl.ini')
            (directory/'99-private.ini').write_text('; original');(directory/'99-private.ini').chmod(0o640)
        item={'name':'curl','installed':True,'available':True,'modules':['curl']}
        def command(*args,**kwargs):
            if args[0]=='phpdismod':
                for sapi in ('fpm','cli'):(version/sapi/'conf.d/20-curl.ini').unlink(missing_ok=True)
            return ''
        realpath=Path
        with patch.object(agent,'DEMO',False),patch.object(phpconfig,'inventory',return_value={'extensions':[item]}),patch.object(phpconfig,'Path',side_effect=lambda path:etc if str(path)=='/etc/php' else realpath(path)),patch.object(agent,'run',side_effect=command),patch.object(phpconfig,'reload_fpm',side_effect=[ValueError('reload failed'),None]):
            with self.assertRaises(ValueError):self.call('php_extension',version='8.6',extension='curl',command='disable')
        for sapi in ('fpm','cli'):
            directory=version/sapi/'conf.d'
            self.assertEqual(os.readlink(directory/'20-curl.ini'),'../../mods-available/curl.ini')
            self.assertEqual((directory/'99-private.ini').read_text(),'; original')
            self.assertEqual((directory/'99-private.ini').stat().st_mode&0o777,0o640)
