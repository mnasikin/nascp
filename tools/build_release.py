"""Build a small installer archive from an explicit allowlist (no credentials)."""
import gzip
import hashlib
import io
import re
import tarfile
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSION = (ROOT / 'VERSION').read_text().strip()
if not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', VERSION):
    raise SystemExit('Invalid release VERSION')
NAME = 'nascp-' + VERSION
OUTPUT = ROOT / 'dist'
sys.path.insert(0,str(ROOT/'tools'))
from repository_audit import scan


def main():
    OUTPUT.mkdir(exist_ok=True)
    files = [ROOT / 'install.sh', ROOT / 'README.md', ROOT / 'SCREENSHOTS.md', ROOT / 'USAGE.md', ROOT / 'SECURITY.md', ROOT / 'AGENTS.md', ROOT / 'CHANGELOG.md', ROOT / 'VERSION']
    files.extend(ROOT/'docs'/name for name in ('CONFIGURATION.md','RELEASING.md','RELEASE-NOTES.md','SECURITY-AUDIT.md'))
    files.extend(sorted((ROOT/'docs'/'screenshots').glob('*.png')))
    if (ROOT/'LICENSE').is_file():files.append(ROOT/'LICENSE')
    for directory, pattern in [('nascp', '*.py'), ('nascp', '*.cjs'), ('static', '*.html'), ('static', '*.css'), ('static', '*.js'), ('static', '*.svg'), ('deploy', '*.sh'), ('deploy', 'nginx-logrotate.conf'), ('deploy', '*.service'), ('deploy', '*.socket'), ('deploy', '*.timer'), ('deploy', '*.php'), ('tests', '*.py'), ('tools', '*.py'), ('tools', '*.cjs'), ('bin', 'nascp_admin_setup'), ('bin', 'nascp_pwd_reset'), ('bin', 'nascp_security_reset'), ('bin', 'nascp_security_setup'), ('bin', 'nascp_dev_apply'), ('bin', 'nascp_mcp_stdio')]:
        files.extend(file for file in sorted((ROOT / directory).glob(pattern)) if file.is_file() or file.is_symlink())
    findings=scan(ROOT,[str(file.relative_to(ROOT)) for file in files])
    if findings:
        raise SystemExit('Release audit rejected files: '+', '.join(name+': '+reason for name,_,reason in findings))
    destination = OUTPUT / f'{NAME}.tar.gz'
    with destination.open('wb') as output, gzip.GzipFile(filename='', mode='wb', fileobj=output, mtime=0) as compressed, tarfile.open(fileobj=compressed, mode='w|') as archive:
        for file in files:
            if not file.is_file() or file.is_symlink():
                raise SystemExit(f'Invalid release file: {file}')
            data = file.read_bytes()
            info = tarfile.TarInfo(f'{NAME}/{file.relative_to(ROOT)}')
            info.size = len(data)
            info.mode = 0o755 if file.name == 'install.sh' or file.parent.name == 'bin' else 0o644
            archive.addfile(info, io.BytesIO(data))
    checksum = hashlib.sha256(destination.read_bytes()).hexdigest()
    (OUTPUT / f'{NAME}.tar.gz.sha256').write_text(f'{checksum}  {destination.name}\n')
    print(destination)
    print(f'SHA256 {checksum}')


if __name__ == '__main__':
    main()
