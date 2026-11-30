import re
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
