"""Publication and reproducible bundle regressions, with no external credentials."""
from contextlib import redirect_stdout
import hashlib
import io
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch
from tools import build_release,repository_audit


class PublicationTests(unittest.TestCase):
    def test_private_notes_credentials_and_local_artifacts_cannot_be_force_published(self):
        names=['docs/VM-VALIDATION.md','docs/DEVELOPMENT-NOTES.md','.credentials-test',
               'auth.sqlite-wal','auth.sqlite3-shm','auth.db-journal','backup.tar.xz',
               '.vscode/settings.json','.DS_Store','source.py~']
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            for name in names:
                file=root/name;file.parent.mkdir(parents=True,exist_ok=True);file.write_text('private fixture')
            findings=repository_audit.scan(root,names)
            self.assertEqual({name for name,_,_ in findings},set(names))

    def test_secret_findings_do_not_include_the_credential_value(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);secret='ghp_'+'a'*40
            (root/'bad.py').write_text('TOKEN='+repr(secret))
            findings=repository_audit.scan(root,['bad.py'])
            self.assertEqual(findings,[('bad.py',1,'GitHub token')])
            self.assertNotIn(secret,repr(findings))
            (root/'.env').write_text('PRIVATE=value')
            self.assertTrue(repository_audit.scan(root,['.env']))
            (root/'link.py').symlink_to(root/'bad.py')
            self.assertTrue(repository_audit.scan(root,['link.py']))
    def test_release_is_reproducible_and_has_no_local_state(self):
        with tempfile.TemporaryDirectory() as directory,patch.object(build_release,'OUTPUT',Path(directory)),redirect_stdout(io.StringIO()):
            build_release.main();archive=Path(directory)/(build_release.NAME+'.tar.gz');first=archive.read_bytes()
            build_release.main();self.assertEqual(archive.read_bytes(),first)
            checksum=Path(str(archive)+'.sha256').read_text()
            self.assertEqual(checksum,hashlib.sha256(first).hexdigest()+'  '+archive.name+'\n')
            with tarfile.open(archive) as bundle:
                names=bundle.getnames();prefix=build_release.NAME+'/'
                self.assertIn(prefix+'deploy/install-system.sh',names)
                self.assertIn(prefix+'VERSION',names)
                self.assertIn(prefix+'AGENTS.md',names)
                self.assertIn(prefix+'CHANGELOG.md',names)
                self.assertIn(prefix+'docs/SECURITY-AUDIT.md',names)
                self.assertNotIn(prefix+'docs/AUDIT.md',names)
                self.assertIn(prefix+'nascp/server.py',names)
                for member in bundle:
                    self.assertTrue(member.isfile())
                    self.assertNotIn('..',Path(member.name).parts)
                    self.assertFalse(set(Path(member.name).parts)&repository_audit.FORBIDDEN_PARTS)
                    self.assertNotIn('VM-VALIDATION.md',member.name)
                self.assertEqual(bundle.extractfile(prefix+'VERSION').read().decode().strip(),build_release.VERSION)
