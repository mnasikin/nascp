"""WordPress provisioning regression cases for the deferred test batch."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from nascp import agent,wordpress


class WordPressTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.base=Path(self.temp.name)
        self.environment=patch.multiple(agent,DEMO=True,BASE=self.base,ROOT=self.base/'websites');self.environment.start()
        agent.dispatch({'op':'install','kind':'php','version':'8.6'})
        agent.dispatch({'op':'install','kind':'mariadb','version':'13.1'})
        self.options={'title':'My WordPress site','admin':'site-owner','email':'owner@example.test','password':'private-admin-password-123'}
        self.request={'op':'create','domain':'wordpress.example.test','runtime':'php','version':'8.6','wordpress':self.options}
    def tearDown(self):self.environment.stop();self.temp.cleanup()

    def test_wordpress_is_php_with_linked_database_and_no_admin_password_metadata(self):
        with patch.object(wordpress,'fetch_json') as download:agent.dispatch(self.request)
        download.assert_not_called()
        state=agent.load();site=state['sites'][0]
        self.assertEqual(site['runtime'],'php');self.assertEqual(site['status'],'active')
        self.assertEqual(site['wordpress']['status'],'simulated')
        self.assertEqual(state['databases'][0]['site_id'],site['id'])
        self.assertEqual(site['wordpress']['database'],state['databases'][0]['id'])
        self.assertNotIn(self.options['password'],json.dumps(state))
        self.assertEqual(site['php']['memory_limit_mb'],128)

    def test_missing_database_or_invalid_admin_is_rejected_before_creating_site(self):
        for options in ({**self.options,'password':'short'},{**self.options,'admin':'bad user'},{**self.options,'email':'invalid'}):
            with self.assertRaises(ValueError):agent.dispatch({**self.request,'wordpress':options})
        state=agent.load();state['runtimes']=[r for r in state['runtimes'] if r['kind']!='mariadb'];agent.save(state)
        with self.assertRaisesRegex(ValueError,'MariaDB'):agent.dispatch(self.request)
        self.assertEqual(agent.load()['sites'],[])

    def test_failed_install_marks_website_error_without_claiming_success(self):
        with patch.object(wordpress,'install',side_effect=ValueError('Download failed')):
            with self.assertRaisesRegex(ValueError,'Download failed'):agent.dispatch(self.request)
        self.assertEqual(agent.load()['sites'][0]['status'],'error')

    def test_database_config_is_escaped_and_has_unique_salts(self):
        database={'name':'n123456_wordpress','user':'n123456_wordpress'}
        one=wordpress.config_php(database,"quote'back\\slash")
        two=wordpress.config_php(database,"quote'back\\slash")
        self.assertIn("quote\\'back\\\\slash",one)
        self.assertIn("define('DB_HOST', 'localhost')",one)
        self.assertNotEqual(one,two)
        self.assertNotIn('private-admin-password',one)
