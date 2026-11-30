import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from nascp import agent,management,nodeapps


class NodeAppTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.base=Path(self.temp.name)
        self.patch=patch.multiple(agent,DEMO=True,BASE=self.base,ROOT=self.base/'sites');self.patch.start()
        agent.dispatch({'op':'install','kind':'node','version':'26'})
        agent.dispatch({'op':'create','domain':'pm2.example.test','runtime':'node','version':'26'})
        self.site=agent.load()['sites'][0];self.home=agent.ROOT/self.site['id']
    def tearDown(self):self.patch.stop();self.temp.cleanup()
    def call(self,op,**values):return agent.dispatch({'op':op,'id':self.site['id'],**values})
    def test_default_npm_and_optional_startup_file(self):
        value=nodeapps.settings(self.site)
        self.assertEqual(value['mode'],'npm');self.assertEqual(value['script'],'start');self.assertEqual(value['entry'],'');self.assertEqual(value['cwd'],'public');self.assertEqual(self.site['document_root'],'public')
        value=nodeapps.settings(self.site,{'mode':'file','entry':''})
        self.assertEqual(value['mode'],'npm')
        self.assertEqual(json.loads((self.home/'public/package.json').read_text())['scripts']['start'],'node app.js')
    def test_file_startup_and_script_validation(self):
        value=nodeapps.settings(self.site,{'mode':'file','entry':'dist/server.js','cwd':'app folder'})
        self.assertEqual(value['entry'],'dist/server.js')
        for script in ('--eval','start;id','start && id','../start','$(id)'):
            with self.subTest(script=script),self.assertRaises(ValueError):nodeapps.settings(self.site,{'mode':'npm','script':script})
        with self.assertRaises(ValueError):nodeapps.settings(self.site,{'mode':'file','entry':'../server.js'})
    def test_ecosystem_is_single_instance_no_secrets_and_private_state(self):
        site={**self.site,'node':{'entry':'server.js','env':{'TOKEN':'private-secret'}}}
        output=nodeapps.ecosystem(agent,site);app=output['apps'][0]
        self.assertEqual(app['instances'],1);self.assertTrue(app['autorestart']);self.assertFalse(app['watch'])
        self.assertNotIn('private-secret',json.dumps(output))
        unit=nodeapps.unit(agent,site)
        self.assertIn('KillMode=control-group',unit);self.assertIn('Restart=always',unit)
        self.assertIn('/private/.nascp-pm2',unit);self.assertNotIn('EnvironmentFile',unit)
        self.assertNotIn('env',nodeapps.public_site(site)['node'])
        self.assertIn('env',site['node'])
    def test_legacy_env_migration_preserves_app_env_and_uses_private_mode(self):
        (self.home/'.env').write_text('TOKEN=app-chosen\n')
        site={**self.site,'node':{'entry':'app.js','env':{'TOKEN':'legacy-token','APP_NAME':'legacy name'}}}
        nodeapps.migrate_env(agent,site)
        content=(self.home/'.env').read_text()
        self.assertIn('TOKEN=app-chosen',content);self.assertNotIn('legacy-token',content);self.assertIn("APP_NAME='legacy name'",content)
        self.assertEqual((self.home/'.env').stat().st_mode&0o777,0o600)
        nodeapps.migrate_env(agent,site)
        self.assertEqual((self.home/'.env').read_text(),content)
    def test_remove_app_keeps_files_and_database_and_pauses_website(self):
        (self.home/'.env').write_text('TOKEN=app-private')
        self.call('node_remove')
        site=agent.load()['sites'][0]
        self.assertEqual(site['runtime'],'static');self.assertEqual(site['status'],'paused')
        self.assertTrue((self.home/'public/package.json').exists());self.assertTrue((self.home/'.env').exists())
        self.assertNotIn('node',site)
    def test_delete_website_requires_domain_and_database_consent(self):
        self.call('install',kind='mariadb',version='13.1')
        self.call('database_create',name='app',password='database-password-123')
        with self.assertRaises(ValueError):self.call('website_delete',confirm='wrong')
        with self.assertRaises(ValueError):self.call('website_delete',confirm=self.site['domain'])
        self.assertTrue(self.home.exists())
        self.call('website_delete',confirm=self.site['domain'],delete_databases=True)
        self.assertEqual(agent.load()['sites'],[]);self.assertEqual(agent.load()['databases'],[]);self.assertFalse(self.home.exists())
    def test_launcher_reads_app_env_for_npm_start_without_entry(self):
        (self.home/'.env').write_text('APP_NAME="from app env"\nPORT=1\nNODE_ENV=development\n')
        (self.home/'probe.cjs').write_text("require('fs').writeFileSync('probe.json',JSON.stringify({name:process.env.APP_NAME,port:process.env.PORT,nodeEnv:process.env.NODE_ENV}));")
        (self.home/'package.json').write_text(json.dumps({'name':'fixture','version':'1.0.0','scripts':{'start':'node probe.cjs'}}))
        node=Path(subprocess.check_output(['which','node'],text=True).strip())
        npm=node.parent.parent/'lib/node_modules/npm/bin/npm-cli.js'
        self.assertTrue(npm.exists())
        result=subprocess.run([str(node),str(Path(nodeapps.__file__).parent/'node-launcher.cjs'),'--mode','npm','--npm',str(npm),'--script','start'],cwd=self.home,env={**os.environ,'PORT':'18000'},capture_output=True,text=True,timeout=20)
        self.assertEqual(result.returncode,0,result.stderr)
        values=json.loads((self.home/'probe.json').read_text())
        self.assertEqual(values,{'name':'from app env','port':'18000','nodeEnv':'development'})
    def test_launcher_rejects_env_symlink_without_disclosing_values(self):
        outside=self.base/'outside.env';outside.write_text('TOKEN=do-not-disclose')
        (self.home/'.env').symlink_to(outside)
        result=subprocess.run(['node',str(Path(nodeapps.__file__).parent/'node-launcher.cjs'),'--mode','file','--entry',str(self.home/'app.js')],cwd=self.home,capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,1);self.assertNotIn('do-not-disclose',result.stderr)
    def test_working_directory_cannot_inject_systemd_specifiers(self):
        site={**self.site,'node':{'mode':'npm','script':'start','cwd':'app %h "folder"'}}
        unit=nodeapps.unit(agent,site)
        self.assertIn('%%h',unit);self.assertIn('"folder"',unit)
        self.assertEqual(nodeapps.ecosystem(agent,site)['apps'][0]['cwd'],str(self.home/'app %h "folder"'))
