"""Standalone installer tests: fixture HTTPS downloads, never install on the host."""
import gzip
import hashlib
from contextlib import redirect_stdout
from unittest.mock import patch
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
VERSION=(ROOT/'VERSION').read_text().strip()
NAME='nascp-'+VERSION


class BootstrapTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.bin=self.root/'bin';self.bin.mkdir();self.output=self.root/"download's folder"
        self.archive=self.root/(NAME+'.tar.gz');self.manifest=self.root/'manifest'
        self.calls=self.root/'requests';self.metadata=self.root/'metadata'
        self.metadata.write_text(json.dumps({'tag_name':'v'+VERSION,'draft':False,'prerelease':False}))
        self.marker=self.root/'MUST_NOT_EXECUTE'
        self.files={'VERSION':VERSION+'\n','deploy/install-system.sh':'#!/bin/bash\ntouch '+str(self.marker)+'\n','nascp/server.py':'# fixture\n','nascp/agent.py':'# fixture\n','static/index.html':'NasCP','bin/nascp_admin_setup':'# fixture\n'}
        self.bundle()
        curl=self.bin/'curl'
        curl.write_text('''#!/usr/bin/env python3
import json,os,sys,shutil
from pathlib import Path
args=sys.argv[1:];url=next(a for a in args if a.startswith('https://'));dest=Path(args[args.index('--output')+1])
assert args[args.index('--proto')+1]=='=https'
assert args[args.index('--proto-redir')+1]=='=https'
with open(os.environ['FIXTURE_CALLS'],'a') as f:f.write(url+'\\n')
if os.environ.get('FAIL_DOWNLOAD'):raise SystemExit(22)
source=os.environ['FIXTURE_METADATA'] if url.endswith('/releases/latest') else os.environ['FIXTURE_MANIFEST'] if url.endswith('.sha256') else os.environ['FIXTURE_ARCHIVE']
shutil.copyfile(source,dest)
''');curl.chmod(0o755)
        self.env={**os.environ,'PATH':str(self.bin)+os.pathsep+os.environ['PATH'],'FIXTURE_METADATA':str(self.metadata),'FIXTURE_ARCHIVE':str(self.archive),'FIXTURE_MANIFEST':str(self.manifest),'FIXTURE_CALLS':str(self.calls)}
    def tearDown(self):self.temp.cleanup()
    def bundle(self,extra=None):
        with tarfile.open(self.archive,'w:gz') as tar:
            for name,content in self.files.items():
                data=content.encode();info=tarfile.TarInfo(NAME+'/'+name);info.size=len(data);tar.addfile(info,io.BytesIO(data))
            if extra:
                info,data=extra;tar.addfile(info,io.BytesIO(data) if data is not None else None)
        self.manifest.write_text(hashlib.sha256(self.archive.read_bytes()).hexdigest()+'  '+self.archive.name+'\n')
    def run_bootstrap(self,*args,piped=False):
        command=['bash','-s','--'] if piped else ['bash',str(ROOT/'install.sh')]
        return subprocess.run(command+[str(a) for a in args],input=(ROOT/'install.sh').read_text() if piped else '',text=True,capture_output=True,env=self.env,cwd=self.root,timeout=15)
    def assert_clean_failure(self,result):
        self.assertNotEqual(result.returncode,0,result.stdout)
        self.assertFalse(self.marker.exists())
        self.assertFalse(list(self.output.glob('nascp-download.*')) if self.output.exists() else [])
    def test_piped_latest_download_verifies_without_executing_source(self):
        result=self.run_bootstrap('--download-only='+str(self.output),piped=True)
        self.assertEqual(result.returncode,0,result.stderr)
        sources=list(self.output.glob('*/source/'+NAME));self.assertEqual(len(sources),1)
        self.assertEqual((sources[0]/'VERSION').read_text().strip(),VERSION)
        self.assertFalse(self.marker.exists());self.assertEqual(sources[0].stat().st_mode&0o077,0)
        urls=self.calls.read_text().splitlines();self.assertEqual(len(urls),3)
        self.assertIn('/releases/download/v'+VERSION+'/',urls[1])
        self.assertIn('checksum and archive validation passed',result.stdout)
    def test_actual_release_bundle_is_accepted_by_standalone_bootstrap(self):
        from tools import build_release
        with patch.object(build_release,'OUTPUT',self.root),redirect_stdout(io.StringIO()):build_release.main()
        self.env['FIXTURE_MANIFEST']=str(self.archive)+'.sha256'
        result=self.run_bootstrap('--version='+VERSION,'--download-only='+str(self.output),piped=True)
        self.assertEqual(result.returncode,0,result.stderr)
        source=next(self.output.glob('*/source/'+NAME))
        self.assertEqual((source/'deploy/install-system.sh').read_bytes(),(ROOT/'deploy/install-system.sh').read_bytes())

    def test_pinned_version_skips_mutable_latest_metadata(self):
        result=self.run_bootstrap('--version='+VERSION,'--download-only='+str(self.output))
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(len(self.calls.read_text().splitlines()),2)
    def test_checksum_mismatch_cleans_private_download_directory(self):
        self.manifest.write_text('0'*64+'  '+self.archive.name+'\n')
        result=self.run_bootstrap('--download-only='+str(self.output));self.assert_clean_failure(result)
        self.assertIn('checksum mismatch',result.stderr)
    def test_archive_traversal_links_duplicates_and_expansion_are_rejected(self):
        malicious=[]
        for name in (NAME+'/../escaped','/tmp/nascp-bootstrap-escaped',NAME+'/public/../../escaped',NAME+'/VERSION'):
            info=tarfile.TarInfo(name);info.size=1;malicious.append((info,b'x'))
        for kind in (tarfile.SYMTYPE,tarfile.LNKTYPE,tarfile.FIFOTYPE):
            info=tarfile.TarInfo(NAME+'/link');info.type=kind;info.linkname='/etc/shadow';malicious.append((info,None))
        for entry in malicious:
            with self.subTest(name=entry[0].name,type=entry[0].type):
                self.bundle(entry);result=self.run_bootstrap('--download-only='+str(self.output));self.assert_clean_failure(result)
                self.assertIn('Unsafe release archive',result.stderr)
        # A large declared file must be rejected before its missing payload is read.
        info=tarfile.TarInfo(NAME+'/oversized');info.size=52428801
        with gzip.open(self.archive,'wb') as stream:stream.write(info.tobuf()+b'\0'*1024)
        self.manifest.write_text(hashlib.sha256(self.archive.read_bytes()).hexdigest()+'  '+self.archive.name+'\n')
        result=self.run_bootstrap('--download-only='+str(self.output));self.assert_clean_failure(result)
        self.assertIn('Expanded release exceeds',result.stderr)
    def test_missing_files_and_version_mismatch_fail_closed(self):
        del self.files['nascp/server.py'];self.bundle()
        result=self.run_bootstrap('--download-only='+str(self.output));self.assert_clean_failure(result)
        self.assertIn('Incomplete',result.stderr)
        self.files['nascp/server.py']='fixture';self.files['VERSION']='999.0.0';self.bundle()
        result=self.run_bootstrap('--download-only='+str(self.output));self.assert_clean_failure(result)
        self.assertIn('version mismatch',result.stderr)
    def test_invalid_release_metadata_and_download_failure(self):
        for value in ({'tag_name':'../../bad'},{'tag_name':'v'+VERSION,'draft':True},{'tag_name':'v'+VERSION,'prerelease':True}):
            self.metadata.write_text(json.dumps(value))
            self.assert_clean_failure(self.run_bootstrap('--download-only='+str(self.output)))
        self.env['FAIL_DOWNLOAD']='1'
        self.assert_clean_failure(self.run_bootstrap('--version='+VERSION,'--download-only='+str(self.output)))
    def test_help_and_invalid_options_do_not_download_or_install(self):
        result=self.run_bootstrap('--help',piped=True);self.assertEqual(result.returncode,0)
        self.assertIn('--overwrite',result.stdout)
        for argument in ('--repo=../../bad','--version=1;id','--unknown','--download-only='):
            self.assertNotEqual(self.run_bootstrap(argument).returncode,0)
        self.assertFalse(self.calls.exists());self.assertFalse(self.marker.exists())
    def test_overwrite_option_is_forwarded_and_download_only_stays_non_destructive(self):
        source=(ROOT/'install.sh').read_text()
        self.assertIn('--overwrite|--minimal|',source)
        result=self.run_bootstrap('--overwrite','--download-only='+str(self.output))
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertFalse(self.marker.exists())

    def test_bootstrap_cannot_auto_select_unverified_adjacent_source(self):
        # Guard the root-execution boundary even when tests run unprivileged.
        source=(ROOT/'install.sh').read_text()
        self.assertNotIn('BASH_SOURCE',source)
        self.assertEqual(source.count('bash "$source_dir/deploy/install-system.sh"'),1)
        self.assertLess(source.index('checksum and archive validation passed'),source.index('bash "$source_dir/deploy/install-system.sh"'))

    def test_unattended_install_is_rejected_before_downloading(self):
        result=self.run_bootstrap(piped=True)
        self.assertNotEqual(result.returncode,0)
        self.assertRegex(result.stderr,'interactive SSH terminal|root|sudo')
        self.assertFalse(self.calls.exists())
