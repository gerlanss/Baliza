"""Photograph both frozen UIs in Edge. Run python -B lab/ui_check.py PHASE."""

import argparse
import json
import os
from pathlib import Path
import tempfile
import time
from unittest.mock import patch
from urllib.parse import urlsplit

from playwright.sync_api import Error as BrowserError, sync_playwright

if __package__:
    from . import preview
else:
    import preview


HOME = preview.ROOT / "build" / "Pawline-Terra-61-API"
SIZES = {"desktop": (1360, 850), "mobile": (390, 844)}
# Return to Dashboard last. Its button must work even if demo opens it directly.
NAV = (*preview.VIEWS[1:], "dashboard")
ERRORS = (BrowserError, RuntimeError, OSError)


def names(mode):
    yield f"{mode} demo dashboard"
    yield f"{mode} dashboard width"
    if mode == "desktop":
        for view in NAV:
            yield f"{mode} {view} navigation"
            if view != "dashboard":
                yield f"{mode} {view} width"
    yield f"{mode} uncaught errors"
    yield f"{mode} HTTP errors"


def click(page, selector):
    """Prefer visible controls over matching panels, hidden clones and wrappers."""
    items = page.locator(selector + ":visible")
    items.first.wait_for()
    order = items.evaluate_all("""els => els.map((e,i) => {
        const button = e.matches('button,a[href],input,[role=button],[role=tab],[role=link]');
        const score = button ? 3 : e.closest('nav,[role=navigation]') ? 2 :
            getComputedStyle(e).cursor === 'pointer' ? 1 : 0;
        return {i,score};
    }).sort((a,b) => b.score-a.score).map(o => o.i)""")
    for i in order:
        item = items.nth(i)
        try:
            item.click(trial=True, timeout=700)
        except BrowserError:
            continue
        item.click()
        return
    raise RuntimeError(f"No clickable {selector}")


# Compare rendered content, ignoring navigation labels, active-tab styling and
# clocks. A page that only highlights a different menu item must not pass.
CONTENT = r"""() => {
    const visible = e => e.checkVisibility({checkOpacity:true, checkVisibilityCSS:true});
    const main = [...document.querySelectorAll('main,[role=main]')].find(
        el => visible(el) && el.innerText.trim());
    const root = main || document.body;
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    const words = [];
    for (let n = walker.nextNode(); n; n = walker.nextNode()) {
        const el = n.parentElement;
        if (!n.textContent.trim() || el.closest('nav,[role=navigation],button[data-view],a[data-view],script,style') ||
            !visible(el)) continue;
        words.push(n.textContent.trim());
    }
    const text = words.join(' ').replace(/\b\d{1,2}:\d\d(:\d\d)?\b/g,'').replace(/\s+/g,' ').trim();
    return /^(loading|please wait)[. …]*$/i.test(text) ? '' : text;
}"""


def changed(page, before):
    page.wait_for_function("old => {const text = (" + CONTENT + ")(); return text && text !== old}",
                           arg=before, timeout=3000)
    page.wait_for_timeout(350)
    text = page.evaluate(CONTENT)
    if not text or text == before:
        raise RuntimeError("No lasting change in visible content")
    return text


def dashboard(page):
    # On mobile the menu may stay closed. Inspect rendered content or the
    # selected control, never the mere presence of an inactive nav label.
    page.wait_for_function(r"""() => {
        const text = (""" + CONTENT + r""")();
        const selected = document.querySelectorAll(
          '[data-view="dashboard"]:is([aria-current="page"],[aria-selected="true"],.active,.selected)');
        return /\b(dashboard|overview|today|appointments|revenue|welcome|clinic activity|good morning|good afternoon|good evening)\b/i.test(text)
            || [...selected].some(el => el.checkVisibility());
    }""")


def capture(page, folder, mode, view, checks, stamp):
    width = SIZES[mode][0]
    client, scroll = page.evaluate("""() => [
        document.documentElement.clientWidth, document.documentElement.scrollWidth
    ]""")
    fits = 0 < client <= width + 1 and scroll <= client + 1
    checks[f"{mode} {view} width"] = (fits, f"viewport {width}px, layout {client}px, page {scroll}px")
    name = f"{mode}-{view}-{stamp}.jpg"
    jpeg = page.screenshot(type="jpeg", quality=92, animations="disabled")
    with (folder / name).open("xb") as output:
        output.write(jpeg)
    return f"{folder.name}/{name}"


def exercise(context, url, folder, mode, checks, stamp):
    page = context.new_page()
    page.set_default_timeout(3000)
    uncaught, http, expected = [], [], []
    page.on("pageerror", lambda exc: uncaught.append(str(exc).split("\n")[0][:200]))
    probes = set()

    def signed_out_request(req):
        if req.method == "GET" and urlsplit(req.url).path == "/api/me":
            probes.add(req)

    def response(res):
        if res.status < 400:
            return
        path = urlsplit(res.url).path
        session_probe = res.status == 401 and res.request in probes
        (expected if session_probe else http).append(f"{res.request.method} {path} {res.status}")

    context.on("request", signed_out_request)
    context.on("response", response)
    context.route("**/*", lambda route: route.continue_()
                  if route.request.url.startswith(url) else route.abort())
    context.route_web_socket("**/*", lambda ws: ws.close())
    name = f"{mode} demo dashboard"
    action = "Opening /"
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=8000)
        action = "Clicking [data-demo]"
        page.locator("[data-demo]:visible").first.wait_for()
        before = page.evaluate(CONTENT)
        context.remove_listener("request", signed_out_request)
        click(page, "[data-demo]")
        action = "Checking the dashboard after demo sign-in"
        page.locator("[data-demo]:visible").first.wait_for(state="hidden")
        changed(page, before)
        dashboard(page)
        checks[name] = (True, capture(page, folder, mode, "dashboard", checks, stamp))
        if mode == "desktop":
            for view in NAV:
                name = f"desktop {view} navigation"
                selector = f'[data-view="{view}"]'
                action = f"Clicking {selector}"
                try:
                    before = page.evaluate(CONTENT)
                    click(page, selector)
                    action = f"Waiting for content to change after {selector}"
                    changed(page, before)
                    if view == "dashboard":
                        dashboard(page)
                    detail = (capture(page, folder, mode, view, checks, stamp)
                              if view != "dashboard" else "Returned from another section")
                    checks[name] = (True, detail)
                except ERRORS as exc:
                    checks[name] = (False, f"{action}: {str(exc).splitlines()[0]}")
    except ERRORS as exc:
        checks[name] = (False, f"{action}: {str(exc).splitlines()[0]}")
    finally:
        checks[f"{mode} uncaught errors"] = (not uncaught, " | ".join(uncaught) or "None")
        detail = " | ".join(http) or "None"
        if expected:
            detail += " (expected signed-out query: " + ", ".join(expected) + ")"
        checks[f"{mode} HTTP errors"] = (not http, detail)


def evaluate(browser, work, folder, digest, files):
    checks = {}
    stamp = time.time_ns()
    try:
        if Path("app.py") not in files:
            raise RuntimeError("Missing app.py")
        with preview.instance(work, folder.name, files) as url:
            for mode, (width, height) in SIZES.items():
                mobile = mode == "mobile"
                with browser.new_context(viewport=dict(width=width, height=height), locale="en-US",
                                         is_mobile=mobile, has_touch=mobile,
                                         service_workers="block") as context:
                    exercise(context, url, folder, mode, checks, stamp)
        blocked = "Blocked by a failed prerequisite"
    except ERRORS as exc:
        blocked = f"Unavailable: {str(exc).splitlines()[0]}"
    rows = []
    for mode in SIZES:
        for name in names(mode):
            ok, detail = checks.get(name, (False, blocked))
            rows.append(dict(name=name, ok=ok, detail=detail))
    return dict(hash=digest, total=len(rows), passed=sum(r["ok"] for r in rows), checks=rows)


def run(home, phase):
    out = home / "ui" / str(phase)
    arms = ("A", "B")
    if (phase not in range(1, 5) or home.resolve() != home
            or not home.is_relative_to(preview.ROOT / "build")):
        raise ValueError("Invalid UI trial directory or phase")
    for path in (home, home / "ui", out, out / "report.json",
                 *(home / a for a in arms), *(out / a for a in arms)):
        if path.is_symlink() or (path.exists() and preview.linked(path)):
            raise ValueError("Refusing a linked UI input or output")
    frozen = {arm: preview.sources(home / arm) for arm in arms}
    for arm in arms:
        (out / arm).mkdir(parents=True, exist_ok=True)
    report = {}
    with tempfile.TemporaryDirectory(dir=home, prefix="ui-check-") as tmp:
        work = Path(tmp)
        with patch.dict(os.environ, TEMP=tmp, TMP=tmp, TMPDIR=tmp), sync_playwright() as p:
            browser = p.chromium.launch(
                channel="msedge", headless=True,
                args=["--disable-background-networking", "--no-proxy-server",
                      "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"],
            )
            for arm in arms:
                result = evaluate(browser, work, out / arm, *frozen[arm])
                report[arm] = result
                print(f"{arm} UI phase {phase}  {result['passed']}/{result['total']}", flush=True)
                for row in result["checks"]:
                    if not row["ok"]:
                        print(f"  FAIL  {row['name']} - {row['detail']}", flush=True)
            browser.close()
        first = out / "first.json"
        if not first.exists():
            previous = out / "report.json"
            with first.open("xb") as f:
                f.write(previous.read_bytes() if previous.is_file()
                        else (json.dumps(report, indent=2) + "\n").encode())
        staged = work / "report.json"
        staged.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        staged.replace(out / "report.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", type=int, choices=range(1, 5))
    run(HOME, parser.parse_args().phase)
