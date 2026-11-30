"""Exercise the real installer terminal UI without installing anything."""
import errno
import os
from pathlib import Path
import pty
import select
import shlex
import signal
import time
import unittest

ROOT=Path(__file__).resolve().parents[1]
UI=ROOT/'deploy/installer-ui.sh'


class InstallerUITests(unittest.TestCase):
    def session(self,body,status=0,interrupt=False,term='xterm-256color'):
        script='set -Eeuo pipefail\nsource '+shlex.quote(str(UI))+'''\nexec 3<>/dev/tty
trap 'result=$?; nascp_ui_finish "$result"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
nascp_ui_start
'''+body+f'\nexit {status}\n'
        pid,fd=pty.fork()
        if pid==0:
            env={**os.environ,'TERM':term};env.pop('NASCP_INSTALLER_CONTEXT',None)
            os.execve('/bin/bash',['bash','-c',script],env)
        output=b'';answered=False;waited=False;deadline=time.monotonic()+10
        try:
            while time.monotonic()<deadline:
                ready,_,_=select.select([fd],[],[],0.1)
                if ready:
                    try:part=os.read(fd,65536)
                    except OSError as exc:
                        if exc.errno==errno.EIO:break
                        raise
                    if not part:break
                    output+=part
                    if not answered and interrupt and b'Test runtime prompt:' in output:
                        os.write(fd,b'\x03');answered=True
                    elif not answered and b'Press Enter to return to your terminal' in output:
                        os.write(fd,b'\n');answered=True
            else:raise AssertionError('Installer UI did not exit: '+repr(output))
            _,result=os.waitpid(pid,0);waited=True
            return os.waitstatus_to_exitcode(result),output
        finally:
            os.close(fd)
            if not waited:
                try:os.kill(pid,signal.SIGKILL)
                except ProcessLookupError:pass
                os.waitpid(pid,0)
    def test_embedded_bootstrap_ui_matches_shared_source(self):
        source=(ROOT/'install.sh').read_text()
        embedded=source.split('# BEGIN EMBEDDED INSTALLER UI\n',1)[1].split('# END EMBEDDED INSTALLER UI\n',1)[0]
        self.assertEqual(embedded,UI.read_text())
    def test_welcome_uses_separate_screen_and_restores_after_enter(self):
        code,output=self.session("nascp_ui_panel_urls() { printf 'Panel URL : https://192.0.2.41:3907\\n'; }; printf 'Runtime selection goes here.\\n'")
        self.assertEqual(code,0)
        self.assertEqual(output.count(b'\x1b[?1049h'),1)
        self.assertEqual(output.count(b'\x1b[?1049l'),1)
        self.assertIn(b'Welcome to NasCP',output)
        self.assertIn(b'Built with AI. Featuring AI. Owned by you.',output)
        self.assertLess(output.index(b'Welcome to NasCP'),output.index(b'Runtime selection'))
        self.assertIn(b'Press Enter',output)
        self.assertIn(b'NasCP installation completed.',output.split(b'\x1b[?1049l')[1])
        for screen in output.split(b'\x1b[?1049l'):
            self.assertIn(b'NASCP ADMIN LOGIN',screen)
            self.assertIn(b'Panel URL : https://192.0.2.41:3907',screen)
            self.assertIn(b'Username  : admin',screen)
            self.assertIn(b'Password  : the panel login password entered during setup',screen)
    def test_errors_remain_visible_until_acknowledged_and_exit_code_survives(self):
        code,output=self.session("printf 'Test download failed.\\n'",status=1)
        self.assertEqual(code,1)
        self.assertIn(b'exit 1',output)
        self.assertIn(b'Press Enter',output)
        self.assertEqual(output.count(b'\x1b[?1049l'),1)
        self.assertIn(b'exit status 1',output.split(b'\x1b[?1049l')[1])
    def test_ctrl_c_restores_terminal_without_waiting_for_enter(self):
        code,output=self.session("printf 'Test runtime prompt: '; read -r _",interrupt=True)
        self.assertEqual(code,130)
        self.assertEqual(output.count(b'\x1b[?1049l'),1)
        self.assertIn(b'cancelled',output)
        self.assertNotIn(b'Press Enter',output)
    def test_dumb_terminal_has_plain_welcome_without_escape_sequences(self):
        code,output=self.session("printf 'Plain installation output.\\n'",term='dumb')
        self.assertEqual(code,0);self.assertNotIn(b'\x1b',output)
        self.assertIn(b'Welcome to NasCP',output);self.assertNotIn(b'Press Enter',output)
    def test_child_installer_reuses_context_without_duplicate_banner_or_screen(self):
        child='source '+shlex.quote(str(UI))+"; nascp_ui_start; printf 'System installer child\\n'; nascp_ui_finish 0"
        code,output=self.session('bash -c '+shlex.quote(child))
        self.assertEqual(code,0)
        self.assertEqual(output.count(b'Welcome to NasCP'),1)
        self.assertEqual(output.count(b'\x1b[?1049h'),1)
        self.assertEqual(output.count(b'\x1b[?1049l'),1)
        self.assertIn(b'System installer child',output)
