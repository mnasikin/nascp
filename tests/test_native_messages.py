"""Keep native backend/CLI diagnostics English without relying on GUI translation."""
import ast
from pathlib import Path
import re
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from nascp import server


ROOT = Path(__file__).resolve().parents[1]
INDONESIAN = re.compile(
    r'\b(?:tidak|belum|harus|sudah|gagal|periksa|ditemukan|pasang|diizinkan|'
    r'pengaturan|masukkan|terlebih|pilih|dihapus|disiapkan|ditambahkan|simulasi|'
    r'berjalan|sebelum|setelah|berhasil|dilepas|hanya|ukuran|terlalu|melebihi|'
    r'digunakan|terkait|disimpan|diaktifkan|dinonaktifkan|menunggu|kedaluwarsa|'
    r'silakan|jalankan|pemakaian|migrasikan|dikonfigurasi|karakter|ulangi|'
    r'diterapkan|tersedia|minimal|maksimal|bukan|sebagai|boleh|dapat|akan|'
    r'saat|dengan|atau|dan|yang|wajib|mengandung|konflik)\b', re.I)


class NativeMessageTests(unittest.TestCase):
    def test_backend_literals_are_english_except_explicit_locale_content(self):
        failures = []
        for path in sorted((ROOT / 'nascp').glob('*.py')):
            if path.name == 'logmessages.py':
                continue  # Legacy Indonesian-to-English job-history migration table.
            tree = ast.parse(path.read_text())
            localized = set()
            if path.name == 'nasai.py':
                for node in ast.walk(tree):
                    if isinstance(node, ast.IfExp) and ast.unparse(node.test) == "payload.get('language') == 'id'":
                        localized.update(id(value) for value in ast.walk(node.body))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
                    continue
                if id(node) in localized:
                    continue
                if path.name == 'nasai.py' and node.value.startswith(('(?i)', '(?im)')):
                    continue  # Match multilingual input; these are not output messages.
                if INDONESIAN.search(node.value):
                    failures.append(f'{path.name}:{node.lineno}: {node.value!r}')
        self.assertEqual(failures, [])

    def test_installed_cli_messages_are_english(self):
        failures = []
        for path in sorted((ROOT / 'bin').glob('nascp_*')):
            for number, line in enumerate(path.read_text().splitlines(), 1):
                if not line.lstrip().startswith('#') and INDONESIAN.search(line):
                    failures.append(f'{path.name}:{number}')
        self.assertEqual(failures, [])

    def test_internal_server_error_is_english_before_frontend_translation(self):
        handler = SimpleNamespace(handle_request=Mock(side_effect=RuntimeError('private detail')), reply=Mock())
        server.Handler.safe_request(handler)
        handler.reply.assert_called_once_with(500, {'error': 'Operation failed. Check journalctl -u nascp.'})


if __name__ == '__main__':
    unittest.main()
