"""Root-only integration test on an installed VPS; all fixture sites/keys are removed."""
import http.client
import argparse
import getpass
import ipaddress
import json
import os
import pwd
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import secrets
from pathlib import Path

PREFIX = 'vmcheck-' + secrets.token_hex(8)
CREATED_DOMAINS = set()

def cleanup():
    if os.geteuid() != 0 or not CREATED_DOMAINS or not Path('/opt/nascp/nascp/agent.py').exists():
        return
    import fcntl
    import importlib.util
    import re
    import shutil
    spec = importlib.util.spec_from_file_location('nascp_vm_helper', '/opt/nascp/nascp/agent.py')
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    with (helper.BASE / 'agent.lock').open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = helper.load()
        fixtures = [s for s in state['sites'] if s['domain'] in CREATED_DOMAINS]
        fixture_ids = {s['id'] for s in fixtures}
        fixture_databases = [d for d in state.get('databases', []) if d['site_id'] in fixture_ids]
        for database in fixture_databases:
            helper.management.cleanup_pma(helper, state, database=database['id'])
            helper.management.sql(helper, 'DROP DATABASE IF EXISTS `' + helper.management.db_identifier(database['name']) + "`; DROP USER IF EXISTS '" + helper.management.db_identifier(database['user']) + "'@'localhost';")
        state['databases'] = [d for d in state.get('databases', []) if d['site_id'] not in fixture_ids]
        php_versions = set()
        for site in fixtures:
            username = site['id']
            if not re.fullmatch(r'nas_[0-9a-f]{10}', username):
                raise RuntimeError('Invalid fixture user ID; cleanup stopped')
            if Path('/etc/systemd/system/nascp-' + username + '.service').exists():
                subprocess.run(['systemctl', 'disable', '--now', 'nascp-' + username], capture_output=True)
                Path('/etc/systemd/system/nascp-' + username + '.service').unlink(missing_ok=True)
            for pool in Path('/etc/php').glob(f'*/fpm/pool.d/{username}.conf'):
                php_versions.add(pool.parts[3])
                pool.unlink()
            Path('/etc/nascp/sites/' + username + '.env').unlink(missing_ok=True)
            Path('/etc/nascp/sites/' + username + '.pm2.json').unlink(missing_ok=True)
            certificate = Path('/etc/letsencrypt/live') / username
            if (certificate / '.nascp-test-fixture').exists():
                shutil.rmtree(certificate)
            Path('/etc/nginx/conf.d/nascp-' + username + '.conf').unlink(missing_ok=True)
            (helper.SSH_KEYS / username).unlink(missing_ok=True)
            try:
                pwd.getpwnam(username)
            except KeyError:
                pass
            else:
                subprocess.run(['pkill', '-KILL', '-u', username], capture_output=True)
                deadline = time.monotonic() + 15
                while True:
                    deleted = subprocess.run(['userdel', username], capture_output=True)
                    if deleted.returncode == 0:
                        break
                    if deleted.returncode != 8 or time.monotonic() >= deadline:
                        raise RuntimeError('Cleanup user gagal: ' + deleted.stderr.decode())
                    time.sleep(.2)
            home = helper.ROOT / username
            if home.exists():
                shutil.rmtree(home)
        state['sites'] = [s for s in state['sites'] if s['domain'] not in CREATED_DOMAINS]
        state['events'] = [e for e in state['events'] if not any(domain in e for domain in CREATED_DOMAINS) and not any(d['name'] in e for d in fixture_databases)]
        helper.save(state)
    subprocess.run(['systemctl', 'daemon-reload'], check=True)
    for version in php_versions:
        pools = list(Path(f'/etc/php/{version}/fpm/pool.d').glob('*.conf'))
        subprocess.run(['systemctl', 'reload' if pools else 'disable', *( [] if pools else ['--now']), f'php{version}-fpm'], check=True, capture_output=True)
    subprocess.run(['nginx', '-t'], check=True, capture_output=True)
    subprocess.run(['systemctl', 'reload', 'nginx'], check=True)
    print('CLEANUP_OK — temporary sites, users, services and SSH keys removed', flush=True)


def main():
    if os.geteuid() != 0 or not Path('/opt/nascp/nascp/server.py').exists():
        raise SystemExit('Jalankan sebagai root hanya pada VM pengujian NasCP.')
    parser = argparse.ArgumentParser(description='Tes sementara pada IP VM NasCP, tanpa loopback.')
    parser.add_argument('--host', required=True, help='Alamat IP VM yang akan diuji')
    target_host = parser.parse_args().host
    if ipaddress.ip_address(target_host).is_loopback:
        raise SystemExit('Gunakan IP VM, bukan alamat loopback.')
    if not sys.stdin.isatty():
        raise SystemExit('Tes memerlukan terminal interaktif untuk memasukkan password admin.')
    password = getpass.getpass('Password admin NasCP untuk pengujian (tidak disimpan): ')
    session = {'cookie': '', 'csrf': ''}

    def request(method, path, payload=None, auth=True, expected=200):
        connection = http.client.HTTPSConnection(target_host, 3907, timeout=30, context=ssl.create_default_context(cafile='/etc/nascp/panel.crt'))
        headers = {'Origin': 'https://' + target_host + ':3907', 'Content-Type': 'application/json'}
        if auth:
            headers.update(Cookie=session['cookie'], **{'X-CSRF-Token': session['csrf']})
        try:
            connection.request(method, path, json.dumps(payload) if payload is not None else None, headers)
            response = connection.getresponse()
            code, response_headers = response.status, dict(response.getheaders())
            data = json.loads(response.read())
        finally:
            connection.close()
        if code != expected:
            raise RuntimeError(f'{method} {path}: HTTP {code}, {data.get("error", "unexpected response")}')
        return data, response_headers

    def state():
        return request('GET', '/api/state')[0]

    def job(payload):
        data, _ = request('POST', '/api/action', payload, expected=202)
        deadline = time.monotonic() + 1200
        while time.monotonic() < deadline:
            snapshot = state()
            current = next(j for j in snapshot['jobs'] if j['id'] == data['job'])
            if current['status'] == 'error':
                raise RuntimeError(current.get('error', 'job failed'))
            if current['status'] == 'done':
                print('PASS job', payload['op'], payload.get('domain', payload.get('kind', '')), flush=True)
                return state()
            time.sleep(1)
        raise RuntimeError('Job timeout')

    request('GET', '/api/state', auth=False, expected=401)
    for op in ('create', 'read', 'write', 'ssh_update', 'tls_issue'):
        request('POST', '/api/action', {'op': op}, auth=False, expected=401)
    print('PASS unauthenticated management denied', flush=True)
    data, headers = request('POST', '/api/login', {'username':'admin','password': password}, auth=False)
    session.update(cookie=headers['Set-Cookie'].split(';')[0], csrf=data['csrf'])
    del password
    print('PASS admin login', flush=True)
    snapshot = state()
    for kind in ('php', 'node', 'mariadb'):
        version = snapshot['catalog'][kind][0]
        if not any(r['kind'] == kind and r['version'] == version for r in snapshot['runtimes']):
            raise RuntimeError(f'Runtime {kind} {version} belum terpasang; tes tidak memasang paket.')
    sites = {}
    for runtime in ('static', 'php', 'node'):
        host = PREFIX + '-' + runtime + '.nascp.test'
        site = next((s for s in snapshot['sites'] if s['domain'] == host), None)
        if not site:
            CREATED_DOMAINS.add(host)
            snapshot = job({'op': 'create', 'domain': host, 'runtime': runtime,
                            'version': '' if runtime == 'static' else snapshot['catalog'][runtime][0]})
            site = next(s for s in snapshot['sites'] if s['domain'] == host)
        if site['status'] != 'active':
            raise RuntimeError(f'Website {host} status {site["status"]}')
        sites[runtime] = site
    request('POST', '/api/action', {'op': 'write', 'id': sites['static']['id'], 'path': 'public/index.html', 'content': '<h1>NasCP VM static works</h1>'})
    request('POST', '/api/action', {'op': 'write', 'id': sites['php']['id'], 'path': 'public/index.php', 'content': '<?php echo "NasCP PHP ".PHP_VERSION;'})
    for runtime in ('static', 'php', 'node'):
        if runtime == 'node':job({'op':'node_control','id':sites[runtime]['id'],'command':'start'})
        connection = http.client.HTTPConnection(target_host, 80, timeout=10)
        connection.request('GET', '/index.php' if runtime == 'php' else '/', headers={'Host': sites[runtime]['domain']})
        response = connection.getresponse()
        body = response.read().decode()
        connection.close()
        expected = {'static': 'NasCP VM static works', 'php': 'NasCP PHP 8.6', 'node': 'Hello from NasCP'}[runtime]
        if response.status != 200 or expected not in body:
            raise RuntimeError(f'{runtime} HTTP {response.status}: {body[:200]}')
        print(f'PASS HTTP {runtime}: {body[:100]}', flush=True)
    for runtime, site in sites.items():
        command = 'id -un; pwd' + ('; node --version; npm --version' if runtime == 'node' else '')
        result = subprocess.run(['su', '-l', site['id'], '-c', command], capture_output=True, text=True, timeout=30)
        if result.returncode or result.stdout.splitlines()[:2] != [site['id'], '/srv/nascp/' + site['id']]:
            raise RuntimeError(f'su login failed: {result.stderr}')
        print('PASS su -l', runtime, result.stdout.splitlines(), flush=True)
    for source, target in ((sites['static'], sites['php']), (sites['php'], sites['static'])):
        account = pwd.getpwnam(source['id'])
        code = 'import os,sys\ntry:\n os.open(sys.argv[1],os.O_RDONLY|os.O_DIRECTORY)\nexcept PermissionError:\n sys.exit(0)\nelse:\n sys.exit(1)'
        result = subprocess.run([sys.executable, '-I', '-c', code, '/srv/nascp/' + target['id']], user=account.pw_uid, group=account.pw_gid, extra_groups=[], capture_output=True, timeout=10)
        if result.returncode:
            raise RuntimeError('Cross-website directory access was not denied')
    print('PASS bidirectional UID file isolation', flush=True)
    account = pwd.getpwnam(sites['static']['id'])
    code = 'import socket,sys\ns=socket.socket(socket.AF_UNIX)\ntry:\n s.connect("/run/nascp-agent.sock")\nexcept PermissionError:\n sys.exit(0)\nelse:\n sys.exit(1)'
    result = subprocess.run([sys.executable, '-I', '-c', code], user=account.pw_uid, group=account.pw_gid, extra_groups=[], capture_output=True, timeout=10)
    if result.returncode:
        raise RuntimeError('Website user could connect to privileged helper socket')
    print('PASS website UID denied helper socket', flush=True)
    with tempfile.TemporaryDirectory(prefix='nascp-ssh-test-') as directory:
        key = Path(directory) / 'id_ed25519'
        subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-C', 'nascp-temporary-vm-test', '-f', str(key)], check=True)
        site = sites['static']
        enabled = False
        try:
            job({'op': 'ssh_update', 'id': site['id'], 'enabled': True, 'keys': key.with_suffix('.pub').read_text()})
            enabled = True
            command = ['ssh', '-tt', '-o', 'BatchMode=yes', '-o', 'IdentitiesOnly=yes', '-o', 'StrictHostKeyChecking=accept-new', '-o', 'UserKnownHostsFile=' + directory + '/known_hosts', '-i', str(key), site['id'] + '@' + target_host, 'test -t 0 && id -un && pwd']
            result = subprocess.run(command, capture_output=True, text=True, timeout=20)
            if result.returncode or site['id'] not in result.stdout:
                raise RuntimeError('SSH public key / PTY failed: ' + result.stderr)
            print('PASS actual SSH public key login with PTY', flush=True)
            job({'op': 'ssh_update', 'id': site['id'], 'enabled': False, 'keys': ''})
            enabled = False
            denied = subprocess.run(command, capture_output=True, text=True, timeout=20)
            if denied.returncode != 255:
                raise RuntimeError('SSH key revocation did not reject new login')
            print('PASS SSH public key revocation', flush=True)
        finally:
            if enabled:
                payload = {'op': 'ssh_update', 'id': site['id'], 'enabled': False, 'keys': ''}
                subprocess.run(['/usr/bin/python3', '-I', '/opt/nascp/nascp/agent.py'], input=json.dumps(payload), text=True, check=True, capture_output=True)
    request('POST', '/api/logout', {})
    request('GET', '/api/state', expected=401)
    print('PASS logout invalidates session', flush=True)
    print('VM_SMOKE_TEST_OK', flush=True)


if __name__ == '__main__':
    try:
        main()
    finally:
        cleanup()
