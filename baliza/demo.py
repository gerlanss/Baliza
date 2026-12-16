"""Create a disposable sample checkout, without editing a user project."""
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import mkdtemp

from .install import install, inspect, read_state


def client_demo(root, agent):
    """Keep the plugin and client settings outside the disposable checkout."""
    from .bundle import prepare
    folder = root.parent
    plugin = folder / "plugin"
    package = prepare(root, agent, plugin)
    if agent == "harness":
        config = folder / "baliza.yml"
        config.write_text("- insert:\n    - id: baliza-harness\n      name: './plugin/index.mjs'\n"
                          "      config:\n        enabled: true\n", encoding="utf8")
        command = ('set "DSH_HOME=%~dp0web-home"\n'
                   'dsh.cmd web --patch "%~dp0baliza.yml" --host 127.0.0.1 --port 0')
    else:
        config = folder / "open-test.json"
        settings = {"plugin":[(plugin / "index.mjs").as_uri()],
                    "permission":{"external_directory":"deny","doom_loop":"deny"},
                    "agent":{"build":{"steps":18}}}
        config.write_text(json.dumps(settings, indent=2)+"\n", encoding="utf8")
        command = 'set "OPENCODE_CONFIG=%~dp0open-test.json"\nopencode.cmd "%CD%"'
    launcher = folder / "Testar-Baliza.cmd"
    script = r'''@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0projeto" || exit /b 1
for %%F in (payments\checkout.py orders\pricing.py tests\test_checkout.py architecture.json .git\HEAD ..\plugin\index.mjs ..\plugin\search-loop.mjs ..\plugin\project.json ..\CONFIG_FILE) do (
  if not exist "%%F" (
    echo Incomplete test project. Missing %%F.
    exit /b 1
  )
)
echo Start a new conversation in this folder: "%CD%"
if /i "%~1"=="--check" exit /b 0
'''.replace("CONFIG_FILE", config.name)
    launcher.write_text(script + command + "\n", encoding="ascii", newline="\r\n")
    return {**package, "directory":str(root), "config":str(config), "launcher":str(launcher),
            "next":"On Windows, review and open the launcher. Check the new conversation's folder before sending the request."}


def create(agent="codex"):
    here=Path(__file__).resolve().parents[1]
    source=here/"example"
    if not (source/"architecture.json").is_file():
        raise ValueError("run demo from the unpacked ZIP, not the copied runtime")
    tmp=Path(mkdtemp(prefix="baliza-demo-")).resolve()
    root=tmp/"projeto"
    empty=tmp/"empty-git-template"
    empty.mkdir()
    shutil.copytree(source,root,ignore=shutil.ignore_patterns("__pycache__"))
    def git(*args):
        result=subprocess.run(["git","-c",f"core.hooksPath={empty}","-c","commit.gpgsign=false","-C",str(root),*args],
            capture_output=True,text=True,env={**os.environ,"GIT_TERMINAL_PROMPT":"0"})
        if result.returncode:
            raise ValueError(f"Git failed in the disposable checkout: {result.stderr.strip()[:300]}")
    git("init","-q","--template="+str(empty))
    git("add","--","architecture.json","AGENTS.md","orders","payments","tests")
    git("-c","user.name=Fixture Baliza","-c","user.email=fixture@example.invalid","commit","-qm","Disposable baseline")
    if agent in ("harness", "opencode"):
        return client_demo(root, agent)
    prepared=install(root,apply=True)
    doctor=inspect(root,read_state(root))
    return {"directory":str(root),"baseline":prepared["baseline"],"doctor":doctor,
            "next":"Open only this project in Codex, review its local hooks in /hooks, and trust them only if they match the bundle."}
