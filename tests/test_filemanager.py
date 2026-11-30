import base64
import gzip
import io
import json
import os
import stat
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from nascp import filemanager as fm


class FileManagerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.home=Path(self.temp.name)/'site';self.home.mkdir(mode=0o700)
        for name in ('public','private','tmp'):(self.home/name).mkdir(mode=0o700)
        self.outside=Path(self.temp.name)/'outside';self.outside.mkdir()
    def tearDown(self):self.temp.cleanup()
    def call(self,op,**data):return fm.handle(self.home,{'op':op,**data})
    def upload(self,path,data,overwrite=False):
        token=self.call('upload_begin',path=path,total=len(data),overwrite=overwrite)['upload']
        offset=0
        while True:
            chunk=data[offset:offset+fm.CHUNK];final=offset+len(chunk)==len(data)
            self.call('upload_chunk',upload=token,offset=offset,content=base64.b64encode(chunk).decode(),final=final)
            offset+=len(chunk)
            if final:break
        return token
    def zip(self,path,entries):
        with zipfile.ZipFile(self.home/path,'w',compression=zipfile.ZIP_DEFLATED) as package:
            for name,value in entries:package.writestr(name,value)
    def tar(self,path,entries):
        with tarfile.open(self.home/path,'w:gz') as package:
            for name,value in entries:
                member=tarfile.TarInfo(name);member.size=len(value);package.addfile(member,io.BytesIO(value))

    def test_binary_chunk_upload_and_download_are_exact(self):
        content=bytes(range(256))*2000
        self.upload('public/binary.bin',content)
        info=self.call('file_info',path='public/binary.bin');actual=b''
        while len(actual)<info['size']:
            chunk=self.call('download_chunk',path='public/binary.bin',offset=len(actual),stamp=info['stamp'])
            actual+=base64.b64decode(chunk['content'])
        self.assertEqual(actual,content)
        self.assertEqual(list((self.home/'tmp'/fm.INTERNAL).iterdir()),[])
        self.assertFalse(any(p.name.startswith('.nascp-fm-') for p in (self.home/'public').iterdir()))
    def test_empty_file_upload_and_explicit_overwrite(self):
        self.upload('public/empty',b'')
        self.assertEqual((self.home/'public/empty').stat().st_size,0)
        with self.assertRaises(ValueError):self.upload('public/empty',b'changed')
        self.upload('public/empty',b'changed',overwrite=True)
        self.assertEqual((self.home/'public/empty').read_bytes(),b'changed')
    def test_partial_upload_is_hidden_and_abort_removes_bytes(self):
        token=self.call('upload_begin',path='public/app.zip',total=100)['upload']
        self.call('upload_chunk',upload=token,offset=0,content=base64.b64encode(b'partial').decode())
        self.assertNotIn('app.zip',[e['name'] for e in self.call('files',path='public')])
        self.call('upload_abort',upload=token)
        self.assertFalse(any((self.home/'public').iterdir()))
    def test_upload_rejects_wrong_offset_size_and_symlink(self):
        token=self.call('upload_begin',path='public/file',total=10)['upload']
        with self.assertRaises(ValueError):self.call('upload_chunk',upload=token,offset=2,content='eA==')
        with self.assertRaises(ValueError):self.call('upload_chunk',upload=token,offset=0,content=base64.b64encode(b'x'*11).decode())
        self.call('upload_abort',upload=token)
        (self.home/'public/link').symlink_to(self.outside/'file')
        with self.assertRaises(ValueError):self.call('upload_begin',path='public/link',total=0,overwrite=True)
        with self.assertRaises(ValueError):self.call('upload_begin',path='public/large',total=fm.MAX_UPLOAD+1)
    def test_stale_uploads_are_cleaned(self):
        token=self.call('upload_begin',path='public/old',total=1)['upload']
        os.utime(self.home/'tmp'/fm.INTERNAL/token,(1,1))
        new=self.call('upload_begin',path='public/new',total=1)['upload']
        self.assertFalse((self.home/'public'/('.nascp-fm-'+token)).exists())
        self.call('upload_abort',upload=new)
    def test_dotenv_is_private_and_atomic_editor_does_not_truncate_on_error(self):
        self.upload('.env',b'SECRET=private')
        self.assertEqual((self.home/'.env').stat().st_mode&0o777,0o600)
        self.call('write',path='.env',content='NEW=secret')
        self.assertEqual((self.home/'.env').stat().st_mode&0o777,0o600)
        with self.assertRaises(ValueError):self.call('write',path='.env',content='a'*262145)
        self.assertEqual((self.home/'.env').read_text(),'NEW=secret')
        with self.assertRaises(ValueError):self.call('create_file',path='.env',content='')
        self.assertEqual((self.home/'.env').read_text(),'NEW=secret')
    def test_copy_move_rename_batch_and_delete(self):
        self.call('mkdir',path='public/source');self.call('mkdir',path='private/dest')
        self.call('create_file',path='public/source/a.txt',content='one')
        self.call('copy',path='public/source',destination='public/copy')
        self.call('rename',path='public/copy/a.txt',destination='public/copy/b.txt')
        self.call('file_batch',operation='move',paths=['public/copy/b.txt'],destination='private/dest')
        self.assertEqual((self.home/'private/dest/b.txt').read_text(),'one')
        with self.assertRaises(ValueError):self.call('delete',path='public/source',confirm='wrong')
        self.call('file_batch',operation='delete',paths=['public/source','public/copy'],confirm='DELETE')
        self.assertFalse((self.home/'public/source').exists())
        self.assertTrue((self.home/'private/dest/b.txt').exists())
    def test_directory_copy_rejects_symlinks_and_rolls_back_new_destination(self):
        self.call('mkdir',path='public/source')
        (self.home/'public/source/a').write_text('own')
        (self.home/'public/source/escape').symlink_to(self.outside)
        with self.assertRaises(ValueError):self.call('copy',path='public/source',destination='public/copy')
        self.assertFalse((self.home/'public/copy').exists())

    def test_trash_preserves_old_files_and_duplicate_names_until_30_days(self):
        paths=[]
        for content in ('first','second'):
            self.call('create_file',path='public/file.txt',content=content)
            os.utime(self.home/'public/file.txt',(1,1))
            with patch.object(fm.time,'time',return_value=2000000000):
                result=self.call('delete',path='public/file.txt',confirm=True)
            self.assertTrue(result['trashed'])
            paths.append(result['trash_path'])
            self.assertEqual((self.home/result['trash_path']).read_text(),content)
        self.assertNotEqual(*paths)
        self.assertEqual(fm.cleanup_trash(self.home,2000000000+fm.TRASH_RETENTION-1),0)
        self.assertEqual(fm.cleanup_trash(self.home,2000000000+fm.TRASH_RETENTION),2)
        self.assertEqual(list((self.home/'.trash').iterdir()),[])

    def test_permanent_batch_and_restore_from_trash(self):
        self.call('create_file',path='public/file',content='restore')
        result=self.call('delete',path='public/file',confirm=True)
        self.call('move',path=result['trash_path'],destination='public/file')
        self.assertEqual((self.home/'public/file').read_text(),'restore')
        self.call('file_batch',operation='delete',paths=['public/file'],confirm=True,permanent=True)
        self.assertFalse((self.home/'public/file').exists())
        self.assertEqual(len(list((self.home/'.trash').iterdir())),1)
        self.call('delete',path='.trash',confirm=True,permanent=True)
        self.assertFalse((self.home/'.trash').exists())

    def test_trash_delete_requires_explicit_permanent_and_boolean(self):
        self.call('create_file',path='public/file',content='safe')
        with self.assertRaises(ValueError):self.call('delete',path='public/file',confirm=True,permanent='false')
        self.assertTrue((self.home/'public/file').exists())
        result=self.call('delete',path='public/file',confirm=True)
        for op,data in [('delete',{'path':result['trash_path']}),('file_batch',{'operation':'delete','paths':[result['trash_path']]})]:
            with self.assertRaises(ValueError):self.call(op,confirm=True,**data)
        self.assertTrue((self.home/result['trash_path']).exists())

    def test_trash_cleanup_never_follows_links_or_removes_unrecognized_items(self):
        (self.outside/'keep').write_text('safe')
        (self.home/'.trash').symlink_to(self.outside)
        self.call('create_file',path='public/file',content='safe')
        with self.assertRaises(OSError):self.call('delete',path='public/file',confirm=True)
        with self.assertRaises(OSError):fm.cleanup_trash(self.home)
        self.assertTrue((self.home/'public/file').exists())
        (self.home/'.trash').unlink();(self.home/'.trash').mkdir()
        (self.home/'.trash'/('1-'+'a'*32)).symlink_to(self.outside)
        (self.home/'.trash/unrecognized').mkdir()
        self.assertEqual(fm.cleanup_trash(self.home),1)
        self.assertTrue((self.outside/'keep').exists())
        self.assertTrue((self.home/'.trash/unrecognized').exists())
    def test_no_copy_or_move_into_self_or_overwrite(self):
        self.call('mkdir',path='public/source');self.call('create_file',path='public/a',content='original')
        with self.assertRaises(ValueError):self.call('copy',path='public/source',destination='public/source/child')
        with self.assertRaises(OSError):self.call('move',path='public/source',destination='public/a')
        self.assertEqual((self.home/'public/a').read_text(),'original')
    def test_traversal_root_operations_and_parent_symlinks_are_rejected(self):
        (self.home/'public/link').symlink_to(self.outside)
        for path in ('../outside/file','/etc/passwd','public/../secret','public//file','public\\file','x\nheader'):
            with self.subTest(path=path),self.assertRaises(ValueError):self.call('write',path=path,content='bad')
        for op in ('delete','chmod','mkdir'):
            with self.subTest(op=op),self.assertRaises(ValueError):self.call(op,path='',confirm='',mode='777')
        with self.assertRaises(OSError):self.call('write',path='public/link/file',content='bad')
        self.assertFalse((self.outside/'file').exists())
    def test_permissions_and_zero_mode_recovery(self):
        self.call('create_file',path='private/config',content='data')
        self.call('chmod',path='private/config',mode='000')
        self.call('chmod',path='private/config',mode='600')
        self.assertEqual((self.home/'private/config').stat().st_mode&0o777,0o600)
        with self.assertRaises(ValueError):self.call('chmod',path='private/config',mode='4755')
    def test_download_detects_changes_and_binary_editor_is_rejected(self):
        (self.home/'public/file').write_bytes(b'\xff\x00')
        info=self.call('file_info',path='public/file')
        with self.assertRaises(ValueError):self.call('read',path='public/file')
        (self.home/'public/file').write_bytes(b'changed')
        with self.assertRaises(ValueError):self.call('download_chunk',path='public/file',stamp=info['stamp'],offset=0)
    def test_zip_and_tar_round_trip_preserve_content_and_secret_permissions(self):
        for extension in ('zip','tar.gz'):
            with self.subTest(extension=extension):
                self.call('mkdir',path='public/project-'+extension)
                root='public/project-'+extension
                self.call('write',path=root+'/index.html',content='hello')
                self.call('write',path=root+'/.env',content='TOKEN=private')
                self.call('compress',paths=[root],destination='private/archive.'+extension)
                destination='private/extracted-'+extension
                self.call('extract',path='private/archive.'+extension,destination=destination)
                copied=self.home/destination/('project-'+extension)
                self.assertEqual((copied/'index.html').read_text(),'hello')
                self.assertEqual((copied/'.env').stat().st_mode&0o777,0o600)
    def test_extract_merges_current_directory_with_opt_in_overwrite(self):
        self.zip('private/source.zip',[('nested/a.txt',b'new'),('.env',b'SECRET=new')])
        self.call('extract',path='private/source.zip',destination='public')
        (self.home/'public/nested/a.txt').write_text('original')
        with self.assertRaises(ValueError):self.call('extract',path='private/source.zip',destination='public')
        self.assertEqual((self.home/'public/nested/a.txt').read_text(),'original')
        self.call('extract',path='private/source.zip',destination='public',overwrite=True)
        self.assertEqual((self.home/'public/nested/a.txt').read_text(),'new')
        self.assertEqual((self.home/'public/.env').stat().st_mode&0o777,0o600)
    def test_zip_slip_absolute_windows_and_duplicate_paths_rejected(self):
        for name in ('../outside/file','/etc/passwd','C:/file','..\\file','folder/../../file'):
            with self.subTest(name=name):
                self.zip('private/bad.zip',[(name,b'bad')])
                with self.assertRaises(ValueError):self.call('extract',path='private/bad.zip',destination='public')
        self.zip('private/duplicate.zip',[('a',b'1'),('./a',b'2')])
        with self.assertRaises(ValueError):self.call('extract',path='private/duplicate.zip',destination='public')
    def test_archive_links_devices_and_existing_destination_symlinks_rejected(self):
        with zipfile.ZipFile(self.home/'private/link.zip','w') as package:
            member=zipfile.ZipInfo('link');member.external_attr=(stat.S_IFLNK|0o777)<<16;package.writestr(member,'/etc')
        with self.assertRaises(ValueError):self.call('extract',path='private/link.zip',destination='public')
        for kind in (tarfile.SYMTYPE,tarfile.LNKTYPE,tarfile.FIFOTYPE,tarfile.CHRTYPE):
            with tarfile.open(self.home/'private/link.tar.gz','w:gz') as package:
                member=tarfile.TarInfo('link');member.type=kind;member.linkname='/etc/passwd';package.addfile(member)
            with self.subTest(kind=kind),self.assertRaises(ValueError):self.call('extract',path='private/link.tar.gz',destination='public')
        (self.home/'public/nested').symlink_to(self.outside)
        self.zip('private/link.zip',[('nested/file',b'no')])
        with self.assertRaises(ValueError):self.call('extract',path='private/link.zip',destination='public',overwrite=True)
        self.assertFalse((self.outside/'file').exists())
    def test_tar_dot_prefix_and_large_metadata_limits(self):
        self.tar('private/app.tar.gz',[('./folder/file.txt',b'hello')])
        self.call('extract',path='private/app.tar.gz',destination='public')
        self.assertEqual((self.home/'public/folder/file.txt').read_text(),'hello')
        self.zip('private/large.zip',[('a',b'a'*1000)])
        with patch.object(fm,'MAX_EXPANDED',100),self.assertRaises(ValueError):self.call('extract',path='private/large.zip',destination='public')
        self.assertFalse((self.home/'public/a').exists())
    def test_internal_staging_paths_are_not_accessible(self):
        for path in ('tmp/.nascp-uploads/x','public/.nascp-fm-secret'):
            with self.assertRaises(ValueError):self.call('write',path=path,content='x')
    def test_archive_file_directory_conflict_is_rejected_before_writing(self):
        self.zip('private/conflict.zip',[('a',b'file'),('a/b',b'child')])
        with self.assertRaises(ValueError):self.call('extract',path='private/conflict.zip',destination='public')
        self.assertFalse((self.home/'public/a').exists())
    def test_compress_never_places_archive_in_source_or_overwrites(self):
        self.call('mkdir',path='public/app');self.call('write',path='public/app/a',content='x')
        with self.assertRaises(ValueError):self.call('compress',paths=['public/app'],destination='public/app/archive.zip')
        self.call('compress',paths=['public/app'],destination='private/app.zip')
        original=(self.home/'private/app.zip').read_bytes()
        with self.assertRaises(ValueError):self.call('compress',paths=['public/app'],destination='private/app.zip')
        self.assertEqual((self.home/'private/app.zip').read_bytes(),original)
