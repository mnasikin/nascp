import re
import os
import tempfile
import tarfile
import subprocess
import unittest
from pathlib import Path
from nascp import runtimes


class InstallerVersionTests(unittest.TestCase):
    def test_choices_match_runtime_catalog_and_reject_shell_input(self):
        source=(Path(__file__).resolve().parents[1]/'deploy/install-system.sh').read_text()
        function=source[source.index('choose_version() {'):source.index("echo 'Choose initial runtime versions.")]
        for label,variable,default,choices in re.findall(r"choose_version (PHP|Node.js|MariaDB) (\w+) ([\d.]+) '([^']+)'",source):
            kind={'PHP':'php','Node.js':'node','MariaDB':'mariadb'}[label]
            self.assertEqual(choices.split(),runtimes.CATALOG[kind])
            for chosen,code in [('',0),(choices.split()[-1],0),('1;touch /tmp/nascp-unsafe',1)]:
                result=subprocess.run(['bash','-c',function+f'\n{variable}=""\nchoose_version {label} {variable} {default} "{choices}"\nprintf "%s" "${variable}"'],input=chosen+'\n',text=True,capture_output=True)
                self.assertEqual(result.returncode,code,result.stderr)
                if code==0:self.assertTrue(result.stdout.endswith(chosen or default))


class InstallerRepairTests(unittest.TestCase):
    source = (Path(__file__).resolve().parents[1] / 'deploy/install-system.sh').read_text()

    def run_shell(self, script, answer='', **env):
        return subprocess.run(['bash', '-eu', '-c', script], input=answer,
                              text=True, capture_output=True, env={**os.environ, **env}, timeout=10)

    def test_overwrite_is_opt_in_and_flag_does_not_bypass_confirmation(self):
        function = self.source[self.source.index('confirm_overwrite() {'):self.source.index('repair=0')]
        for flag, answer, accepted in [(0, '', False), (0, 'no\n', False),
                (0, 'y\nOVERWRITE\n', True), (0, 'y\nyes\n', False),
                (1, '', False), (1, 'OVERWRITE\n', True)]:
            with self.subTest(flag=flag, answer=answer):
                result = self.run_shell(function + f'\noverwrite={flag}\nconfirm_overwrite', answer)
                self.assertEqual(result.returncode == 0, accepted, result.stderr)

    def test_existing_runtimes_and_sql_data_are_not_reinstalled(self):
        start = self.source.index('  # Keep the installed runtime choices;')
        block = self.source[start:self.source.index('\nfi\nnascp_ui_step', start)]
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for relative in ('etc/php/8.3', 'opt/nascp/runtimes/node-24', 'var/lib/mysql/mysql'):
                (root / relative).mkdir(parents=True)
            for prefix in ('/etc/php/', '/opt/nascp/', '/var/lib/mysql/'):
                block = block.replace(prefix, temp + prefix)
            result = self.run_shell('php=1; node=1; mariadb=1\n' + block + '\nprintf "%s%s%s" "$php" "$node" "$mariadb"')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(result.stdout.endswith('000'))

    def test_repair_keeps_existing_credentials_and_nginx_configuration(self):
        start = self.source.index('if [[ -f /var/lib/nascp/auth.sqlite3')
        auth = self.source[start:self.source.index('chown nascp:nascp', start)]
        start = self.source.index('if [[ ! -s /etc/nginx/nginx.conf')
        nginx = self.source[start:self.source.index('install -m 644 "$project_dir/deploy/nginx-logrotate.conf"', start)]
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); (root / 'auth.sqlite3').write_bytes(b'existing password and factors')
            (root / 'nginx.conf').write_text('existing virtual hosts and includes')
            auth = auth.replace('/var/lib/nascp', temp).replace('/usr/bin/python3', 'python_fixture')
            nginx = nginx.replace('/etc/nginx/nginx.conf', str(root / 'nginx.conf'))
            result = self.run_shell('python_fixture() { printf "%s\\n" "$*"; }\nrepair=1\n' + auth + nginx)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('--migrate-auth', result.stdout)
            self.assertNotIn('--initial-password', result.stdout)
            self.assertNotIn('--bootstrap-vps-login', result.stdout)
            self.assertEqual((root / 'auth.sqlite3').read_bytes(), b'existing password and factors')
            self.assertEqual((root / 'nginx.conf').read_text(), 'existing virtual hosts and includes')

    def test_installer_compiles_source_with_the_running_interpreter_before_changes(self):
        start = self.source.index('python3 - "$project_dir"')
        check = self.source[start:self.source.index('existing_stack()', start)]
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); (root / 'nascp').mkdir(); (root / 'bin').mkdir()
            (root / 'nascp/server.py').write_text('x = 1\n')
            (root / 'bin/nascp_admin_setup').write_text('#!/bin/sh\nexit 0\n')
            result = self.run_shell(check, project_dir=temp)
            self.assertEqual(result.returncode, 0, result.stderr)
            (root / 'nascp/server.py').write_text('def broken(:\n')
            result = self.run_shell(check, project_dir=temp)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('SyntaxError', result.stderr)
        self.assertLess(self.source.index('Python compatibility check passed.'), self.source.index('apt-get update'))

    def test_private_configuration_backup_excludes_runtime_and_website_payloads(self):
        start = self.source.index('if [[ "$repair" == 1 ]]; then')
        block = self.source[start:self.source.index("nascp_ui_step 'preparing required", start)]
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for relative in ('opt/nascp/nascp/server.py', 'opt/nascp/runtimes/node-24/bin/node',
                             'var/lib/nascp/auth.sqlite3', 'var/lib/nascp-agent/state.json',
                             'etc/nginx/nginx.conf', 'srv/nascp/site/public/index.html', 'var/lib/mysql/mysql/data'):
                path=root/relative;path.parent.mkdir(parents=True,exist_ok=True);path.write_text('fixture')
            block = block.replace('/var/backups/nascp-installer', temp+'/backups')
            block = block.replace('"/$path"', '"'+temp+'/$path"').replace('-C / ', '-C "'+temp+'" ')
            prefix='umask 077; systemctl() { return 1; }; nascp_ui_step() { :; }; repair=1; stopped_units=()\n'
            result=self.run_shell(prefix+block)
            self.assertEqual(result.returncode,0,result.stderr)
            archive=next((root/'backups').glob('repair.*/configuration.tar.gz'))
            self.assertEqual(archive.stat().st_mode&0o077,0)
            self.assertEqual(archive.parent.stat().st_mode&0o077,0)
            with tarfile.open(archive) as bundle:names=bundle.getnames()
            self.assertIn('var/lib/nascp/auth.sqlite3',names)
            self.assertIn('var/lib/nascp-agent/state.json',names)
            self.assertIn('etc/nginx/nginx.conf',names)
            self.assertFalse(any('runtimes' in name or name.startswith(('srv/','var/lib/mysql/')) for name in names))

    def test_failure_resumes_only_previously_stopped_units_and_preserves_exit_status(self):
        start=self.source.index('installer_finish() {')
        function=self.source[start:self.source.index('trap installer_finish EXIT',start)]
        result=self.run_shell('key_file=""; stopped_units=(nascp.service nascp-backup.timer)\n'
            'systemctl() { printf "resume %s\\n" "$*"; }; nascp_ui_finish() { :; }\n'
            +function+'trap installer_finish EXIT\nexit 23')
        self.assertEqual(result.returncode,23,result.stderr)
        self.assertIn('resume start nascp.service',result.stdout)
        self.assertIn('resume start nascp-backup.timer',result.stdout)
        self.assertNotIn('mariadb',result.stdout)
