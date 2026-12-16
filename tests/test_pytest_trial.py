import os
import subprocess
import unittest
from unittest.mock import patch

from experiments import pytest_trial


class PytestTrial(unittest.TestCase):
    def test_functional_test_detects_a_regression_missed_by_unittest(self):
        # The experiment must not pick up collection options or plugins from the host.
        env = {"PYTEST_ADDOPTS": "--invalid-flag", "PYTEST_PLUGINS": "_no_such_plugin"}
        # Restoring the entire process environment drops empty Git variables on Windows.
        with patch.object(pytest_trial, "os", environ={**os.environ, **env}):
            cases = pytest_trial.run_trial()
        for name in ("correct", "regression"):
            self.assertEqual(cases[name]["unittest"], {"status": "aprovado", "executed": 1})
        self.assertEqual(cases["empty"]["unittest"]["status"], "nenhum_teste")
        if cases["correct"]["pytest"]["status"] == "indisponivel":
            self.skipTest("pytest opcional indisponível no interpretador isolado")
        for name, status, count, code in (("correct", "aprovado", 2, 0),
                                          ("regression", "falhou", 2, 1),
                                          ("empty", "nenhum_teste", 0, 5)):
            with self.subTest(name=name):
                self.assertEqual(cases[name]["pytest"], {"status": status, "executed": count, "exit": code})

    def test_absent_pytest_is_not_a_failed_test_or_an_approval(self):
        # Disable site packages only in the child, without changing the installation.
        execute = subprocess.run

        def without_packages(command, **kwargs):
            return execute([command[0], "-S", *command[1:]], **kwargs)

        with patch.object(pytest_trial.subprocess, "run", side_effect=without_packages):
            for result in pytest_trial.run_trial().values():
                self.assertEqual(result["pytest"], {"status": "indisponivel", "executed": 0})
