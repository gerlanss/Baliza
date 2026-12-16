"""Keep treatment hints out of the common product request and require no applicant tests."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

LAB=Path(__file__).resolve().parent


class Neutral(unittest.TestCase):
    def test_common_messages(self):
        # Load in a fresh interpreter using the exact controller entry path.
        common=subprocess.check_output([sys.executable,'-B','-c','import api_run;print(api_run.SYSTEM)'],
                                      cwd=LAB).decode('utf8')
        brief=(LAB/'brief.md').read_text(encoding='utf8')
        request=(common+'\n'+brief).replace('@pawline.test','')
        self.assertNotRegex(request,re.compile(
            r'baliza|organiz|organi[sz]ation|fold(er|ers)|unittest|tests?\b|readme|document|comment|'
            r'responsibilit|maintena|boundary|regression|module|subpackage|package layout',re.I))
        self.assertEqual(brief.count('## Phase '),4)

    def test_submission_with_no_suite(self):
        with tempfile.TemporaryDirectory(dir=LAB) as td:
            root=Path(td)
            trial=root/'.trial'
            trial.mkdir()
            (trial/'run.py').write_bytes((LAB/'entrant.py').read_bytes())
            (trial/'phase').write_text('1')
            (trial/'task.md').write_text('Build a local app.')
            (trial/'go1').write_text('1')
            for action in ['start','finish']:
                out=subprocess.check_output([sys.executable,'-B','-I','.trial/run.py',action],cwd=root)
                self.assertNotRegex(out.lower(),b'baliza|test|readme|document|folder|comment')
            self.assertIn('"event": "finish"',(trial/'events.jsonl').read_text('utf8'))
