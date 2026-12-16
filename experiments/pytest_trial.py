"""Compare discovery on synthetic code only. Never write Baliza test evidence."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


SAMPLE = """\
import unittest

def revenue(company=None):
    sales = [('A', 2400), ('B', 600)]
    return sum(amount for owner, amount in sales if company is None or owner == company)

class Closing(unittest.TestCase):
    def test_total(self):
        self.assertEqual(revenue(), 3000)

def test_company_isolation():
    assert revenue('A') == 2400
"""

CASES = {
    "correct": SAMPLE,
    "regression": SAMPLE.replace("if company is None or owner == company", ""),
    "empty": "# No tests here.\n",
}

# A fresh interpreter per case prevents a cached test module from another run.
RUNNER = """
import json, sys, unittest

suite = unittest.defaultTestLoader.discover('.', pattern='test_sales.py')
result = unittest.TestResult()
suite.run(result)
status = ('nenhum_teste' if not result.testsRun else
          'aprovado' if result.wasSuccessful() else 'falhou')
record = {'unittest': {'status': status, 'executed': result.testsRun}}

class Count:
    executed = 0
    def pytest_runtest_logreport(self, report):
        if report.when == 'call':
            self.executed += 1

try:
    import pytest
except ModuleNotFoundError as error:
    if error.name != 'pytest':
        raise
    record['pytest'] = {'status': 'indisponivel', 'executed': 0}
else:
    count = Count()
    code = pytest.main(['-c', 'pytest.ini', '--rootdir=.', '--noconftest',
                        '-p', 'no:cacheprovider', '-q', 'test_sales.py'], plugins=[count])
    status = {0:'aprovado', 1:'falhou', 5:'nenhum_teste'}.get(code, 'erro')
    record['pytest'] = {'status': status, 'executed': count.executed, 'exit': int(code)}
print(json.dumps(record))
"""


def run_trial():
    build = Path(__file__).resolve().parents[1] / "build"
    if build.is_symlink() or build.resolve() != build:
        raise ValueError("O experimento requer uma pasta build local.")
    build.mkdir(exist_ok=True)
    env = {k:v for k,v in os.environ.items() if not k.startswith("PYTEST_")}
    env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    results = {}
    for case, source in CASES.items():
        with TemporaryDirectory(prefix="pytest-trial-", dir=build) as name:
            root = Path(name)
            (root/"pytest.ini").write_text("[pytest]\n", encoding="utf-8")
            (root/"test_sales.py").write_text(source, encoding="utf-8")
            env.update(TEMP=name, TMP=name, TMPDIR=name)
            process = subprocess.run([sys.executable, "-B", "-I", "-c", RUNNER],
                                     cwd=root, env=env, capture_output=True,
                                     stdin=subprocess.DEVNULL, timeout=30, check=True)
            results[case] = json.loads(process.stdout.splitlines()[-1])
    return results


if __name__ == "__main__":
    print(json.dumps(run_trial(), indent=2))
