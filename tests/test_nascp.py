import http.client
import base64
import json
import os
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
import subprocess
import io
import tarfile
import ssl
import sqlite3
from pathlib import Path
from unittest.mock import patch

from nascp import agent, server


class FilesystemTests(unittest.TestCase):
    def test_node_archive_extraction_preserves_internal_links(self):
        archive = io.BytesIO()
        with tarfile.open(fileobj=archive, mode='w') as package:
            entry = tarfile.TarInfo('node-test/lib/cli.js')
            entry.mode, entry.size = 0o644, 4
            package.addfile(entry, io.BytesIO(b'test'))
            link = tarfile.TarInfo('node-test/bin/npm')
            link.type, link.linkname = tarfile.SYMTYPE, '../lib/cli.js'
            package.addfile(link)
        archive.seek(0)
        with tarfile.open(fileobj=archive) as package:
            agent.extract_node(package, self.base, 'node-test')
        self.assertTrue((self.base / 'node-test/bin/npm').is_symlink())
        self.assertEqual((self.base / 'node-test/bin/npm').read_text(), 'test')
        self.assertEqual((self.base / 'node-test/lib').stat().st_mode & 0o777, 0o755)

    def test_node_archive_rejects_escaping_paths_and_link_chains(self):
        for names in ([('../outside', None)], [('node-test/link', '../../outside')],
                      [('node-test/b', '.'), ('node-test/a', 'b/../outside')]):
            with self.subTest(names=names), tempfile.TemporaryDirectory() as temp:
                data = io.BytesIO()
                with tarfile.open(fileobj=data, mode='w') as package:
                    root = tarfile.TarInfo('node-test')
                    root.type = tarfile.DIRTYPE
                    package.addfile(root)
                    for name, target in names:
                        entry = tarfile.TarInfo(name)
                        if target is not None:
                            entry.type, entry.linkname = tarfile.SYMTYPE, target
                        package.addfile(entry)
                data.seek(0)
                with tarfile.open(fileobj=data) as package, self.assertRaises(ValueError):
                    agent.extract_node(package, temp, 'node-test')

    def test_mariadb_repository_matches_supported_os(self):
        for release, expected in [({'ID': 'debian', 'VERSION_ID': '12'}, '/debian bookworm main'), ({'ID': 'ubuntu', 'VERSION_ID': '24.04'}, '/ubuntu noble main')]:
            with patch('platform.freedesktop_os_release', return_value=release):
                self.assertIn(expected, agent.mariadb_repository('13.1'))
        with patch('platform.freedesktop_os_release', return_value={'ID': 'debian', 'VERSION_ID': '11'}):
            with self.assertRaises(ValueError):
                agent.mariadb_repository('13.1')

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.patch = patch.multiple(agent, DEMO=True, BASE=self.base, ROOT=self.base / 'sites')
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.temp.cleanup()

    def create(self, **values):
        agent.dispatch({'op': 'create', 'domain': 'example.com', **values})
        return agent.load()['sites'][-1]

    def test_domain_and_runtime_validation(self):
        for value in ['a;id.com', '../etc/passwd', 'foo.com\nroot /;', 'foo..com', '*.foo.com', '-foo.com']:
            with self.subTest(value=value), self.assertRaises(ValueError):
                agent.domain(value)
        with self.assertRaises(ValueError):
            self.create(runtime='php', version='8.6')
        with self.assertRaises(ValueError):
            agent.dispatch({'op': 'install', 'kind': 'php', 'version': '8.6;whoami'})
        self.assertEqual(agent.domain('EXAMPLE.COM'), 'example.com')

    def test_create_pause_resume_persistence(self):
        site = self.create()
        self.assertEqual(site['status'], 'active')
        self.assertEqual((agent.ROOT / site['id']).stat().st_mode & 0o777, 0o700)
        agent.dispatch({'op': 'toggle', 'id': site['id']})
        self.assertEqual(agent.load()['sites'][0]['status'], 'paused')
        agent.dispatch({'op': 'toggle', 'id': site['id']})
        self.assertEqual(agent.load()['sites'][0]['status'], 'active')
        with self.assertRaises(ValueError):
            self.create()

    def test_path_traversal_and_symlinks_blocked(self):
        site = self.create()
        root = agent.ROOT / site['id']
        outside = self.base / 'secret'
        outside.write_text('private')
        (root / 'public/link').symlink_to(outside)
        (root / 'escape').symlink_to(self.base, target_is_directory=True)
        for path in ['../secret', '/etc/passwd', 'public/../../secret', 'public/link', 'escape/secret']:
            with self.subTest(path=path), self.assertRaises((ValueError, OSError)):
                agent.fileop(site, {'op': 'read', 'path': path})
        with self.assertRaises(OSError):
            agent.fileop(site, {'op': 'write', 'path': 'public/link', 'content': 'overwrite'})
        self.assertEqual(outside.read_text(), 'private')
        listed = agent.fileop(site, {'op': 'files', 'path': 'public'})
        self.assertTrue(next(f for f in listed if f['name']=='link')['symlink'])

    def test_editor_preserves_content_and_bounds(self):
        site = self.create()
        agent.fileop(site, {'op': 'write', 'path': 'private/app.env', 'content': 'secret=example'})
        self.assertEqual(agent.fileop(site, {'op': 'read', 'path': 'private/app.env'}), 'secret=example')
        with self.assertRaises(ValueError):
            agent.fileop(site, {'op': 'write', 'path': 'private/app.env', 'content': 'x' * 262145})
        self.assertEqual(agent.fileop(site, {'op': 'read', 'path': 'private/app.env'}), 'secret=example')
        agent.fileop(site, {'op': 'write', 'path': 'private/app.env', 'content': 'short'})
        self.assertEqual(agent.fileop(site, {'op': 'read', 'path': 'private/app.env'}), 'short')

    def test_templates_prevent_source_and_symlink_exposure(self):
        site = self.create()
        config = agent.nginx(site)
        self.assertIn('disable_symlinks on;', config)
        self.assertIn('location ~ \\.php$ { deny all; }', config)
        site.update(runtime='php', version='8.6')
        self.assertIn('try_files $uri =404;', agent.nginx(site))
        site['status'] = 'paused'
        self.assertIn('return 503;', agent.nginx(site))

    def test_multiple_runtime_versions_single_mariadb(self):
        for version in ['8.6', '8.5']:
            agent.dispatch({'op': 'install', 'kind': 'php', 'version': version})
        agent.dispatch({'op': 'install', 'kind': 'mariadb', 'version': '13.1'})
        with self.assertRaises(ValueError):
            agent.dispatch({'op': 'install', 'kind': 'mariadb', 'version': '12.3'})
        self.create(runtime='php', version='8.5')

    def test_provision_failure_is_recorded(self):
        with patch.object(agent, 'provision', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                self.create()
        self.assertEqual(agent.load()['sites'][0]['status'], 'error')

    def test_php_install_without_sites_keeps_fpm_stopped(self):
        original_path = Path
        def sandbox_path(value):
            path = original_path(value)
            return self.base / str(path).lstrip('/') if str(path).startswith('/etc/') else path
        default = self.base / 'etc/php/8.6/fpm/pool.d/www.conf'
        default.parent.mkdir(parents=True)
        default.write_text('[www]')
        with patch.object(agent, 'DEMO', False), patch.object(agent, 'Path', side_effect=sandbox_path), patch.object(agent, 'run') as command:
            agent.install('php', '8.6')
        calls = [tuple(c.args) for c in command.call_args_list]
        self.assertIn(('systemctl', 'disable', '--now', 'php8.6-fpm'), calls)
        self.assertNotIn(('systemctl', 'restart', 'php8.6-fpm'), calls)
        self.assertFalse(default.exists())

    def test_acme_route_survives_redirect_pause_and_node_proxy(self):
        site = self.create()
        site.update(runtime='node', tls={'enabled': True})
        config = agent.nginx(site)
        self.assertIn('location ^~ /.well-known/acme-challenge/', config)
        self.assertIn('root /var/lib/nascp-acme;', config)
        self.assertIn('listen 443 ssl;', config)
        self.assertNotIn('return 308', config)
        self.assertEqual(config.count('proxy_pass http://127.0.0.1:'), 2)
        site['force_https'] = True
        config = agent.nginx(site)
        self.assertIn('return 308 https://example.com$request_uri;', config)
        self.assertIn('proxy_pass http://127.0.0.1:', config)
        self.assertIn(f'/etc/letsencrypt/live/{site["id"]}/privkey.pem', config)
        site['status'] = 'paused'
        config = agent.nginx(site)
        self.assertIn('location / { return 503; }', config)
        self.assertNotIn('\n    return 503;', config)
        self.assertIn('location ^~ /.well-known/acme-challenge/', config)

    def test_tls_demo_staging_consent_and_production(self):
        site = self.create()
        request = {'op': 'tls_issue', 'id': site['id'], 'email': 'admin@example.com', 'agree_tos': True, 'dry_run': True}
        for changed in ({'agree_tos': False}, {'email': '--bad'}, {'dry_run': 'yes'}, {'id': 'unknown'}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                agent.dispatch({**request, **changed})
        agent.dispatch(request)
        result = agent.load()['sites'][0]
        self.assertIn('tls_tested_at', result)
        self.assertEqual(result['tls'], site['tls'])
        agent.dispatch({**request, 'dry_run': False})
        self.assertTrue(agent.load()['sites'][0]['tls']['enabled'])
        agent.dispatch({'op': 'toggle', 'id': site['id']})
        with self.assertRaises(ValueError):
            agent.dispatch(request)

    def test_tls_certbot_command_and_nginx_rollback(self):
        site = self.create()
        site.pop('tls')
        original_path = Path
        def sandbox_path(value):
            path = original_path(value)
            return self.base / str(path).lstrip('/') if str(path).startswith('/etc/') else path
        conf = self.base / f'etc/nginx/conf.d/nascp-{site["id"]}.conf'
        conf.parent.mkdir(parents=True)
        conf.write_text(agent.nginx(site))
        live = self.base / 'etc/letsencrypt/live' / site['id']
        live.mkdir(parents=True)
        (live / 'fullchain.pem').write_text('mock certificate')
        (live / 'privkey.pem').write_text('mock private key')
        request = {'email': 'admin+tls@example.com', 'agree_tos': True}
        reloads = []
        def fail_tls_reload(*args, **kwargs):
            if args == ('systemctl', 'reload', 'nginx'):
                reloads.append(1)
                if len(reloads) == 2:
                    raise ValueError('reload failed')
        with patch.object(agent, 'DEMO', False), patch.object(agent, 'Path', side_effect=sandbox_path), patch.object(agent, 'setup_acme'), patch.object(agent, 'run', side_effect=fail_tls_reload) as command:
            with self.assertRaisesRegex(ValueError, 'reload failed'):
                agent.issue_tls(site, request)
        self.assertNotIn('tls', site)
        self.assertNotIn('listen 443 ssl;', conf.read_text())
        certbot = next(call.args for call in command.call_args_list if call.args[0] == 'certbot')
        self.assertIn('--webroot', certbot)
        self.assertIn('--non-interactive', certbot)
        self.assertNotIn('--dry-run', certbot)
        self.assertEqual(certbot[certbot.index('--domain') + 1], 'example.com')
        # With a successful reload, the configuration and metadata become HTTPS.
        with patch.object(agent, 'DEMO', False), patch.object(agent, 'Path', side_effect=sandbox_path), patch.object(agent, 'setup_acme'), patch.object(agent, 'run'):
            agent.issue_tls(site, request)
        self.assertTrue(site['tls']['enabled'])
        self.assertIn('listen 443 ssl;', conf.read_text())

    def test_certbot_staging_does_not_enable_https(self):
        site = self.create()
        previous_tls = dict(site['tls'])
        with patch.object(agent, 'DEMO', False), patch.object(agent, 'setup_acme'), patch.object(agent, 'configure_nginx'), patch.object(agent, 'run') as command:
            agent.issue_tls(site, {'email': 'admin@example.com', 'agree_tos': True, 'dry_run': True})
        self.assertIn('--dry-run', command.call_args.args)
        self.assertEqual(site['tls'], previous_tls)


class HTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.base = Path(cls.temp.name)
        salt = '01' * 16
        with patch.object(server, 'DATA', cls.base):
            server.write_credential(salt, server.password_hash('test-password-123', salt))
        cls.patch = patch.multiple(server, DATA=cls.base, DEMO=True, JOBS={}, SESSIONS={}, ATTEMPTS={})
        cls.patch.start()
        cls.env = patch.dict(os.environ, {'NASCP_DEMO': '1'})
        cls.env.start()
        cls.http = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        cls.http.cached = server.agent({'op': 'snapshot'})
        threading.Thread(target=cls.http.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()
        cls.patch.stop()
        cls.env.stop()
        cls.temp.cleanup()

    def request(self, method, path, body=None, cookie='', csrf='', origin=True, host=None):
        port = self.http.server_port
        connection = http.client.HTTPConnection('127.0.0.1', port, timeout=5)
        headers = {'Host': host or f'127.0.0.1:{port}', 'Cookie': cookie, 'X-CSRF-Token': csrf, 'Content-Type': 'application/json'}
        if origin:
            headers['Origin'] = f'http://127.0.0.1:{port}'
        connection.request(method, path, json.dumps(body) if body is not None else None, headers)
        response = connection.getresponse()
        status, response_headers = response.status, dict(response.getheaders())
        data = response.read()
        connection.close()
        return status, response_headers, json.loads(data) if 'application/json' in response_headers.get('Content-Type', '') else data

    def login(self):
        code, headers, data = self.request('POST', '/api/login', {'username':'admin','password': 'test-password-123'})
        self.assertEqual(code, 200)
        self.assertIn('HttpOnly', headers['Set-Cookie'])
        self.assertIn('SameSite=Strict', headers['Set-Cookie'])
        return headers['Set-Cookie'].split(';')[0], data['csrf']

    def test_auth_origin_host_csrf_and_logout(self):
        self.assertEqual(self.request('GET', '/api/state')[0], 401)
        self.assertEqual(self.request('GET', '/', host='evil.example')[0], 403)
        self.assertEqual(self.request('POST', '/api/login', {'username':'admin','password':'test-password-123'}, origin=False)[0], 403)
        self.assertEqual(self.request('POST', '/api/login', {'username':'admin','password':'wrong'})[0], 401)
        cookie, csrf = self.login()
        self.assertEqual(self.request('POST', '/api/action', {'op': 'create', 'domain': 'a.com'}, cookie=cookie)[0], 403)
        self.assertEqual(self.request('GET', '/api/state', cookie=cookie)[0], 200)
        self.assertEqual(self.request('POST', '/api/logout', {}, cookie, csrf)[0], 200)
        self.assertEqual(self.request('GET', '/api/state', cookie=cookie)[0], 401)

    def test_every_management_action_requires_login(self):
        operations = ('create', 'install', 'toggle', 'files', 'read', 'write', 'acme_setup', 'tls_issue', 'ssh_setup', 'ssh_update', 'panel_assign', 'panel_remove', 'panel_setup', 'website_update', 'website_detail', 'node_control', 'node_install', 'database_create', 'database_password', 'database_delete', 'pma_setup', 'php_settings', 'php_extension', 'php_extensions', 'uninstall', 'pm2_setup', 'node_remove', 'website_delete', *server.filemanager.OPERATIONS)
        with patch.object(server, 'submit') as submit, patch.object(server, 'agent') as helper:
            for op in operations:
                with self.subTest(op=op):
                    code, _, data = self.request('POST', '/api/action', {'op': op, 'id': 'fake'})
                    self.assertEqual(code, 401)
                self.assertEqual(data, {'error': 'Please sign in.'})
            submit.assert_not_called()
            helper.assert_not_called()

    def test_expired_session_and_csrf_protect_tls_requests(self):
        cookie, csrf = self.login()
        request = {'op': 'tls_issue', 'id': 'fake', 'email': 'admin@example.com', 'agree_tos': True}
        with patch.object(server, 'submit') as submit:
            self.assertEqual(self.request('POST', '/api/action', request, cookie, 'invalid')[0], 403)
            submit.assert_not_called()
            token = cookie.split('=', 1)[1]
            server.SESSIONS[token]['expires'] = time.time() - 1
            self.assertEqual(self.request('POST', '/api/action', request, cookie, csrf)[0], 401)
            submit.assert_not_called()

    def test_authenticated_certificate_request_enters_job_queue(self):
        cookie, csrf = self.login()
        request = {'op': 'tls_issue', 'id': 'nas_test', 'email': 'admin@example.com', 'agree_tos': True, 'dry_run': True}
        with patch.object(server, 'submit', return_value={'job': 'test-job'}) as submit:
            code, _, data = self.request('POST', '/api/action', request, cookie, csrf)
        self.assertEqual(code, 202)
        self.assertEqual(data['job'], 'test-job')
        submit.assert_called_once_with(request)

    def test_authenticated_job_and_file_roundtrip(self):
        cookie, csrf = self.login()
        code, _, data = self.request('POST', '/api/action', {'op':'create','domain':'api.example.com'}, cookie, csrf)
        self.assertEqual(code, 202)
        job = data['job']
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            _, _, state = self.request('GET', '/api/state', cookie=cookie)
            status = next(j['status'] for j in state['jobs'] if j['id'] == job)
            if status in ('done', 'error'):
                break
            time.sleep(.05)
        self.assertEqual(status, 'done')
        _, _, state = self.request('GET', '/api/state', cookie=cookie)
        site = next(s for s in state['sites'] if s['domain'] == 'api.example.com')
        request = {'op':'write','id':site['id'],'path':'public/test.html','content':'<h1>NasCP</h1>'}
        self.assertEqual(self.request('POST','/api/action',request,cookie,csrf)[0],200)
        request['op']='read'
        self.assertEqual(self.request('POST','/api/action',request,cookie,csrf)[2],'<h1>NasCP</h1>')

    def test_security_headers_and_static_assets(self):
        for path in ['/', '/style.css', '/app.js', '/manage.js', '/files.js', '/i18n.js']:
            code, headers, body = self.request('GET', path)
            self.assertEqual(code, 200)
            self.assertIn("frame-ancestors 'none'", headers['Content-Security-Policy'])
            self.assertEqual(headers['X-Content-Type-Options'], 'nosniff')
            self.assertTrue(body)

    def test_binary_upload_download_and_mutation_csrf(self):
        cookie, csrf = self.login()
        server.agent({'op':'create','domain':'upload.example.test','runtime':'static'})
        site = next(s for s in server.agent({'op':'snapshot'})['sites'] if s['domain']=='upload.example.test')
        data = bytes(range(256))*900
        payload = {'op':'upload_begin','id':site['id'],'path':'public/binary.bin','total':len(data)}
        self.assertEqual(self.request('POST','/api/action',payload,cookie)[0],403)
        code,_,result = self.request('POST','/api/action',payload,cookie,csrf)
        self.assertEqual(code,200)
        token = result['upload']
        for offset in range(0,len(data),server.filemanager.CHUNK):
            content = data[offset:offset+server.filemanager.CHUNK]
            chunk = {'op':'upload_chunk','id':site['id'],'upload':token,'offset':offset,'content':base64.b64encode(content).decode(),'final':offset+len(content)==len(data)}
            self.assertEqual(self.request('POST','/api/action',chunk,cookie,csrf)[0],200)
        url = '/api/files/download?id='+site['id']+'&path=public/binary.bin'
        self.assertEqual(self.request('GET',url)[0],401)
        code,headers,body = self.request('GET',url,cookie=cookie)
        self.assertEqual(code,200);self.assertEqual(body,data)
        self.assertIn('attachment',headers['Content-Disposition'])

    def test_phpmyadmin_disabled_blocks_existing_proxy_and_protects_setting(self):
        cookie, csrf = self.login()
        payload = {'enabled': False}
        self.assertEqual(self.request('POST', '/api/pma/settings', payload)[0], 401)
        self.assertEqual(self.request('POST', '/api/pma/settings', payload, cookie)[0], 403)
        server.PMA_TICKETS['old-ticket'] = {'owner': 'old', 'expires': time.time() + 60}
        self.assertEqual(self.request('POST', '/api/pma/settings', payload, cookie, csrf)[0], 200)
        self.assertFalse(server.PMA_TICKETS)
        for path in ('/database-admin/index.php', '/database-admin/login?ticket=old-ticket',
                     '/database-admin/js/vendor/jquery/jquery.min.js'):
            self.assertEqual(self.request('GET', path, cookie=cookie)[0], 403)
        self.assertEqual(self.request('POST', '/api/pma/login', {'database': 'test'}, cookie, csrf)[0], 400)
        self.assertEqual(self.request('POST', '/api/pma/settings', {'enabled': True}, cookie, csrf)[0], 200)
        self.assertTrue(server.agent({'op': 'pma_status'})['enabled'])

    def test_phpmyadmin_tickets_are_session_bound_single_use_and_csrf_protected(self):
        import socketserver
        self.assertEqual(self.request('GET', '/database-admin/index.php')[0], 401)
        self.assertEqual(self.request('POST', '/api/pma/login', {'database':'test'})[0], 401)
        cookie, csrf = self.login()
        self.assertEqual(self.request('POST', '/api/pma/login', {'database':'test'}, cookie)[0], 403)
        self.assertEqual(self.request('POST', '/database-admin/index.php', {}, cookie, origin=False)[0], 403)
        self.assertEqual(self.request('POST', '/database-admin/nascp-signon.php', {}, cookie)[0], 403)
        received = []
        class Upstream(server.BaseHTTPRequestHandler):
            def do_POST(inner):
                received.append((inner.path, inner.rfile.read(int(inner.headers['Content-Length'])), inner.headers.get('Cookie', '')))
                inner.send_response(303)
                inner.send_header('Location', '/database-admin/index.php')
                inner.send_header('Set-Cookie', 'NASCP_PMA_SSO=test; Path=/database-admin/; Secure; HttpOnly')
                inner.send_header('Content-Length', '0')
                inner.end_headers()
            def log_message(inner, *args):
                pass
        with tempfile.TemporaryDirectory() as temp:
            path = str(Path(temp) / 'pma.sock')
            upstream = socketserver.UnixStreamServer(path, Upstream)
            threading.Thread(target=upstream.serve_forever, daemon=True).start()
            try:
                with patch.object(server, 'PMA_SOCKET', path), patch.object(server, 'agent', return_value={'payload':'private-credentials','signature':'signed'}):
                    code, _, minted = self.request('POST', '/api/pma/login', {'database':'test'}, cookie, csrf)
                    self.assertEqual(code, 200)
                    self.assertNotIn('private-credentials', json.dumps(minted))
                    other_cookie, _ = self.login()
                    self.assertEqual(self.request('GET', minted['url'], cookie=other_cookie)[0], 403)
                    code, headers, _ = self.request('GET', minted['url'], cookie=cookie)
                    self.assertEqual(code, 303)
                    self.assertIn('Secure', headers['Set-Cookie'])
                    self.assertEqual(received[0][0], '/database-admin/nascp-signon.php')
                    self.assertIn(b'private-credentials', received[0][1])
                    self.assertNotIn('nascp_session', received[0][2])
                    self.assertEqual(self.request('GET', minted['url'], cookie=cookie)[0], 403)
            finally:
                upstream.shutdown(); upstream.server_close()

    def test_notification_access_progress_and_read_security(self):
        key = 'notification-test'
        with server.LOCK:
            server.JOBS[key] = {'id': key, 'label': 'install', 'status': 'running', 'log': 'APT output', 'read': False, 'created': time.time()}
        try:
            self.assertEqual(self.request('GET', '/api/jobs/' + key)[0], 401)
            self.assertEqual(self.request('POST', '/api/notifications/read', {'id': key})[0], 401)
            self.assertEqual(self.request('POST', '/api/notifications/read-all', {})[0], 401)
            cookie, csrf = self.login()
            self.assertEqual(self.request('POST','/api/notifications/read-all',{},cookie)[0],403)
            self.assertEqual(self.request('POST','/api/notifications/read-all',{},cookie,csrf)[0],200)
            self.assertFalse(server.JOBS[key]['read'])
            self.assertEqual(self.request('GET', '/api/jobs/' + key, cookie=cookie)[2]['log'], 'APT output')
            self.assertEqual(self.request('POST', '/api/notifications/read', {'id': key}, cookie)[0], 403)
            self.assertEqual(self.request('POST', '/api/notifications/read', {'id': key}, cookie, csrf)[0], 400)
            self.assertNotIn('log', next(j for j in server.job_snapshot() if j['id'] == key))
            with server.LOCK:
                server.JOBS[key]['status'] = 'done'
            self.assertEqual(self.request('POST', '/api/notifications/read', {'id': key}, cookie, csrf)[0], 200)
            self.assertTrue(self.request('GET', '/api/jobs/' + key, cookie=cookie)[2]['read'])
            self.assertEqual(self.request('GET', '/api/jobs/does-not-exist', cookie=cookie)[0], 404)
        finally:
            with server.LOCK:
                server.JOBS.pop(key, None)


class NotificationTests(unittest.TestCase):
    def test_process_messages_are_english_and_package_output_stays_verbatim(self):
        with patch.object(server,'JOBS',{'job':{'id':'job','status':'running'}}):
            server.job_log('job','Proses dimulai.\n')
            server.job_log('job','  npm http fetch GET 200\n')
            server.job_log('job','MariaDB sudah memiliki data. Upgrade mayor perlu backup dan migrasi manual.\n')
            output=server.JOBS['job']['log']
            self.assertIn('Process started.',output)
            self.assertIn('  npm http fetch GET 200\n',output)
            self.assertIn('MariaDB already has data.',output)
            self.assertNotIn('Proses dimulai',output)

    def test_live_logs_are_bounded_and_only_errors_persist(self):
        with tempfile.TemporaryDirectory() as temp, patch.multiple(server, DATA=Path(temp), JOBS={}):
            job = {'id': 'job', 'label': 'install', 'status': 'running', 'read': False, 'created': time.time()}
            server.JOBS['job'] = job
            server.save_job(job)
            server.job_log('job', 'x' * 70000 + '\x1b[31mREADY\x1b[0m\n')
            self.assertEqual(len(job['log']), 65536)
            self.assertTrue(job['log'].endswith('READY\n'))
            server.JOBS.clear()
            server.load_jobs()
            self.assertEqual(server.JOBS['job']['status'], 'error')
            self.assertIn('interrupted', server.JOBS['job']['error'])
            self.assertNotIn('log',server.JOBS['job'])
            server.JOBS['job'].update(status='done', read=True)
            server.save_job(server.JOBS['job'])
            server.JOBS.clear()
            server.load_jobs()
            self.assertEqual(server.JOBS['job']['status'], 'done')
            self.assertTrue(server.JOBS['job']['read'])
            self.assertNotIn('log',server.JOBS['job'])
            server.JOBS['job'].update(status='error',log='failure details')
            server.save_job(server.JOBS['job']);server.JOBS.clear();server.load_jobs()
            self.assertEqual(server.JOBS['job']['log'],'failure details')
            self.assertEqual((Path(temp) / 'notifications.sqlite3').stat().st_mode & 0o777, 0o600)

    def test_socket_progress_frames_precede_final_result(self):
        messages = []
        with patch.object(server, 'DEMO', False), patch.object(server.socket, 'socket') as factory:
            stream = factory.return_value.__enter__.return_value.makefile.return_value.__enter__.return_value
            stream.readline.side_effect = [b'{"progress":"Downloading...\\n"}\n', b'{"result":{"ok":true}}\n']
            self.assertEqual(server.agent({'op': 'install'}, messages.append), {'ok': True})
        self.assertEqual(messages, ['Downloading...\n'])

    def test_command_stream_retains_stdout_and_reports_failure(self):
        import sys
        messages = []
        with patch.object(agent, 'PROGRESS', messages.append):
            output = agent.run(sys.executable, '-c', 'import sys; print("package ready"); print("notice", file=sys.stderr)')
            self.assertEqual(output, 'package ready')
            self.assertIn('package ready', ''.join(messages))
            self.assertIn('notice', ''.join(messages))
            with self.assertRaisesRegex(ValueError, 'failure output'):
                agent.run(sys.executable, '-c', 'import sys; print("failure output", file=sys.stderr); sys.exit(1)')


class PanelDomainTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.patch = patch.multiple(agent, DEMO=True, BASE=self.base, ROOT=self.base / 'sites', PANEL_DIR=self.base / 'panel', PANEL_VHOST=self.base / 'panel.conf')
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.temp.cleanup()

    def test_assign_test_remove_and_site_conflict(self):
        request = {'op': 'panel_assign', 'domain': 'panel.example.com', 'email': 'admin@example.com', 'agree_tos': True, 'dry_run': True}
        agent.dispatch(request)
        self.assertFalse(agent.load().get('panel', {}).get('domain'))
        agent.dispatch({**request, 'dry_run': False})
        self.assertEqual(agent.dispatch({'op': 'snapshot'})['panel']['domain'], 'panel.example.com')
        with self.assertRaises(ValueError):
            agent.dispatch({'op': 'create', 'domain': 'panel.example.com'})
        agent.dispatch({'op': 'panel_remove'})
        self.assertFalse(agent.load()['panel']['domain'])
        agent.dispatch({'op': 'create', 'domain': 'panel.example.com'})
        with self.assertRaises(ValueError):
            agent.dispatch(request)

    def test_validation_and_proxy_tls_verification(self):
        state = agent.load()
        request = {'domain': 'panel.example.com', 'email': 'admin@example.com', 'agree_tos': True}
        for changed in ({'domain': 'example.com'}, {'domain': 'panel.example.com;id'}, {'agree_tos': False}, {'email': 'invalid'}, {'dry_run': 'false'}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                agent.update_panel_domain(state, {**request, **changed})
        config = agent.panel_nginx('panel.example.com', secure=True)
        self.assertIn('proxy_pass https://127.0.0.1:3907;', config)
        self.assertIn('proxy_ssl_verify on;', config)
        self.assertIn('proxy_ssl_name localhost;', config)
        self.assertIn('return 308 https://panel.example.com$request_uri;', config)
        self.assertIn('location ^~ /.well-known/acme-challenge/', config)

    def test_acme_failure_keeps_old_domain_and_vhost(self):
        state = {'sites': [], 'panel': {'domain': 'old.example.com', 'addresses': ['127.0.0.1']}}
        old = agent.panel_nginx('old.example.com', secure=True)
        agent.PANEL_VHOST.write_text(old)
        def command(*args, **kwargs):
            if args[0] == 'certbot':
                raise ValueError('DNS validation failed')
        with patch.object(agent, 'DEMO', False), patch.object(agent, 'setup_panel_access'), patch.object(agent, 'setup_acme'), patch.object(agent, 'export_panel_policy'), patch.object(agent, 'run', side_effect=command):
            with self.assertRaisesRegex(ValueError, 'DNS validation'):
                agent.update_panel_domain(state, {'domain': 'new.example.com', 'email': 'admin@example.com', 'agree_tos': True})
        self.assertEqual(state['panel']['domain'], 'old.example.com')
        self.assertEqual(agent.PANEL_VHOST.read_text(), old)

    def test_tls_reload_failure_restores_old_policy(self):
        state = {'sites': [], 'panel': {'domain': 'old.example.com'}}
        agent.PANEL_VHOST.write_text('old working configuration')
        reloads = []
        def command(*args, **kwargs):
            if args == ('systemctl', 'reload', 'nginx'):
                reloads.append(1)
                if len(reloads) == 2:
                    raise ValueError('reload failed')
        with patch.object(agent, 'DEMO', False), patch.object(agent, 'setup_panel_access'), patch.object(agent, 'setup_acme'), patch.object(agent, 'export_panel_policy'), patch.object(agent, 'disable_panel_renewal'), patch.object(agent, 'run', side_effect=command):
            with self.assertRaisesRegex(ValueError, 'reload failed'):
                agent.update_panel_domain(state, {'domain': 'new.example.com', 'email': 'admin@example.com', 'agree_tos': True})
        self.assertEqual(state['panel']['domain'], 'old.example.com')
        self.assertEqual(agent.PANEL_VHOST.read_text(), 'old working configuration')


class PublicPanelHTTPSTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.base = Path(cls.temp.name)
        cls.cert, cls.key = cls.base / 'cert.pem', cls.base / 'key.pem'
        subprocess.run(['openssl', 'req', '-x509', '-newkey', 'ec', '-pkeyopt', 'ec_paramgen_curve:P-256', '-nodes', '-days', '1', '-subj', '/CN=localhost', '-addext', 'subjectAltName=IP:127.0.0.1,DNS:localhost', '-keyout', str(cls.key), '-out', str(cls.cert)], check=True, capture_output=True)
        salt = '02' * 16
        with patch.object(server, 'DATA', cls.base):
            server.write_credential(salt, server.password_hash('test-password-123', salt))
        (cls.base / 'state.json').write_text(json.dumps({'panel': {'domain': 'panel.example.test'}}))
        cls.patch = patch.multiple(server, DEMO=True, DATA=cls.base, PANEL_CERT=cls.cert, PANEL_KEY=cls.key, ATTEMPTS={}, SESSIONS={})
        cls.patch.start()
        cls.http = server.PublicHTTPServer(('127.0.0.1', 0), server.Handler)
        cls.http.context()
        cls.context = ssl.create_default_context(cafile=str(cls.cert))
        threading.Thread(target=cls.http.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()
        cls.patch.stop()
        cls.temp.cleanup()

    def request(self, method='GET', path='/', body=None, secure=True, host=None, origin=None, headers=None):
        port = self.http.server_port
        connection = http.client.HTTPSConnection('127.0.0.1', port, context=self.context, timeout=5) if secure else http.client.HTTPConnection('127.0.0.1', port, timeout=5)
        host = host or f'127.0.0.1:{port}'
        request_headers = {'Host': host, 'Origin': origin or ('https' if secure else 'http') + '://' + host, 'Content-Type': 'application/json', **(headers or {})}
        connection.request(method, path, json.dumps(body) if body is not None else None, request_headers)
        response = connection.getresponse()
        result = response.status, dict(response.getheaders()), response.read()
        connection.close()
        return result

    def test_ip_port_tls_and_http_redirect(self):
        self.assertEqual(self.request()[0], 200)
        code, headers, _ = self.request(secure=False)
        self.assertEqual(code, 308)
        self.assertEqual(headers['Location'], f'https://127.0.0.1:{self.http.server_port}/')
        self.assertEqual(self.request('POST', '/api/login', {'username':'admin','password': 'test-password-123'}, secure=False)[0], 403)

    def test_secure_login_and_ignored_forwarded_headers(self):
        code, headers, _ = self.request('POST', '/api/login', {'username':'admin','password': 'test-password-123'})
        self.assertEqual(code, 200)
        self.assertIn('; Secure', headers['Set-Cookie'])
        self.assertEqual(self.request('POST', '/api/login', {'username':'admin','password': 'test-password-123'}, origin=f'http://127.0.0.1:{self.http.server_port}', headers={'X-Forwarded-Proto': 'http'})[0], 403)

    def test_host_allowlist_and_domain_login(self):
        self.assertEqual(self.request(host='evil.example.test')[0], 403)
        self.assertEqual(self.request(host='panel.example.test')[0], 200)
        self.assertEqual(self.request('POST', '/api/login', {'username':'admin','password': 'test-password-123'}, host='panel.example.test')[0], 200)
        self.assertEqual(self.request('POST', '/api/action', {'op': 'panel_remove'}, host='panel.example.test')[0], 401)


class SSHAccessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.keys_temp = tempfile.TemporaryDirectory()
        key_file = Path(cls.keys_temp.name) / 'test_ed25519'
        subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-C', 'nascp-test', '-f', str(key_file)], check=True)
        cls.key = key_file.with_suffix('.pub').read_text().strip()

    @classmethod
    def tearDownClass(cls):
        cls.keys_temp.cleanup()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.patch = patch.multiple(agent, DEMO=True, BASE=self.base, ROOT=self.base / 'sites')
        self.patch.start()
        agent.dispatch({'op': 'create', 'domain': 'ssh.example.com'})
        self.site = agent.load()['sites'][0]

    def tearDown(self):
        self.patch.stop()
        self.temp.cleanup()

    def test_valid_key_dedup_and_invalid_key_rejection(self):
        self.assertEqual(agent.normalize_ssh_keys(f'\n{self.key}\r\n{self.key}\n'), [self.key])
        for value in ('-----BEGIN OPENSSH PRIVATE KEY-----', 'command="id" ' + self.key,
                      'ssh-ed25519 !!!bad!!!', 'ssh-rsa ' + self.key.split()[1], self.key + '\x00', 'x' * 32769):
            with self.subTest(value=value[:40]), self.assertRaises(ValueError):
                agent.normalize_ssh_keys(value)
        # Correct algorithm prefix with a truncated wire payload must fail OpenSSH parsing.
        blob = base64.b64encode((11).to_bytes(4, 'big') + b'ssh-ed25519').decode()
        with self.assertRaises(ValueError):
            agent.normalize_ssh_keys('ssh-ed25519 ' + blob)

    def test_shell_defaults_and_enable_disable_are_persistent(self):
        self.assertEqual(self.site['ssh']['shell'], '/bin/bash')
        self.assertFalse(self.site['ssh']['enabled'])
        request = {'op': 'ssh_update', 'id': self.site['id'], 'enabled': True, 'keys': self.key}
        agent.dispatch(request)
        self.assertTrue(agent.load()['sites'][0]['ssh']['enabled'])
        agent.dispatch({**request, 'enabled': False})
        ssh = agent.load()['sites'][0]['ssh']
        self.assertFalse(ssh['enabled'])
        self.assertEqual(ssh['shell'], '/bin/bash')
        self.assertEqual(ssh['keys'], [self.key])
        for changed in ({'enabled': 'true'}, {'keys': ''}, {'id': 'root'}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                agent.dispatch({**request, **changed})

    def effective_config(self):
        return '\n'.join(['authenticationmethods publickey', 'passwordauthentication no',
                          'kbdinteractiveauthentication no', 'authorizedkeyscommand none',
                          'trustedusercakeys none', 'disableforwarding yes',
                          'authorizedkeysfile /etc/ssh/nascp-authorized-keys/%u'])

    def test_production_keys_atomic_and_no_shell_or_sudo_grant(self):
        directory = self.base / 'root-owned-keys'
        directory.mkdir()
        account = SimpleNamespace(pw_dir=str(agent.ROOT / self.site['id']), pw_uid=1100)
        def commands(*args, **kwargs):
            return self.effective_config() if args[:2] == ('/usr/sbin/sshd', '-T') else ''
        with patch.multiple(agent, DEMO=False, SSH_KEYS=directory), patch.object(agent, 'setup_ssh'), patch.object(agent, 'normalize_ssh_keys', return_value=[self.key]), patch.object(agent.pwd, 'getpwnam', return_value=account), patch.object(agent, 'run', side_effect=commands) as run:
            agent.configure_ssh(self.site, {'enabled': True, 'keys': self.key})
            key_file = directory / self.site['id']
            self.assertEqual(key_file.read_text(), self.key + '\n')
            self.assertEqual(key_file.stat().st_mode & 0o777, 0o644)
            self.assertEqual(list(directory.iterdir()), [key_file])
            calls = [call.args for call in run.call_args_list]
            self.assertIn(('usermod', '--append', '--groups', 'nascp-sites', '--shell', '/bin/bash', self.site['id']), calls)
            self.assertFalse(any('sudo' in part for call in calls for part in call))
            password_call = next(call for call in run.call_args_list if call.args == ('chpasswd',))
            self.assertTrue(password_call.kwargs['input'].startswith(self.site['id'] + ':'))
            agent.configure_ssh(self.site, {'enabled': False, 'keys': self.key})
            self.assertEqual(key_file.read_text(), '')
            self.assertEqual(self.site['ssh']['shell'], '/bin/bash')

    def test_policy_conflict_does_not_write_keys(self):
        account = SimpleNamespace(pw_dir=str(agent.ROOT / self.site['id']), pw_uid=1100)
        with patch.multiple(agent, DEMO=False, SSH_KEYS=self.base / 'keys'), patch.object(agent, 'setup_ssh'), patch.object(agent, 'normalize_ssh_keys', return_value=[self.key]), patch.object(agent.pwd, 'getpwnam', return_value=account), patch.object(agent, 'run', return_value='passwordauthentication yes'):
            with self.assertRaisesRegex(ValueError, 'overrides NasCP policy'):
                agent.configure_ssh(self.site, {'enabled': True, 'keys': self.key})
        self.assertFalse((self.base / 'keys').exists())

    def test_sshd_syntax_failure_restores_existing_admin_configuration(self):
        main = self.base / 'sshd_config'
        fragment = self.base / 'nascp-sites.conf'
        original = 'Port 2222\nPermitRootLogin prohibit-password\n'
        main.write_text(original)
        fragment.write_text('# previous policy\n')
        def commands(*args, **kwargs):
            if args == ('/usr/sbin/sshd', '-t'):
                raise ValueError('syntax failed')
        with patch.multiple(agent, DEMO=False, SSH_MAIN=main, SSH_CONFIG=fragment, SSH_KEYS=self.base / 'keys', SSH_RUNTIME=self.base / 'run-sshd'), patch.object(agent, 'ensure_ssh_group'), patch.object(agent, 'run', side_effect=commands) as command:
            with self.assertRaisesRegex(ValueError, 'syntax failed'):
                agent.setup_ssh()
        self.assertEqual(main.read_text(), original)
        self.assertEqual(fragment.read_text(), '# previous policy\n')
        self.assertNotIn(('systemctl', 'reload', 'ssh'), [call.args for call in command.call_args_list])


class CredentialSetupTests(unittest.TestCase):
    def test_production_helper_uses_local_socket_without_sudo(self):
        with patch.object(server, 'DEMO', False), patch.object(server.socket, 'socket') as socket_factory, patch.object(server.subprocess, 'run') as subprocess_run:
            connection = socket_factory.return_value.__enter__.return_value
            connection.makefile.return_value.__enter__.return_value.readline.return_value = b'{"result":{"ok":true}}\n'
            self.assertEqual(server.agent({'op': 'snapshot'}), {'ok': True})
            connection.connect.assert_called_once_with('/run/nascp-agent.sock')
            self.assertEqual(json.loads(connection.sendall.call_args.args[0]), {'op': 'snapshot'})
            subprocess_run.assert_not_called()

    def test_production_refuses_to_start_without_credentials(self):
        with tempfile.TemporaryDirectory() as temp, patch.multiple(server, DATA=Path(temp), DEMO=False), patch('sys.argv', ['nascp']), patch.object(server, 'ThreadingHTTPServer') as http:
            with self.assertRaisesRegex(SystemExit, 'Admin credentials are not configured'):
                server.main()
            http.assert_not_called()

    def test_password_requires_confirmation_and_is_stored_as_hash(self):
        with tempfile.TemporaryDirectory() as temp, patch.multiple(server, DATA=Path(temp), DEMO=False), patch('sys.argv', ['nascp', '--set-password']), patch('sys.stdin.isatty', return_value=True), patch.dict(os.environ, {}, clear=True):
            with patch('getpass.getpass', side_effect=['new-password-123', 'different-password']):
                with self.assertRaisesRegex(SystemExit, 'confirmation does not match'):
                    server.main()
            self.assertFalse((Path(temp) / 'auth.sqlite3').exists())
            with patch('getpass.getpass', side_effect=['new-password-123', 'new-password-123']):
                server.main()
            credential = Path(temp) / 'auth.sqlite3'
            config = server.read_credential()
            self.assertTrue(credential.read_bytes().startswith(b'SQLite format 3\0'))
            self.assertNotIn(b'new-password-123', credential.read_bytes())
            self.assertEqual(config['hash'], server.password_hash('new-password-123', config['salt']))
            self.assertEqual(credential.stat().st_mode & 0o777, 0o600)
            self.assertFalse((Path(temp) / 'auth.json').exists())

    def test_legacy_hash_migrates_without_password_or_credential_reset(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(server, 'DATA', Path(temp)):
            salt = '03' * 16
            old = {'salt': salt, 'hash': server.password_hash('legacy-secret-123', salt)}
            legacy = Path(temp) / 'auth.json'
            legacy.write_text(json.dumps(old))
            self.assertTrue(server.migrate_credentials())
            self.assertFalse(legacy.exists())
            self.assertEqual(server.read_credential(), old)
            self.assertTrue(server.migrate_credentials())
            self.assertNotIn(b'legacy-secret-123', (Path(temp) / 'auth.sqlite3').read_bytes())
            connection = sqlite3.connect(Path(temp) / 'auth.sqlite3')
            try:
                self.assertEqual(connection.execute('SELECT algorithm FROM admin_credentials').fetchall(), [('scrypt',)])
                self.assertEqual(connection.execute('SELECT COUNT(*) FROM admin_credentials').fetchone()[0], 1)
            finally:
                connection.close()

    def test_invalid_database_does_not_fall_back_to_old_json(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(server, 'DATA', Path(temp)):
            legacy = Path(temp) / 'auth.json'
            legacy.write_text(json.dumps({'salt': '04' * 16, 'hash': 'ab' * 64}))
            (Path(temp) / 'auth.sqlite3').write_bytes(b'corrupt database')
            with self.assertRaises(sqlite3.DatabaseError):
                server.migrate_credentials()
            self.assertTrue(legacy.exists())

    def test_failed_migration_keeps_legacy_hash(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(server, 'DATA', Path(temp)):
            legacy = Path(temp) / 'auth.json'
            legacy.write_text(json.dumps({'salt': '05' * 16, 'hash': 'ab' * 64}))
            with patch.object(server, 'write_credential', side_effect=OSError('disk full')):
                with self.assertRaises(OSError):
                    server.migrate_credentials()
            self.assertTrue(legacy.exists())

    def test_environment_password_cannot_bootstrap_without_terminal(self):
        with tempfile.TemporaryDirectory() as temp, patch.multiple(server, DATA=Path(temp), DEMO=False), patch('sys.argv', ['nascp', '--set-password']), patch('sys.stdin.isatty', return_value=False), patch.dict(os.environ, {'NASCP_INITIAL_PASSWORD': 'environment-secret-123'}), patch('getpass.getpass') as prompt:
            with self.assertRaisesRegex(SystemExit, 'interactive terminal'):
                server.main()
            prompt.assert_not_called()
            self.assertFalse((Path(temp) / 'auth.sqlite3').exists())

    def test_password_reset_replaces_only_hash_and_salt(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(server, 'DATA', Path(temp)):
            old_salt = '06' * 16
            server.write_credential(old_salt, server.password_hash('old-password-123', old_salt))
            with patch('sys.stdin.isatty', return_value=True), patch('getpass.getpass', side_effect=['new-password-123', 'new-password-123']):
                server.set_password_interactive()
            new = server.read_credential()
            self.assertNotEqual(new['salt'], old_salt)
            self.assertEqual(new['hash'], server.password_hash('new-password-123', new['salt']))
            self.assertNotEqual(new['hash'], server.password_hash('old-password-123', new['salt']))


if __name__ == '__main__':
    unittest.main()
