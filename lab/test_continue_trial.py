"""Exercise the release driver with fake submissions and no network calls."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
from . import continue_trial as seq


class SequenceTest(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory(dir=seq.LAB)
        self.addCleanup(folder.cleanup)
        self.base=Path(folder.name)
        context=patch.object(seq,"RUN",self.base)
        context.start()
        self.addCleanup(context.stop)
        self.score={"checks":[{"name":"Reorder","ok":True,"detail":""}],"total":1,"passed":1}

    def test_no_release_after_stop(self):
        (self.base/"STOP").touch()
        with patch.object(seq,"launch") as call,self.assertRaises(RuntimeError):
            seq.main()
        call.assert_not_called()

    def test_product_only_follow_up(self):
        api={"checks":[dict(name="Export CSV",ok=False,detail="missing total")],"total":1,"passed":0}
        ui={"checks":[dict(name="Page layout",ok=False,detail="untrusted text")],"total":1,"passed":0}
        self.assertEqual(seq.failed_requirements(api,ui),["Export CSV (missing total)","Page layout"])
        with self.assertRaises(RuntimeError):
            seq.failed_requirements(dict(api,passed=1),ui)

    def test_never_reuse_previous_phase_before_pass(self):
        data=dict(self.score)
        (self.base/'scores.jsonl').write_text('\n'.join(
            json.dumps(dict(phase=1,arm=a,file='check.json')) for a in "AB"))
        (self.base/'check.json').write_text(json.dumps(data))
        ui=self.base/'ui/1'
        ui.mkdir(parents=True)
        (ui/'report.json').write_text(json.dumps(dict(A=data,B=data)))
        with patch.object(seq,'launch') as launch:
            launch.return_value.wait.return_value=0
            seq.validate(1)
            launch.assert_called_once_with('seal',1,log='seal-1-0')

    def test_all_phases_from_active_first_pair(self):
        (self.base/"start-1-start-0.json").write_text('{"status":"released"}')
        (self.base/"ui/1").mkdir(parents=True)
        (self.base/"ui/1/report.json").write_text("{}")
        (self.base/"Pawline-Real-Time.mp4").touch()
        for n in range(1,4):
            for a in 'AB':(self.base/f"phase-{n}-{a}.zip").touch()
        with (patch.object(seq,"complete",return_value=True),patch.object(seq,"ready",return_value=True),
              patch.object(seq,"latest_scores",return_value={'A':{},'B':{}}),
              patch.object(seq,"validate") as verify,patch.object(seq,"launch") as run,
              patch.object(seq.setup_run,"phase"),patch.object(seq.setup_run,"go"),
              patch.object(seq,"render") as media,patch('builtins.print')):
            run.return_value.wait.return_value=0
            seq.main()
            self.assertEqual([call.args[0] for call in verify.call_args_list],[1,2,3,4])
            self.assertEqual([call.args for call in run.call_args_list if call.args[0]=='api_run'],
                             [('api_run','start',n,'AB') for n in [2,3,4]])
            self.assertTrue((self.base/"STOP").exists())
            media.assert_called_once()
