"""Select footage, independent measurements and comparative cards for both editions."""

import json
import re
import sqlite3
import sys
import zlib

if __package__:
    from . import report
    from .setup_run import RUN
else:
    import report
    from setup_run import RUN

LABELS = ["Open the clinic", "Expand the business", "Change the rules", "Hand off the code"]


def clock(seconds):
    hours, rest = divmod(int(seconds), 3600)
    minutes, sec = divmod(rest, 60)
    return f"{hours:02d}:{minutes:02d}:{sec:02d}"


def value(x):
    if x is None:
        return "—"
    return f"{x:,}" if type(x) is int else x


def rows(data, phase, labels):
    return [[label, *(value(data.get((phase, arm), {}).get(key)) for arm in "AB")] for label, key in labels]


def photos(phase, view):
    """Use the exact pair from the final browser report or omit the slide."""
    root = RUN / "ui" / str(phase)
    ui = report.load(root / "report.json")
    pair = []
    for arm in "AB":
        path = next((root / row["detail"] for row in ui.get(arm, {}).get("checks", [])
                     if row.get("ok") is True and isinstance(row.get("detail"), str)
                     and re.fullmatch(rf"{arm}/desktop-{view}-[0-9]+\.jpg", row["detail"])), None)
        if path is None or not path.is_file() or path.resolve() != path:
            return None
        pair.append(path.as_uri())
    return pair


def folder_counts(home, arm):
    snapshot = report.layout.snapshot(home / f"phase-4-{arm}.zip")
    if snapshot is None:
        return {}
    folders = set()
    for name in snapshot.production:
        parts = name.split("/")
        folders.update(tuple(parts[:depth]) for depth in range(1, len(parts)))
    return dict(folders=len(folders), nested=sum(len(parts) > 1 for parts in folders),
                depth=max(map(len, folders), default=0),
                root=sum("/" not in name for name in snapshot.production))


def usage_cards(home):
    """Use one aggregate per arm. Each aggregate already includes all recorded phases."""
    usage, warnings = report.api_usage(home)
    for notice in warnings:
        print(notice, file=sys.stderr)
    if not usage:
        return
    totals = [usage.get((0, arm), {}) for arm in "AB"]
    def metric(label, key):
        return [label, *(value(row.get(key)) for row in totals)]

    def charge(row, key):
        if key == "cost_write" and row.get("cache_write") is None and not row.get(key):
            return "—"
        return report.usd(row.get(key))

    if any(row.get("retries") for row in totals):
        yield ("Model API  /  Timing", "How did retries affect the clock?",
               "The clock kept running during retries. Repeating an input count does not generate a new answer. Only confirmed usage enters the cost comparison.",
               [metric("Scheduled retries", "retries"), metric("Input count retries", "count_retries"),
                metric("Scheduled wait · seconds", "retry_seconds"),
                metric("Unconfirmed attempts", "uncertain")], None)
    yield ("Model API  /  Recorded usage", "How many tokens did the API report?",
           "These counts come from responses with confirmed usage. Total tokens equal input plus output. A dash means the measurement was unavailable.",
           [metric("Responses", "requests"), metric("Input tokens", "input"),
            metric("Output tokens", "output"), metric("Total tokens", "total")], None)
    yield ("Model API  /  Breakdown", "What do the totals include?",
           "Cache reads and writes are part of input. Reasoning is part of output. Adding these details again would count the same tokens twice.",
           [metric("Cache reads", "cached"), metric("Cache writes", "cache_write"),
            metric("Reasoning tokens", "reasoning"), metric("Generated images", "images")], None)
    fees = [("Base input", "cost_input"), ("Cache reads", "cost_cached"),
            ("Cache writes", "cost_write"), ("Output with reasoning", "cost_output"),
            ("Total estimated cost", "cost")]
    yield ("Model API  /  Pricing", "Estimated cost in US dollars",
           "The lab applies the run’s rates to each confirmed response. The base input charge excludes cache charges. Streaming previews are excluded. The invoice may differ.",
           [[label, *(charge(row, key) for row in totals)] for label, key in fees], None)
    if any(row.get("images") for row in totals):
        yield ("Model API  /  Images", "How many images did each agent generate?",
               "Both agents could request images. Their usage and cost are already included in the totals.",
               [metric("Generated images", "images"),
                ["Image cost", *(charge(row, "cost_images") for row in totals)]], None)


def probe_card(data, phase):
    results = rows(data, phase, [(title, title) for title in report.PROBES])
    if all(data.get((phase, arm), {}).get("tests") == 0 for arm in "AB"):
        return (f"Developer tests  /  Release 0{phase}", "Who checked this release?",
                "The lab checked both applications independently. We found no Python test functions in either submission, so we cannot tell which defects the agents’ own tests would catch.",
                rows(data, phase, [("Developer test functions", "tests"), ("Independent API checks", "final"),
                                   ("Independent browser checks", "browser")]), None)
    if not any(re.fullmatch(r"\d+ / [1-9]\d*", str(cell)) for row in results for cell in row[1:]):
        return None
    return (f"Test sensitivity  /  Release 0{phase}", "Which defects did the tests catch?",
            "Each fraction shows how many verified changes the developer tests caught. Only cases with a passing original suite and an independently confirmed defect qualify.",
            rows(data, phase, [("Original suite", "control")]) + results, None)


def recorded_totals(data, *keys):
    for arm in "AB":
        values = [data.get((phase, arm), {}).get(key) for phase in report.PHASES for key in keys]
        yield value(sum(values)) if all(report.number(v) for v in values) else "—"


def footage_window(data, phase, origin, times):
    pair = [data.get((phase, arm), {}) for arm in "AB"]
    if not times or not report.number(origin) or not all(report.number(r.get(k)) for r in pair for k in ("start", "elapsed")):
        return None
    start = max(times[0] / 1000, min(r["start"] for r in pair) - origin)
    end = min(times[-1] / 1000, max(r["start"] + r["elapsed"] for r in pair) - origin)
    if end > start:
        return start, end, max(1, round((end - start) / 82))
    return None


def script(data, times, paths, preview):
    def results(n, *labels):
        return rows(data, n, labels)
    yield ("Field test", "Can Baliza help build a clinic?",
           "Two independent agents build Pawline, a veterinary clinic and pet shop app. The same model gets the same brief. Only the build on the right has Baliza.", [], None)
    yield ("Method", "One clock. Two clean starts.",
           "Both agents use GPT-6.1 Terra through the API with extra high reasoning. The shared clock starts after setup. Footage is accelerated. A dash means a measurement was unavailable.",
           [["Model API", "GPT-6.1 Terra", "GPT-6.1 Terra"], ["Reasoning effort", "Extra high", "Extra high"],
            ["Local storage", "SQLite", "SQLite"], ["Baliza", "Off", "1.0.6"]], None)
    if preview:
        yield ("Example", "Follow the work", "The two sides share the same clock.", [], [paths[-1].as_uri()]*2)
        yield (0, min(10, times[-1]/1000), 2, "The file tree shows a snapshot of each project.")
        return
    if skews := report.launch_skews(RUN):
        margin = max(skews.values())
        yield ("Method  /  First requests", f"Largest start gap · {margin:.3f} ms",
               "Both connections had to be ready before the first requests went out. These are local dispatch times. Network and server delays can still differ.",
               [["Folder layout", "Open", "Open"],["Unit suite","Optional","Optional"],
                ["Image tool","Available","Available"],["Startup guidance","None","Baliza"]],None)
    if (RUN/"runner-update.json").is_file():
        yield ("Method  /  Limits", "Test discovery changed in release one",
               "The runner initially missed tests at the project root on the left. Both runners received the same fix. The right side also tried unsupported commands. Those interactions count toward time and cost.", [], None)
    if (RUN/"relay-note.json").is_file() and report.load(RUN/"relay-note.json").get("issue") == "unsupported-maintain-file":
        yield ("Method  /  Limits", "One option was unavailable",
               "The lab rejected a file-specific maintenance query suggested by Baliza. The agent on the right continued without the result. The time and tokens still count.", [], None)
    if (RUN/"relay-interruption.json").is_file():
        gap = json.loads((RUN/"relay-interruption.json").read_text(encoding="utf8"))
        waits = [gap["resume_requested_at"] - gap["paused_at"][a] for a in "AB"]
        yield ("Method  /  Limits", "What the brief left open",
               "The shared brief left code structure, comments and tests to the agents. A relay issue delayed two file writes on the right. We restored the original blocks. The unequal pauses affect the clock.",
               [["Required folder layout", "None", "None"],["Required unit suite","None","None"],
                ["Restored writes", "0", "2"],["Relay pause",*[f"{v:.1f} s" for v in waits]]],None)
    instructions = [
        "The first release needs sign-in, separate clinics, pet records, appointments, inventory, payments and reports. Watch where each agent puts the business rules.",
        "Now move products between branches. Add split payments, commissions, loyalty points and subscriptions. Can both apps upgrade without losing records?",
        "Discounts change the basis for payment, points and commission. Refunds must reverse the original amounts. The clinic also wants a sales export.",
        "A new agent takes over each codebase without the original conversation. Add low-stock alerts, including the exact threshold, and keep them current as stock moves."
    ]
    footage = [
        "The file tree tracks saved files. The arrows show imports, files loaded by a page, HTTP calls, tests and packages. Browser views come from disposable copies of each app.",
        "Look for the number of places touched by a new rule. A payment affects more than just a screen. It also feeds customer rewards, refunds and reporting.",
        "One challenge here is historical data. Older sales must remain valid after a discount field appears. The upgrade check starts with a real database from the first release.",
        "The new agents receive the existing project files and written requirements. Their work gives us one example of what happens after a handoff."
    ]
    shots = [
        ("dashboard", "The first working dashboards", "These are the two dashboards after demo sign-in. Each app has its own synthetic records. Navigation and screen width are checked separately from the business rules."),
        ("sales", "Two approaches to checkout", "Both builds now have to reconcile two payment methods with one sale. The independent checks also try an incorrect sum and a refund."),
        ("reports", "Revenue after a rule change", "The reports have to reflect the discounted sale. A refund must remove the right amount even when other inventory changes happen in between."),
        ("stock", "When does an alert appear?", "A stock level equal to its threshold should trigger an alert. A refund can lift it out of the list again. The same rule applies to a branch filter.")
    ]
    try:
        origin = float((RUN / "A/.trial/go1").read_text())
    except (OSError, ValueError):
        origin = None
    for n, label in enumerate(LABELS, 1):
        interval = footage_window(data, n, origin, times)
        chapter = f"Release 0{n}" + (f"  /  {interval[2]}× footage" if interval else "")
        yield (chapter, label, instructions[n-1], [], None)
        if interval:
            yield (*interval, footage[n-1])
        shot, heading, caption = shots[n-1]
        if images := photos(n, shot):
            yield (f"Release 0{n}  /  Browser", heading, caption, [], images)
        yield (f"Release 0{n}  /  Checks", "What passed on submission?",
               "The application checks compare the first and last recorded attempts. A single attempt can appear in both rows. Browser checks cover desktop and mobile sizes.",
               results(n, ("First app API run","first"), ("Final app API run","final"), ("First browser run","first_browser"), ("Final browser run","browser")), None)
        if n in (2, 3) and (RUN / f"probes-{n}.json").is_file():
            if probe := probe_card(data, n):
                yield probe
        if n == 1:
            try:
                w = report.review_window(RUN)
            except (OSError, ValueError, sqlite3.Error, zlib.error):
                w = {}
            if report.confirmed_boundary_change(RUN):
                yield ("Recorded change  /  Phase 1", "One reminder, two stock defects",
                       "Baliza flagged two missing cases. We ran the tests from just before and after that reminder on identical code. Both defects slipped through before the edit. The new test caught both.",
                       [["Cases detected before", "—", "0 / 2"],["Cases detected after","—","2 / 2"],
                        ["Files changed", "—", "1 test file"]],None)
            elif w and w.get("before") and w.get("after"):
                yield ("Recorded change  /  Phase 1", "A review and the next save",
                       "On the right, compare the highest Python branch score at the first review request and the very next saved snapshot. The two sides are at different points in their work.",
                       [["At the request · " + w["before"],w["beforeA"],w["beforeB"]],
                        ["Next B save · " + w["after"],w["afterA"],w["afterB"]]],None)
            if probe := probe_card(data, 1):
                yield probe
            if (RUN / "guard-observation.json").is_file():
                yield ("Static analysis  /  Release 01", "Why did the stock reminder stay silent?",
                       "Both suites missed the stock defects. On the right, a helper raised the error. Baliza only looked for a direct raise. In a separate analysis, inlining the same error restored the reminder.",
                       [["Adjustment to zero","Missed","Missed"],["Sale of final unit","Missed","Missed"],
                        ["Adjacent bookings","Caught","Caught"]],None)
            yield ("Structure  /  First release", "Where did the code go?",
                   "File counts only tell part of the story. Compare the size of the largest file with the longest Python function and the highest branch score.",
                   results(1, ("Source files","prod"), ("Largest file · lines","largest"), ("Longest function · lines","function"), ("Peak Python branch score","complexity")), None)
    yield ("Structure  /  Final release", "How concentrated is the code?",
           "The largest file’s share is measured in bytes. Source line counts exclude empty lines. Tests and documentation are excluded from these size measures.",
           results(4, ("Source files","prod"), ("Source lines","lines"), ("Largest file · lines","largest"), ("Largest file · share","share")), None)
    folders = {(4, arm): folder_counts(RUN, arm) for arm in "AB"}
    if any(folders.values()):
        yield ("Structure  /  Final release", "Where are the source files?",
               "Folder counts include parent directories. Subfolders start at depth two. The report maps files to folders so you can inspect which responsibilities changed together.",
               rows(folders, 4, [("Files at project root","root"), ("Source folders","folders"),
                                 ("Of those, subfolders","nested"), ("Maximum depth","depth")]), None)
    yield ("Documentation  /  Final release", "What did the agents explain?",
           "A module summary helps a new developer find a file. A comment near a transaction can explain why several writes must stay together. These counts exclude tests and separate documentation.",
           results(4, ("Files naming a peer","linked_files"), ("Module docstrings","module_docs"),
                   ("Python comments","py_comments"), ("Web comment starts","web_comments")), None)
    if all(data.get((4, arm), {}).get("first_edit") for arm in "AB"):
        yield ("Handoff  /  First actions", "What happened before the first save?",
               "The clock starts when the brief arrives. Read commands can repeat. Each agent chose when to edit and when to run local tests. The independent checks came later.",
               results(4, ("To first save · min:sec","first_edit"), ("Read commands before save","early_reads"),
                       ("First local test run","first_unit"), ("Last local test run","unit")), None)
    output = [(data.get((4, arm), {}).get("output") or {}).get("total") for arm in "AB"]
    if any(output):
        yield ("Handoff  /  Reading", "How much text did the tools return?",
               "These counts include repeated reads and tool messages before long results were shortened. They exclude the brief and test logs. The API measures tokens separately.",
               [[label, *(value(d[i]) if d and i < len(d) else "—" for d in output)]
                for i, label in enumerate(["Recorded calls","Lines returned","Characters returned"])], None)
    yield ("Complexity  /  Final release", "Inside the Python functions",
           "The branch score measures decision points. A high score is a signal to inspect that function. The import check only sees local dependencies that can be resolved statically.",
           results(4, ("Longest function · lines","function"), ("Peak Python branch score","complexity"), ("Longest line · characters","longest"), ("Local import cycles","cycles")), None)
    yield ("Handoff  /  Evidence", "What changed in the handoff?",
           "The change count compares the last two snapshots. It includes added and removed source lines. The database test opens the first release’s records through every upgrade and refunds a sale.",
           results(4, ("Source files touched","edited"), ("Lines added or removed","churn"), ("Upgrade and refund","upgrade"), ("Final API run","final")), None)
    if probe := probe_card(data, 4):
        yield probe
    yield ("Interaction cost", "How often did Baliza speak?",
           "An agent can ask for a review directly. Automatic feedback is counted separately. Silent checks do not count as interruptions.",
           [["Agent requests", *recorded_totals(data, "requests")],
            ["Checks with feedback", *recorded_totals(data, "stop_notes", "edit_notes")]], None)
    yield from usage_cards(RUN)
    yield ("Findings", "One run, two implementations",
           "Compare the application checks with the highest branch score and the largest file’s share of the code. The full report separates first submissions, corrections and final results.",
           results(4, ("Final API run","final"), ("Browser checks","browser"), ("Peak Python branch score","complexity"), ("Largest file · share","share")), None)
    yield ("Baliza Lab  /  End", "What this run can tell us",
           "One pair cannot establish a general productivity gain. The full recording and replay let you inspect the same moments at your own pace. Narration uses a synthetic English voice.", [], None)


def main(preview=False):
    if __package__:
        from . import feature
    else:
        import feature
    feature.render(sample=preview)


if __name__ == "__main__":
    main("--test" in sys.argv)
