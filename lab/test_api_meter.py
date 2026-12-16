"""No paid calls, credentials or real-run inputs."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from . import api_meter as api


class MeterTests(unittest.TestCase):
    def test_locked_preview_cannot_replay_or_lose_a_response(self):
        with tempfile.TemporaryDirectory(dir=api.BUILD) as td:
            home=Path(td)
            (home/'A/.trial').mkdir(parents=True)
            meter=api.Meter(home,'A')
            preview=home/'draft-A.json'
            preview.write_text('{"name":"previous"}')
            original=Path.replace
            def locked(src,dst):
                if dst in (preview,meter.destination):
                    raise PermissionError
                return original(src,dst)
            content="@@WRITE demo.py\nresult=3\n@@END"
            def stream():
                meter.last=0
                yield dict(type="response.output_text.delta",delta=content)
                yield dict(type="response.completed",response=dict(usage=dict(input_tokens=11,
                           input_tokens_details=dict(cached_tokens=0),output_tokens=8)))
            with patch.object(Path,"replace",locked), patch.object(api.time,"sleep"), \
                    patch.object(api,"send",side_effect=[iter([dict(input_tokens=11)]),stream()]) as send:
                self.assertEqual(meter.generate("mock",[],1,1),content)
                self.assertEqual(send.call_count,2)
                self.assertEqual(json.loads(preview.read_bytes()),{"name":"previous"})
            self.assertFalse(list(home.rglob("*.tmp")))
            ledger=json.loads(meter.path.read_bytes())
            self.assertEqual((ledger["hold"],len(ledger["entries"])),(0,1))
            meter.publish("complete")
            stats=json.loads(meter.destination.read_bytes())
            self.assertEqual(stats["total"],19)
            self.assertGreater(stats["skipped_samples"],0)
            self.assertTrue(api.draft(home,"A",content))
            self.assertEqual(json.loads(preview.read_bytes())["name"],"demo.py")

    def test_ledger_locks_remain_fatal(self):
        with tempfile.TemporaryDirectory(dir=api.BUILD) as td, patch.object(api.time,"sleep"), \
                patch.object(Path,"replace",side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                api.put(Path(td)/"usage-A.json",{"hold":1})

    def test_disjoint_prices(self):
        row=api.price(dict(input_tokens=12000,output_tokens=400,
                    input_tokens_details=dict(cached_tokens=4000,cache_write_tokens=7000),
                    output_tokens_details=dict(reasoning_tokens=300)))
        self.assertEqual(row['cost'],1000000+200000+8750000+2000000)
        self.assertEqual(row['total'],12400)

    def test_missing_writes_are_unknown(self):
        row=api.price(dict(input_tokens=12000,output_tokens=400,input_tokens_details=dict(cached_tokens=4000)))
        self.assertIsNone(row['cache_write'])
        self.assertEqual(row['cost'],10200000)

    def test_long_context_and_extra_ttl(self):
        row=api.price(dict(input_tokens=300000,output_tokens=400,
                  input_tokens_details=dict(cached_tokens=4000,cache_write_tokens=7000,
                  cache_write_tokens_details=dict(ttl_12h_tokens=5000))))
        self.assertEqual(row['cost'],289000*2000+4000*100+12000*2500+400*7500)

    def test_only_context_limits(self):
        with self.assertRaisesRegex(api.StopRun,'context'):
            api.output_capacity({'input':[]},300000)
        self.assertEqual(api.output_capacity({'input':[]},8000),api.MAX_OUTPUT)

    def test_uncertain_completion_keeps_reservation_across_restart(self):
        with tempfile.TemporaryDirectory(dir=api.BUILD) as td:
            home=Path(td)
            (home/'A/.trial').mkdir(parents=True)
            obj=api.Meter(home,'A')
            with patch.object(api,'_retry_delay') as delay, patch.object(api,'send',
                    side_effect=[iter([{'input_tokens':350}])]+[iter([]) for _ in range(6)]) as mock:
                with self.assertRaisesRegex(api.StopRun,'retry-limit-text'):
                    obj.generate('mock',[],1,1)
                replacement=api.Meter(home,'A')
                with self.assertRaisesRegex(api.StopRun,'unresolved'):
                    replacement.generate('mock',[],1,2)
                self.assertEqual(mock.call_count,7)
                self.assertEqual([call.args[1] for call in delay.call_args_list],[5,10,15,20,25])
                self.assertGreater(replacement.book['hold'],0)

    def test_completion(self):
        with tempfile.TemporaryDirectory(dir=api.BUILD) as td:
            home=Path(td)
            (home/'B/.trial').mkdir(parents=True)
            obj=api.Meter(home,'B')
            result={'type':'response.completed','response':{'model':'gpt-6.1-terra','output_text':'ok',
                'usage':{'input_tokens':1200,'input_tokens_details':{'cached_tokens':64,'cache_write_tokens':0},
                'output_tokens':8,'output_tokens_details':{'reasoning_tokens':6}}}}
            with patch.object(api,'send',side_effect=[iter([{'input_tokens':1200}]),iter([result])]) as mock:
                self.assertEqual(obj.generate('mock',[],1,1),'ok')
                args=mock.call_args.args[2]
                self.assertEqual(args['reasoning']['effort'],'xhigh')
                self.assertFalse(args['store'])
                self.assertNotIn('tools',args)
            saved=json.loads(obj.destination.read_bytes())
            self.assertEqual(saved['total'],1208)
            self.assertIsNone(saved['limit'])
            self.assertIsNone(saved['reserved'])
            self.assertEqual(saved['requests'],1)
            self.assertEqual(saved['cost'],(1136*1000+64*50+8*5000)/1e9)
