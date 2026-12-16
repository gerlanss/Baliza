"""Pair token preflights before TLS, then pair fresh sockets immediately before dispatch."""
from threading import Condition
import time

if __package__:
    from .api_meter import StopRun, put
else:
    from api_meter import StopRun, put


class ArmGate:
    def __init__(self, pair, arm):
        self.pair, self.arm = pair, arm

    def prepare(self):
        self.pair.prepare(self.arm)

    @property
    def released(self):
        return self.pair.status == 'released'

    def __call__(self):
        self.pair.arrive(self.arm)


class PairedStart:
    def __init__(self, home, phase, mode, timeout=360, connect_timeout=5):
        self.home = home
        self.phase, self.mode, self.timeout = phase, mode, timeout
        self.path = home / f'start-{phase}-{mode}-{time.time_ns()}.json'
        self.condition = Condition()
        self.connect_timeout = connect_timeout
        self.prepared_ns, self.connect_ns = {}, {}
        self.ready_ns, self.send_ns, self.ticks = {}, {}, {}
        self.status = 'preflight'
        self.abort_stage = None
        self.deadline = None

    def gate(self, arm):
        return ArmGate(self, arm)

    def abort(self):
        """Wake a connected peer if preparation failed or a worker exited early."""
        with self.condition:
            if self.status in ('preflight', 'connecting'):
                self.abort_stage = self.status
                self.status = 'aborted'
                self.condition.notify_all()

    def _wait(self, arm, stage, next_stage, stamps, timeout):
        # The second arrival checks the deadline too. A late peer must never
        # release a stale socket simply because it acquired the lock first.
        if self.status != stage or arm not in ('A', 'B') or arm in stamps:
            self.abort()
            raise StopRun('start-aborted')
        stamps[arm] = time.time_ns()
        if len(stamps) == 1:
            self.deadline = time.monotonic() + timeout
            if not self.condition.wait_for(lambda: self.status != stage, timeout):
                self.abort()
        elif (any((self.home / flag).exists() for flag in ('STOP', 'PAUSE'))
              or time.monotonic() >= self.deadline):
            self.abort()
        else:
            self.status = next_stage
            self.condition.notify_all()
        if self.status != next_stage:
            raise StopRun('start-aborted')

    def prepare(self, arm):
        with self.condition:
            self._wait(arm, 'preflight', 'connecting', self.prepared_ns, self.timeout)
            self.connect_ns[arm] = time.time_ns()

    def arrive(self, arm):
        with self.condition:
            self._wait(arm, 'connecting', 'released', self.ready_ns, self.connect_timeout)
            # Timestamp local dispatch. Network transit and server scheduling are separate.
            self.ticks[arm] = time.perf_counter_ns()
            self.send_ns[arm] = time.time_ns()
            if len(self.send_ns) == 2:
                self.condition.notify_all()

    def record(self):
        """The controller writes the audit file, keeping disk I/O off both send paths."""
        with self.condition:
            self.condition.wait_for(lambda: self.status == 'aborted' or len(self.send_ns) == 2)
            skew = (abs(self.ticks['A'] - self.ticks['B']) / 1_000_000
                    if self.status == 'released' else None)
            data = dict(phase=self.phase, mode=self.mode, status=self.status, abort_stage=self.abort_stage,
                        prepared_ns=self.prepared_ns, connect_ns=self.connect_ns, ready_ns=self.ready_ns,
                        send_ns=self.send_ns, skew_ms=skew)
        put(self.path, data)
        return data


class PairedLaunch:
    """Start another attempt only when both workers confirm an unsent request."""
    def __init__(self, first):
        self.attempts = [first]
        self.condition = Condition()
        self.closed = False
        self.waiting = set()

    @property
    def current(self):
        return self.attempts[-1]

    def abort(self):
        with self.condition:
            self.closed = True
            self.current.abort()
            self.condition.notify_all()

    def retry(self, arm, reason):
        with self.condition:
            previous = self.current
            previous.abort()
            if (self.closed or len(self.attempts) > 5 or previous.abort_stage != 'connecting'
                    or reason not in ('start-aborted', 'connection-before-start-failed')
                    or any((previous.home / flag).exists() for flag in ('STOP', 'PAUSE'))):
                return 0
            self.waiting.add(arm)
            if self.waiting == {'A', 'B'}:
                self.waiting.clear()
                self.attempts.append(PairedStart(previous.home, previous.phase, previous.mode,
                                                 previous.timeout, previous.connect_timeout))
                self.condition.notify_all()
            else:
                self.condition.wait_for(lambda: self.closed or self.current is not previous)
            return 0 if self.closed else len(self.attempts) - 1

    def record(self):
        """Keep every failed preflight in a separate audit file."""
        index = 0
        while True:
            audit = self.attempts[index].record()
            if audit['status'] == 'released':
                return audit
            index += 1
            with self.condition:
                self.condition.wait_for(lambda: self.closed or len(self.attempts) > index)
                if len(self.attempts) == index:
                    return audit
