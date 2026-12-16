"""Watch Pawline source changes and photograph isolated copies in headless Edge.

Run from the project root with python -B lab/preview.py. Change the contents of
build/Pawline-Terra-61-API/RESHOOT for a fresh pair, or create build/Pawline-Terra-61-API/STOP to exit.
"""

import hashlib
import json
import os
from pathlib import Path
import socket
import stat
import subprocess
import sys
import tempfile
import time
import uuid
from contextlib import contextmanager

from playwright.sync_api import Error as BrowserError, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
VIEWS = ("dashboard", "clients", "schedule", "stock", "sales", "reports")
EXTENSIONS = {".py", ".html", ".css", ".js", ".svg", ".png"}
HOST = "127.0.0.1"


def linked(path):
    info = path.lstat()
    return (stat.S_ISLNK(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or (stat.S_ISREG(info.st_mode) and info.st_nlink > 1))


def sources(folder):
    """Hash the very same bytes that will be written to the disposable copy."""
    files = {}
    digest = hashlib.sha256()
    if folder.is_dir() and not linked(folder):
        for base, dirs, names in os.walk(folder):
            dirs[:] = sorted(d for d in dirs if not d.startswith(".")
                             and d.lower() not in {"test", "tests", "__pycache__", "node_modules"}
                             and not linked(Path(base, d)))
            for name in sorted(names):
                path = Path(base, name)
                if (name.lower().startswith((".", "test_")) or path.suffix.lower() not in EXTENSIONS
                        or path.stem.lower().endswith(("_test", ".test", ".spec"))
                        or path.stem.lower() in {"test", "tests"}
                        or linked(path) or not path.is_file()):
                    continue
                rel = path.relative_to(folder)
                data = path.read_bytes()
                digest.update(rel.as_posix().encode() + b"\0" + hashlib.sha256(data).digest())
                files[rel] = data
    return digest.hexdigest(), files


@contextmanager
def instance(home, arm, files):
    if any(c in str(arm) for c in "/\\:"):
        raise ValueError("Invalid preview label")
    with tempfile.TemporaryDirectory(prefix=f"preview-{arm}-", dir=home) as tmp:
        work = Path(tmp)
        for rel, data in files.items():
            rel = Path(rel)
            if rel.anchor or ".." in rel.parts or ":" in str(rel):
                raise ValueError("Invalid preview path")
            if any(part.lower().startswith(".env") for part in rel.parts):
                continue
            path = work / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        with socket.socket() as sock:
            sock.bind((HOST, 0))
            port = sock.getsockname()[1]
        if os.environ.get("PAWLINE_DOCKER") == "1":
            if __package__:
                from .container_preview import serve
            else:
                from container_preview import serve
            with serve(work, port, home / "STOP") as url:
                yield url
            return
        env = {k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR", "PATH") if k in os.environ}
        env.update(PORT=str(port), DB_PATH=str(work / "preview.db"), TEMP=tmp, TMP=tmp,
                   TMPDIR=tmp, PYTHONNOUSERSITE="1", PYTHONUTF8="1")
        child = subprocess.Popen(
            [sys.executable, "-B", "app.py"], cwd=work, env=env,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        try:
            deadline = time.monotonic() + 8
            while time.monotonic() < deadline:
                if child.poll() is not None:
                    raise RuntimeError(f"app.py exited during startup (code {child.returncode})")
                if (home / "STOP").exists():
                    raise InterruptedError
                try:
                    with socket.create_connection((HOST, port), timeout=0.25):
                        break
                except OSError:
                    time.sleep(0.15)
            else:
                raise RuntimeError("app.py did not listen on PORT within 8 seconds")
            yield f"http://{HOST}:{port}/"
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()


def visible_text(page, previous=""):
    # Prefer the visible main region. A selected nav item alone is not a view.
    check = """old => {
        const main = [...document.querySelectorAll('main, [role=main]')]
            .find(el => el.getClientRects().length && getComputedStyle(el).visibility === 'visible');
        const root = main?.innerText?.trim() ? main : document.body;
        if (!root || !root.getClientRects().length) return false;
        const text = root.innerText.trim();
        return text && text !== old && !/^(loading|please wait)[. …]*$/i.test(text) && text;
    }"""
    page.wait_for_function(check, arg=previous, timeout=2200)
    page.wait_for_timeout(250)
    text = page.evaluate(check, previous)
    if not text:
        raise RuntimeError("blank page or unchanged view")
    return text


def photograph(browser, url, record, stop):
    with browser.new_context(viewport={"width": 1360, "height": 850},
                             service_workers="block", locale="en-US") as context:
        context.route("**/*", lambda route: route.continue_()
                      if route.request.url.startswith(url) else route.abort())
        context.route_web_socket("**/*", lambda ws: ws.close())
        page = context.new_page()
        page.set_default_timeout(2500)
        action = "opening /"
        view = "login"
        try:
            response = page.goto(url, wait_until="domcontentloaded", timeout=6000)
            if not response or not response.ok:
                raise RuntimeError(f"/ returned HTTP {response.status if response else 'no response'}")
            action = "waiting for nonblank login screen"
            previous = visible_text(page)
            record(view, action, page)
            view = "dashboard"
            action = "clicking [data-demo]"
            page.locator("[data-demo]:visible").first.click()
            action = "waiting for [data-demo] to disappear after sign-in"
            page.locator("[data-demo]:visible").first.wait_for(state="hidden")
            action = "waiting for dashboard navigation after [data-demo]"
            page.locator('[data-view="dashboard"]:visible').first.wait_for()
            action = "waiting for the login screen to change after [data-demo]"
            previous = visible_text(page, previous)
        except (BrowserError, RuntimeError) as exc:
            record(view, f"{action}: {str(exc).splitlines()[0]}")
            return

        for view in VIEWS:
            if stop.exists():
                raise InterruptedError
            selector = f'[data-view="{view}"]'
            action = f"clicking {selector}"
            try:
                page.locator(selector + ":visible").first.click()
                action = f"waiting for visible content after {selector}"
                previous = visible_text(page, "" if view == "dashboard" else previous)
                action = f"capturing {view}"
                record(view, action, page)
            except (BrowserError, RuntimeError) as exc:
                record(view, f"{action}: {str(exc).splitlines()[0]}")


class Sample:
    """Retry incomplete builds twice, without repeating identical diagnostics."""

    def __init__(self, home, arm, key):
        self.home, self.arm, self.key = home, arm, key
        self.attempt = self.due = 0
        self.saved = set()
        self.errors = set()

    def record(self, view, detail, page=None):
        file = ""
        if page is not None:
            if view in self.saved:
                return
            jpeg = page.screenshot(type="jpeg", quality=90, animations="disabled")
            file = f"shots/{self.arm}-{self.batch}-{view}.jpg"
            with (self.home / file).open("xb") as output:
                output.write(jpeg)
            self.saved.add(view)
            detail = f"Captured {view} at 1360x850"
        else:
            if (view, detail) in self.errors:
                return
            self.errors.add((view, detail))
        row = dict(time=time.time(), arm=self.arm, view=view, file=file, ok=bool(file),
                   detail=f"{detail} (source {self.key[0][:12]})")
        with (self.home / "previews.jsonl").open("a", encoding="utf-8") as log:
            log.write(json.dumps(row) + "\n")

    def run(self, browser, files):
        self.batch = f"{time.time_ns()}-{uuid.uuid4().hex[:8]}"
        self.due = float("inf")
        if Path("app.py") not in files:
            self.record("login", "Waiting for app.py")
            return
        try:
            with instance(self.home, self.arm, files) as url:
                photograph(browser, url, self.record, self.home / "STOP")
        except InterruptedError:
            return
        except (OSError, RuntimeError, BrowserError) as exc:
            self.record("login", f"Preview unavailable: {str(exc).splitlines()[0]}")
        if len(self.saved) < len(VIEWS) + 1 and self.attempt < 2:
            self.due = time.monotonic() + (4, 15)[self.attempt]
            self.attempt += 1


def watch(home):
    home = home.absolute()
    if not home.resolve().is_relative_to(ROOT / "build") or (ROOT / "build").is_symlink():
        raise ValueError("Preview files must stay inside the project build directory")
    home.mkdir(parents=True, exist_ok=True)
    for path in (home, home / "shots", home / "previews.jsonl"):
        if path.is_symlink() or (path.exists() and linked(path)):
            raise ValueError(f"Refusing linked preview output: {path.name}")
    (home / "shots").mkdir(exist_ok=True)
    stop = home / "STOP"
    trigger = home / "RESHOOT"
    samples = {}
    with tempfile.TemporaryDirectory(prefix="preview-browser-", dir=home) as tmp:
        os.environ.update(TEMP=tmp, TMP=tmp, TMPDIR=tmp)
        with sync_playwright() as playwright:
            browser = None
            while not stop.exists():
                for arm in ("A", "B"):
                    if stop.exists():
                        break
                    try:
                        marker = trigger.read_bytes() if trigger.is_file() and not linked(trigger) else None
                        digest, files = sources(home / arm)
                    except OSError:
                        continue  # A writer may be replacing a file. Retry next pass.
                    key = (digest, marker)
                    if arm not in samples or samples[arm].key != key:
                        samples[arm] = Sample(home, arm, key)
                    sample = samples[arm]
                    if time.monotonic() >= sample.due:
                        if Path("app.py") in files and (not browser or not browser.is_connected()):
                            browser = playwright.chromium.launch(
                                channel="msedge", headless=True,
                                args=["--disable-background-networking", "--no-proxy-server",
                                      "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"],
                            )
                        sample.run(browser, files)
                time.sleep(1)
            if browser and browser.is_connected():
                browser.close()


if __name__ == "__main__":
    try:
        watch(ROOT / "build" / "Pawline-Terra-61-API")
    except KeyboardInterrupt:
        pass
