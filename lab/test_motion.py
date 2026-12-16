"""Checks for the English-first cut using synthetic timestamps and temporary media data."""
import base64
import re
import tempfile
import unittest
from pathlib import Path

from . import motion_captions, pawline_script, watch


class CaptionTests(unittest.TestCase):
    def test_both_languages_keep_script_text_and_stay_inside_scene(self):
        for key, _, english, portuguese in pawline_script.SCENES:
            for script in (english, portuguese):
                with self.subTest(scene=key, text=script):
                    cues = motion_captions.cues(script, [], 3.25, 10., 11.)
                    self.assertEqual(" ".join(" ".join(c.split()) for _, _, c in cues),script)
                    at = 3.25
                    for start, end, block in cues:
                        self.assertAlmostEqual(start,at)
                        self.assertLess(start,end)
                        self.assertLessEqual(len(block.splitlines()), 2)
                        self.assertTrue(all(len(line)<=42 for line in block.splitlines()))
                        at = end
                    self.assertAlmostEqual(at,13.25)

    def test_misheard_names_supply_timing_only(self):
        script="The agent used Baliza. The test caught both."
        words=[("The",0,.4),("agent",.4,1.),("used",1.,1.6),("Balsa.",1.6,2.1),
               ("The",3.,3.3),("test",3.3,3.6),("caught",3.6,4),("both.",4.,4.8)]
        cues=motion_captions.cues(script,words,5.,4.,5.)
        self.assertEqual([c for _,_,c in cues],["The agent used Baliza.","The test caught both."])
        self.assertAlmostEqual(cues[1][0],5.+2.88*.8)

    def test_filenames_and_english_chapters_are_shared_by_dub(self):
        with tempfile.TemporaryDirectory() as folder:
            home=Path(folder)
            master=home/"edit"/"studio"/"ready"
            master.mkdir(parents=True)
            (master/"chapters-en.txt").write_text(
                "[CHAPTER]\nTIMEBASE=1/24\nSTART=0\ntitle=Intro\n"
                "[CHAPTER]\nTIMEBASE=1/24\nSTART=91\ntitle=Results\n",encoding="utf8")
            for lang,line in [("en","Both tests."),("pt","Os dois testes.")]:
                (master/f"subtitles-{lang}.srt").write_text(
                    "1\n00:00:00,250 --> 00:00:02,250\n"+line+"\n",encoding="utf8")
            page=watch.main(home).read_text("utf8")
            self.assertIn('data-lang="en" aria-pressed="true"',page)
            self.assertIn('Pawline-Portuguese.mp4',page)
            self.assertIn('Pawline-Comparison.mp4',page)
            self.assertIn('Results',page)
            payloads=re.findall(r'text/vtt;charset=utf-8;base64,([^"]+)',page)
            self.assertEqual(len(payloads),2)
            self.assertIn('00:00:00.250',base64.b64decode(payloads[0]).decode())
            self.assertIn("Os dois testes.",base64.b64decode(payloads[1]).decode())
