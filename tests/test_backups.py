"""Deferred backup policy, archive and remote-wizard regressions."""
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch
from nascp import agent,backups,devguard


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.environment=patch.multiple(agent,DEMO=True,BASE=self.root/'state',ROOT=self.root/'sites');self.environment.start()
        agent.dispatch({'op':'create','domain':'backup.example.test','runtime':'static','version':''})
        self.site=agent.load()['sites'][0]
    def tearDown(self):self.environment.stop();self.temp.cleanup()

    def test_backup_root_is_fixed_and_unknown_path_options_are_rejected(self):
        self.assertEqual(backups.BACKUP_ROOT,Path('/nascp-backup'))
        with self.assertRaisesRegex(ValueError,'cannot be changed'):
            agent.dispatch({'op':'backup_settings','path':str(self.root),'enabled':True,'retention_days':7,'time':'02:00','timezone':'UTC','remote_enabled':False})
        self.assertFalse(backups.load(agent)['enabled'])
        with self.assertRaises(ValueError):devguard.source_path(Path(__file__).resolve().parents[1],'nascp/backups.py',editable=True)

    def test_site_settings_require_files_or_linked_database_and_simulation_never_writes_root(self):
        payload={'op':'backup_site_settings','id':self.site['id'],'enabled':True,'files':False,'databases':True,'exclude':[],'custom_exclude':[]}
        with self.assertRaises(ValueError):agent.dispatch(payload)
        agent.dispatch({**payload,'files':True,'exclude':['node_modules','.next']})
        value=agent.dispatch({'op':'backup_run','id':self.site['id']})
        self.assertTrue(value['simulated']);self.assertEqual(value['path'],'/nascp-backup/')

    def test_archives_skip_selected_folders_preserve_files_and_never_follow_links(self):
        home=self.root/'archive-home';home.mkdir();(home/'public').mkdir()
        (home/'public/index.php').write_text('<?php echo "site";')
        (home/'public/.env').write_text('SECRET=website-only')
        (home/'public/node_modules').mkdir();(home/'public/node_modules/skip').write_text('skip')
        (home/'public/.next').mkdir();(home/'public/.next/skip').write_text('skip')
        outside=self.root/'outside';outside.write_text('MUST NOT BE READ');(home/'public/link').symlink_to(outside)
        options={**backups.DEFAULT_SITE,'enabled':True}
        with tempfile.TemporaryFile() as output:
            backups.archive_files(home,output,[],{'site':'test'},options,10*1048576)
            output.seek(0)
            with tarfile.open(fileobj=output,mode='r:gz') as archive:
                names=archive.getnames();self.assertIn('files/public/index.php',names);self.assertIn('files/public/.env',names)
                self.assertNotIn('files/public/node_modules/skip',names);self.assertNotIn('files/public/.next/skip',names)
                self.assertTrue(archive.getmember('files/public/link').issym())
                self.assertIn('manifest.json',names)

    def test_backup_schedule_validates_time_retention_and_timezone(self):
        base={'op':'backup_settings','enabled':True,'retention_days':7,'time':'03:30','timezone':'Asia/Makassar','remote_enabled':False}
        agent.dispatch(base);self.assertEqual(backups.load(agent)['time'],'03:30')
        for override in ({'time':'25:00'},{'retention_days':0},{'timezone':'../etc'},{'remote_enabled':True}):
            with self.assertRaises(ValueError):agent.dispatch({**base,**override})

    def test_remote_question_masks_secrets_and_keeps_rclone_state_server_side(self):
        config=backups.load(agent);remote={'id':'nb_aaaaaaaaaaaaaaaa','name':'Drive','backend':'drive','path':'NasCP','owner':'a'*64,'ready':False}
        config['remotes'].append(remote)
        question={'State':'private-oauth-state','Option':{'Name':'client_secret','Help':'Enter secret','IsPassword':True,'Default':'never-echo-this-secret'}}
        result=backups.remote_question(agent,config,remote,question)
        self.assertEqual(result['question']['default'],'');self.assertNotIn('State',result)
        self.assertNotIn('never-echo-this-secret',json.dumps(backups.status(agent,agent.load())))
        self.assertEqual(remote['wizard']['state'],'private-oauth-state')

    def test_native_password_question_is_obscured_before_continuation(self):
        import time
        config=backups.load(agent)
        remote={'id':'nb_aaaaaaaaaaaaaaaa','name':'WebDAV','backend':'webdav','path':'copies','owner':'a'*64,'ready':False,'created':int(time.time()),'wizard':{'state':'*all-set,3,false','option':'pass','obscure':True}}
        config['remotes'].append(remote);backups.save(agent,config)
        def rc(a,method,payload):
            if method=='core/obscure':
                self.assertEqual(payload,{'clear':'test-private-password'});return {'obscured':'encoded-password'}
            self.assertEqual(payload['opt']['result'],'encoded-password');return {'State':''}
        with patch.object(backups,'rc',side_effect=rc):
            result=agent.dispatch({'op':'backup_remote_step','remote':remote['id'],'owner':'a'*64,'answer':'test-private-password'})
        self.assertTrue(result['done'])

    def test_new_backup_policy_references_are_blocked_in_development_proposals(self):
        app=Path(__file__).resolve().parents[1];source=app/'README.md';original=source.read_text()
        with self.assertRaisesRegex(ValueError,'Backup storage policy'):
            devguard.validate_changes(app,[{'path':'README.md','base_sha256':devguard.digest(source.read_bytes()),'content':original+'\n/nascp-backup/\n'}])
