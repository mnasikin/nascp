"""Check the Git publication set without printing matched credential values.

This is a bounded heuristic check, not a guarantee that every secret is detected.
"""
import argparse
import re
import subprocess
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
PATTERNS={
    'private key':re.compile(rb'-----BEGIN (?:[A-Z0-9]+ )?PRIVATE KEY-----\s+[A-Za-z0-9+/=\s]{80,}-----END (?:[A-Z0-9]+ )?PRIVATE KEY-----'),
    'GitHub token':re.compile(rb'\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{50,})\b'),
    'AWS access key':re.compile(rb'\b(?:AKIA|ASIA)[A-Z0-9]{16}\b'),
    'provider API token':re.compile(rb'\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{32,}\b'),
    'Google API key':re.compile(rb'\bAIza[A-Za-z0-9_-]{35}\b'),
}
FORBIDDEN_PARTS={'.aws','.codex','.agents','.nascp','.venv','__pycache__','node_modules','dist','.idea','.vscode'}
FORBIDDEN_SUFFIXES={'.pem','.key','.p12','.pfx','.sqlite','.sqlite3','.db','.sql','.log','.pyc','.zip','.gz','.xz','.tgz','.swp','.swo'}
FORBIDDEN_NAMES={'VM-VALIDATION.md','DEVELOPMENT-NOTES.md','.DS_Store','Thumbs.db'}


def publication_files(root):
    result=subprocess.run(['git','-C',str(root),'ls-files','--cached','--others','--exclude-standard','-z'],check=True,capture_output=True)
    return sorted(set(p for p in result.stdout.decode().split('\0') if p))


def scan(root,names):
    findings=[]
    for name in names:
        relative=Path(name);file=root/relative
        if relative.is_absolute() or '..' in relative.parts:
            findings.append((name,0,'unsafe publication path'));continue
        if file.is_symlink():findings.append((name,0,'symlink requires manual review'));continue
        if not file.is_file():continue
        if set(relative.parts)&FORBIDDEN_PARTS or relative.suffix in FORBIDDEN_SUFFIXES or relative.name in FORBIDDEN_NAMES or relative.name.endswith('~') or relative.name=='.env' or relative.name.startswith(('.env.','.credentials','id_rsa','id_ed25519')) or re.search(r'\.(?:sqlite3?|db)-(?:wal|shm|journal)$', relative.name):
            findings.append((name,0,'local state, credential or generated artifact must not be published'));continue
        if file.stat().st_size>2*1048576:
            findings.append((name,0,'unexpected large publication file'));continue
        content=file.read_bytes()
        for reason,pattern in PATTERNS.items():
            for match in pattern.finditer(content):findings.append((name,content.count(b'\n',0,match.start())+1,reason))
    return findings


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--root',type=Path,default=ROOT);args=parser.parse_args()
    root=args.root.resolve();names=publication_files(root);findings=scan(root,names)
    for name,line,reason in findings:print(f'FAIL {name}:{line}: {reason} (value omitted)')
    if findings:raise SystemExit(1)
    print(f'PASS publication audit: {len(names)} files; no prohibited local files or recognized secret patterns.')


if __name__=='__main__':main()
