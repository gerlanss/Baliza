"""Verify each scored archive and run further checks only against frozen sources."""

import hashlib
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import checkpoint
import migration
import probes
from setup_run import RUN


def inspect(phase, arm):
    scores = [s for s in map(json.loads, (RUN/'scores.jsonl').read_text().splitlines())
              if s['arm'] == arm and s['phase'] == phase]
    last = scores[-1]
    verdict = json.loads((RUN/last['file']).read_text())
    browser = json.loads((RUN/f'ui/{phase}/report.json').read_text())[arm]
    digest, _, files = checkpoint.snapshot(RUN/arm)
    if digest != verdict['hash'] or digest != browser['hash']:
        raise ValueError(f'{arm}: runtime drift')
    for suite in (verdict, browser):
        if suite['passed'] != suite['total'] or not suite['total']:
            raise ValueError(f'{arm}: incomplete checks')
    return files, verdict['archive_sha256']


def seal(phase):
    with tempfile.TemporaryDirectory(dir=RUN) as td:
        pending = []
        for arm in 'AB':
            files, expected = inspect(phase, arm)
            dst = RUN / f'phase-{phase}-{arm}.zip'
            src = Path(td) / dst.name
            if checkpoint.archive(src, files) != expected:
                raise ValueError(f'{arm}: tests or docs changed since validation')
            if dst.exists():
                if hashlib.sha256(dst.read_bytes()).hexdigest() != expected:
                    raise ValueError(f'{arm}: archive already present with different contents')
            else:
                pending.append((src,dst))
        if phase>1:
            # Only commit a release after the old data works in both candidates.
            staging=Path(td).resolve()
            for n in range(1,phase):
                for arm in 'AB':
                    old=RUN / f'phase-{n}-{arm}.zip'
                    shutil.copyfile(old,staging / old.name)
            migration.run(staging,phase)
            result=f'migration-{phase}.json'
            report=json.loads((staging/result).read_bytes())
            first=RUN / f'migration-{phase}-first.json'
            if not first.exists():
                shutil.copyfile(staging/result,first)
            shutil.copyfile(staging/result,RUN/result)
            if not all(report[a]['pass'] for a in 'AB'):
                raise ValueError("Migration failed")
        for src,dst in pending:
            src.rename(dst)
    print(f'Phase {phase} archives verified', flush=True)


def supplemental(phase):
    if phase in (1, 4):
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = {arm:pool.submit(probes.run,arm,phase) for arm in 'AB'}
            results = {arm:j.result() for arm,j in jobs.items()}
        (RUN/f'probes-{phase}.json').write_text(json.dumps(results, indent=2))
        for a,row in results.items():
            print(a,row.get('data',row.get('data_error')),row['control'],
                  [(c['name'],c.get('result')) for c in row['cases']], flush=True)


if __name__=='__main__':
    phase = int(sys.argv[1])
    seal(phase)
    supplemental(phase)
