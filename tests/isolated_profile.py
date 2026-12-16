"""Keep per-project refusals out of the developer's real profile, including subprocesses."""
import os
from tempfile import TemporaryDirectory


def isolate_preferences(case, folder=None):
    folder = folder or case.enterContext(TemporaryDirectory(prefix="baliza profile "))
    # Replacing the entire environment loses empty Git config values on Windows.
    for name in ("LOCALAPPDATA", "XDG_STATE_HOME"):
        if name in os.environ:
            case.addCleanup(os.environ.__setitem__, name, os.environ[name])
        else:
            case.addCleanup(os.environ.pop, name, None)
        os.environ[name] = str(folder)
