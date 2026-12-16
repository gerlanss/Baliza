"""Transient faults before a count, during a stream and on an image request."""
from pathlib import Path
from ssl import SSLEOFError
import tempfile
import unittest
from unittest.mock import patch
import json

from . import api_meter as api


class Recovery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=api.BUILD)
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)
        (self.home/'A/.trial').mkdir(parents=True)
        self.meter=api.Meter(self.home,'A')
        self.done=dict(output_text='@@FINISH',usage=dict(input_tokens=7,output_tokens=4,
                                              input_tokens_details=dict(cached_tokens=0)))
        self.count={'input_tokens':7}

    def test_last_attempt_works_and_discard_partial_text(self):
        responses=[iter([self.count]),SSLEOFError(),TimeoutError(),
                   iter([{'type':'response.output_text.delta','delta':'discard'}]),
                   api.StopRun('http-429-rate_limit_exceeded'),api.StopRun('http-503'),iter([self.done])]
        with patch.object(api,'send',side_effect=responses) as send,patch.object(api,'_retry_delay') as sleep:
            result=self.meter.generate('fake',[],1,1)
        self.assertEqual(result,'@@FINISH')
        self.assertEqual([x.args[1] for x in sleep.call_args_list],[5,10,15,20,25])
        self.assertEqual(send.call_count,7)
        m=json.loads(self.meter.destination.read_bytes())
        self.assertEqual((m['total'],m['retries'],m['requests'],m['uncertain']),(11,5,1,4))

    def test_no_repetition_of_bad_auth_or_quota(self):
        for code in ['http-401-invalid_api_key','http-429-insufficient_quota','http-400']:
            with patch.object(api,'send',side_effect=[iter([self.count]),api.StopRun(code)]) as send:
                with self.assertRaisesRegex(api.StopRun,code):
                    self.meter.generate('fake',[],1,1)
                self.assertEqual(send.call_count,2)
                self.assertFalse(self.meter.book['hold'])

    def test_pause_interrupts_sleep(self):
        (self.home/'PAUSE').touch()
        with self.assertRaisesRegex(api.StopRun,'retry-cancelled'):
            self.meter.retry_wait(2,1,'count',5,'TimeoutError')

    def test_count_and_image_retry(self):
        with patch.object(api,'send',side_effect=[TimeoutError(),iter([self.count]),iter([self.done]),
                            SSLEOFError(),api.StopRun('http-403')]),patch.object(api,'_retry_delay'):
            self.meter.generate('fake',[],1,1)
            msg=self.meter.image('fake',1,1,self.home/'A/x.png','cat')
        self.assertIn('Error:',msg)
        self.assertEqual([r['kind'] for r in self.meter.book['retries']],['count','image'])
        self.assertEqual(len(self.meter.book['entries']),1)
