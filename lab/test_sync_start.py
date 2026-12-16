"""Paired dispatch tests with fake HTTPS, fake credentials and disposable apps."""
from concurrent.futures import ThreadPoolExecutor
from functools import partial
import json
from pathlib import Path
import sys
import tempfile
from threading import local
import time
import unittest
from unittest.mock import patch

from . import api_run
from . import api_meter
from .sync_start import PairedStart


class SyncTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        for arm in 'AB':
            (self.home / arm / '.trial').mkdir(parents=True)

    def test_lone_arrival_times_out_and_late_peer_cannot_send(self):
        gate = PairedStart(self.home, 1, 'start', timeout=.02)
        for arm in 'AB':
            with self.assertRaisesRegex(api_meter.StopRun, 'start-aborted'):
                gate.gate(arm).prepare()
        data = gate.record()
        self.assertEqual(data['status'], 'aborted')
        self.assertEqual(data['abort_stage'], 'preflight')
        self.assertEqual(data['send_ns'], {})
        self.assertIsNone(data['skew_ms'])

    def test_pause_or_stop_before_release(self):
        for flag in ['PAUSE', 'STOP']:
            gate = PairedStart(self.home, 2, 'resume', timeout=1)
            with ThreadPoolExecutor(2) as pool:
                list(pool.map(gate.prepare, 'AB'))
                (self.home / flag).touch()
                jobs = [pool.submit(gate.arrive, arm) for arm in 'AB']
                for job in jobs:
                    with self.assertRaisesRegex(api_meter.StopRun, 'start-aborted'):
                        job.result(timeout=2)
            self.assertEqual(gate.record()['send_ns'], {})
            (self.home / flag).unlink()

    def simulate(self, mode, fail=None):
        current = local()
        ready, sent = set(), []
        home = self.home
        class FakeConnection:
            status = 200

            def __init__(self, *args, **kwargs):
                pass

            def connect(self):
                arm = getattr(current, 'arm', None)
                if arm:
                    if arm == 'B':
                        time.sleep(.03 if fail == 'stale' else .005)
                        current.tries = getattr(current, 'tries', 0) + 1
                        if fail == 'pause':
                            (home/'PAUSE').touch()
                        if fail == 'certificate':
                            raise api_meter.SSLCertVerificationError
                        if fail == 'connect' or fail == 'once' and current.tries == 1:
                            raise TimeoutError
                    ready.add(arm)

            def request(self, method, route, body, headers):
                current.arm = headers['Authorization'][-1]
                self.count = route == '/v1/responses/input_tokens'
                if not self.count:
                    sent.append((current.arm, ready.copy(), time.time_ns()))

            def getresponse(self):
                return self

            def getheader(self, *_):
                return 'application/json'

            def read(self, *_):
                if self.count:
                    if current.arm == 'B':
                        time.sleep(.01)
                        if fail == 'count':
                            raise TimeoutError
                    return b'{"input_tokens":10}'
                if current.arm == 'B' and fail == 'post':
                    raise api_meter.StopRun('http-400')
                if current.arm == 'B' and fail == 'network':
                    raise TimeoutError
                usage = dict(input_tokens=10, input_tokens_details=dict(cached_tokens=0),
                             output_tokens=4)
                return json.dumps(dict(usage=usage, output_text='@@FINISH')).encode()

            def close(self):
                pass

        for arm in 'AB':
            if mode == 'resume':
                api_meter.put(self.home / f'conversation-{arm}.json', [dict(role='user', content='Go')])
        with (patch.object(sys, 'argv', ['api_run.py', mode, '3', 'AB']),
              patch.object(api_run, 'RUN', self.home),
              patch.object(api_run, 'PairedStart', partial(PairedStart, connect_timeout=.005 if fail == 'stale' else 5)),
              patch.object(api_run, 'invoke', return_value=(0, '## Phase 3')) as setup,
              patch.object(api_meter, '_retry_delay'),
              patch.object(api_run.workbench, 'invoke'),
              patch.object(api_run.workbench, 'perform', return_value=('Submitted.', True)),
              patch.object(api_meter, 'keys', return_value={'A':'dummyA', 'B':'dummyB'}),
              patch.object(api_meter, 'tokenizer'),
              patch.object(api_meter, 'HTTPSConnection', FakeConnection),
              patch('builtins.print')):
            if fail and fail != 'once':
                with self.assertRaises(SystemExit):
                    api_run.main()
            else:
                api_run.main()
        self.assertEqual(setup.call_count, 2 if mode == 'start' else 0)
        paths = sorted(self.home.glob(f'start-3-{mode}-*.json'))
        self.audits = [json.loads(path.read_bytes()) for path in paths]
        return sent, self.audits[-1]

    def test_start_and_resume_wait_for_both_https_connections(self):
        for mode in ['start', 'resume']:
            sent, data = self.simulate(mode)
            self.assertEqual(data['status'], 'released')
            self.assertEqual((data['phase'], data['mode']), (3, mode))
            self.assertLessEqual(max(data['prepared_ns'].values()), min(data['connect_ns'].values()))
            self.assertEqual(sorted(row[0] for row in sent), ['A', 'B'])
            for arm, ready, post_ns in sent:
                self.assertEqual(ready, set('AB'))
                self.assertLessEqual(max(data['ready_ns'].values()), data['send_ns'][arm])
                self.assertLessEqual(data['send_ns'][arm], post_ns)
            self.assertGreaterEqual(data['skew_ms'], 0)

    def check_aborted(self, failure):
        sent, data = self.simulate('start', fail=failure)
        self.assertEqual(sent, [])
        self.assertEqual(data['status'], 'aborted')
        self.assertEqual(data['send_ns'], {})
        for arm in 'AB':
            ledger = json.loads((self.home / f'usage-{arm}.json').read_bytes())
            self.assertEqual(ledger['hold'], 0)
            self.assertEqual(ledger['entries'], [])
        return data

    def test_connect_failure_prevents_both_posts(self):
        self.assertEqual(self.check_aborted('connect')['abort_stage'], 'connecting')
        self.assertEqual(len(self.audits), 6)
        for arm in 'AB':
            retries = self.launch_retries(arm)
            self.assertEqual([r['delay'] for r in retries], [5, 10, 15, 20, 25])
            self.assertEqual([r['attempt'] for r in retries], [1, 2, 3, 4, 5])
            self.assertFalse(any(r['uncertain'] for r in retries))
        self.assertFalse((self.home/'PAUSE').exists())

    def launch_retries(self, arm):
        ledger = json.loads((self.home / f'usage-{arm}.json').read_bytes())
        return [r for r in ledger.get('retries', []) if r['kind'] == 'launch']

    def test_transient_start_retries_pair_once_without_repeating_hook(self):
        sent, audit = self.simulate('start', fail='once')
        self.assertEqual(audit['status'], 'released')
        self.assertEqual([a['status'] for a in self.audits], ['aborted', 'released'])
        self.assertEqual(sorted(e[0] for e in sent), ['A', 'B'])
        for arm in 'AB':
            retry, = self.launch_retries(arm)
            self.assertEqual((retry['attempt'], retry['delay']), (1, 5))
            self.assertIn(retry['reason'], ['start-aborted', 'connection-before-start-failed'])
            history = json.loads((self.home / f'conversation-{arm}.json').read_bytes())
            self.assertEqual(sum(m['content'] == '## Phase 3' for m in history), 1)

    def test_pause_during_handshake_never_retries(self):
        self.check_aborted('pause')
        self.assertEqual(len(self.audits), 1)
        self.assertFalse(any(self.launch_retries(arm) for arm in 'AB'))

    def test_certificate_failure_never_retries(self):
        self.check_aborted('certificate')
        self.assertEqual(len(self.audits), 1)
        self.assertFalse(any(self.launch_retries(arm) for arm in 'AB'))

    def test_exhausted_post_release_retries_only_repeat_failed_arm_then_pause(self):
        sent, audit = self.simulate('start', fail='network')
        self.assertEqual(audit['status'], 'released')
        self.assertEqual(sorted(e[0] for e in sent), list('ABBBBBB'))
        self.assertTrue((self.home/'PAUSE').exists())
        self.assertFalse(any(self.launch_retries(arm) for arm in 'AB'))

    def test_post_release_nontransient_error_pauses_without_relaunch(self):
        sent, audit = self.simulate('start', fail='post')
        self.assertEqual(audit['status'], 'released')
        self.assertEqual(sorted(e[0] for e in sent), ['A', 'B'])
        self.assertTrue((self.home/'PAUSE').exists())
        self.assertFalse(any(self.launch_retries(arm) for arm in 'AB'))

    def test_slow_peer_does_not_release_stale_socket(self):
        self.assertEqual(PairedStart(self.home, 3, 'start').connect_timeout, 5)
        data = self.check_aborted('stale')
        self.assertEqual(data['abort_stage'], 'connecting')
        self.assertEqual(len(data['ready_ns']), 1)

    def test_count_failure_prevents_both_connections(self):
        self.assertGreaterEqual(PairedStart(self.home, 3, 'start').timeout, 360)
        data = self.check_aborted('count')
        self.assertEqual(data['abort_stage'], 'preflight')
        self.assertEqual(data['connect_ns'], {})
        self.assertFalse(any(self.launch_retries(arm) for arm in 'AB'))
