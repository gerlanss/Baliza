"""Local, synthetic broadcast tests. No HTTP server, live trial files or API calls."""

from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
import zlib
from unittest.mock import patch

if __package__:
    from . import director, replay, report, show
else:
    import director, replay, report, show


SAMPLE = dict(status='running', requests=32, images=1, cost_images=.03142, input=1_245_600, cached=1_000_000,
              retry=None, retry_delay=None, retries=1, uncertain=1,
              output=12_340, reasoning=7_124, total=1_257_940, cache_write=None,
              cost=4.245678, limit=None, reserved=.2495, pending_chars=43_820,
              pending_input=123_456, pending_output=10_752, pending_cost=.12893,
              cost_input=3.8021, cost_cached=.1, cost_write=0, cost_output=.343578, at=1000)


@contextmanager
def sandbox():
    with tempfile.TemporaryDirectory(dir=show.LAB, prefix='meter-test-') as folder:
        home = Path(folder)
        # tempfile caches the first resolved directory even after the env is restored.
        with (patch.object(show, 'RUN', home), patch.object(tempfile, 'tempdir', folder),
              patch.dict(os.environ, TEMP=folder, TMP=folder, TMPDIR=folder)):
            yield home


def sample_frame():
    frame = {'phase': 3}
    for arm in 'AB':
        data = show.Side(arm, None).d
        data.update(meter=SAMPLE, file='app.py', code=['def launch():', '    return True'],
                    edits=[1], files={'app.py': 2, 'api/router.py': 5},
                    log=[[30, 'SAVE', 'Editing checkpoint']] * 3,
                    m=show.inspect_tree({'app.py': 'import api.router', 'api/router.py': 'x = 2'}))
        frame[arm] = data
    frame['B']['meter'] = dict(SAMPLE, status='complete', images=0, cost_images=0, cache_write=25_000, cost_write=.003,
                               pending_input=None, pending_output=None, pending_chars=0, pending_cost=None)
    return frame


def zoom_frame():
    """A synthetic draft and a saved file with enough rows to fill both columns."""
    files = {'app.py': 'from clinic import routes'}
    for folder, names in (
        ('clinic', 'auth clients database errors pets routes staff'),
        ('clinic/inventory', 'alerts catalog counts ledger products stock transfers'),
        ('clinic/sales', 'checkout commissions discounts receipts refunds totals'),
        ('clinic/schedule', 'calendar conflicts slots'),
        ('tests', 'test_alerts test_checkout test_schedule test_stock'),
    ):
        for name in names.split():
            files[f'{folder}/{name}.py'] = f'"""Synthetic {name} module."""\n'
    files['clinic/inventory/stock.py'] = """from dataclasses import dataclass


@dataclass
class Item:
    name: str
    on_hand: int
    threshold: int | None


def needs_reorder(item):
    if item.threshold is None:
        return False
    return item.on_hand <= item.threshold


def inventory_alerts(products):
    alerts = []
    for item in products:
        if not needs_reorder(item):
            continue

        # A threshold of zero still counts when the last unit sells.
        alerts.append({
            "name": item.name,
            "stock": item.on_hand,
            "threshold": item.threshold,
        })

    return sorted(alerts, key=lambda row: row["stock"])"""
    files['clinic/sales/checkout.py'] = """from .discounts import validate_discount
from .receipts import issue_receipt


def total_after_discount(price, quantity, discount):
    gross = price * quantity
    validate_discount(discount, gross)
    return gross - discount


def checkout(order, cash, card):
    total = total_after_discount(
        order.price, order.quantity, order.discount
    )
    if cash + card != total:
        raise ValueError("Payment must match the final sale amount")

    # Keep a snapshot of each amount for later refunds.
    return issue_receipt(
        total=total,
        commission=total * order.commission_bps // 10000,
        points=total // 100,
        cash=cash,
        card=card,
    )"""
    frame = sample_frame()
    metrics = show.inspect_tree(files)
    metrics['longest_line'] = max(len(line) for source in files.values() for line in source.splitlines())
    for arm, name in zip('AB', ['clinic/inventory/stock.py', 'clinic/sales/checkout.py']):
        code = files[name].splitlines()
        frame[arm].update(files={k: len(v.splitlines()) for k, v in files.items()}, m=metrics,
                          code=code, file=name, draft=arm == 'A', draft_lines=len(code), line=1,
                          edits=[] if arm=='A' else [5, 6, 7, 8], save=65,
                          status='In progress' if arm=='A' else 'Submitted',
                          log=[[47, 'CREATE', 'clinic/sales/discounts.py'], [51, 'SAVE', 'Editing checkpoint'],
                               [64, 'WRITE', name]])
    return frame


class MeterTests(unittest.TestCase):
    def test_resume_skips_old_verdicts_and_keeps_new_events(self):
        with sandbox() as home, closing(sqlite3.connect(":memory:")) as db:
            root=home/"A"
            (root/".trial").mkdir(parents=True)
            (root/".trial/go1").write_text("100")
            (root/".trial/events.jsonl").write_text('{"time":102}\n{"time":109}\n')
            (home/"scores.jsonl").write_text('{"time":103}\n{"time":105}\n{"time":112}\n')
            db.executescript("create table frames(t,state);create table snapshots(t,arm,data);")
            files={"app.py":"a\nb","api/router.py":"x\n"*5}
            db.execute("insert into snapshots values(1,'A',?)",(zlib.compress(json.dumps(files).encode()),))
            db.execute("insert into frames values(7,?)",(zlib.compress(json.dumps(sample_frame()).encode()),))
            side=show.Side('A', root)
            show.restore(side,db)
            self.assertEqual((side.events,side.verdicts),(1,2))

    def test_image_subset_and_paired_dispatch_in_report(self):
        with sandbox() as home:
            text = dict(phase=1, at=1, input=10, output=20, total=30, cached=0, cache_write=0, reasoning=1,
                        cost=110000, cost_input=10000, cost_output=100000, cost_cached=0, cost_write=0)
            image = dict(text, kind='image', reasoning=0, cost=300500, cost_input=500, cost_output=300000)
            for arm, rows in [('A', [text, image]), ('B', [text])]:
                (home / f'usage-{arm}.json').write_text(json.dumps(dict(entries=rows)))
            paired = dict(phase=1, status='released', mode='start', skew_ms=0.040123)
            (home / 'start-1-start-1.json').write_text(json.dumps(paired))
            (home / 'start-1-start-2.json').write_text(json.dumps(dict(paired, status='aborted')))
            (home / 'start-1-resume-3.json').write_text(json.dumps(dict(paired, mode='resume', skew_ms=42)))
            self.assertEqual(report.launch_skews(home), {1: .040123})
            usage, warnings = report.api_usage(home)
            self.assertFalse(warnings)
            self.assertEqual(usage[0, 'A']['cost'], 410500)
            self.assertEqual(usage[1, 'A']['total'], 60)
            self.assertEqual(usage[0, 'B']['images'], 0)
            self.assertEqual(usage[1, 'A']['images'], 1)
            self.assertEqual(usage[0, 'A']['cost_images'], 300500)
            self.assertEqual(usage[0, 'A']['development']['cost'], 110000)
            self.assertEqual(usage[1, 'A']['development']['total'], 30)
            self.assertEqual(usage[0, 'A']['image_tokens'], 30)
            self.assertEqual(usage[1, 'A']['development'], usage[1, 'B']['development'])
            html = report.report(home)
            self.assertIn('Development cost excluding image generation',html)
            self.assertIn('0.040123 ms', html)
            self.assertIn('$0.0003005', html)
            self.assertIn('$0.0005205', html)
            self.assertIn(['Generated images', '1', '0'], list(director.usage_cards(home))[-1][3])

    def test_zoomed_code_and_tree(self):
        with sandbox(), show.sync_playwright() as pw:
            browser = pw.chromium.launch(channel='msedge', headless=True, args=['--disable-background-networking'])
            page = browser.new_page(viewport={'width': 1920, 'height': 1080})
            page.route('**/*', lambda route: route.abort())
            page.set_content((show.LAB / 'stage.html').read_text('utf8'))
            frame = zoom_frame()
            frame['B']['meter']['status'] = 'running'
            page.evaluate("f => draw(f, 65, 'auto', 'SYNTHETIC')", frame)
            for arm in 'AB':
                self.assertEqual(page.locator(f'#{arm} .src div').count(), 23)
                self.assertEqual(page.locator(f'#{arm} .treebody .file').count(), 22)
            self.assertIn('1.0.6', page.locator('#B .title').inner_text())
            self.assertIn('return sorted', page.locator('#A .src .tail').inner_text())
            self.assertEqual(page.locator('#A .codehead strong').inner_text(), 'stock.py')
            self.assertEqual(page.locator('#B .src div').first.locator('b').inner_text(), '2')
            stream = ['line ' + str(n) for n in range(31)] + ['\t' + '水' * 140 + 'LAST']
            frame['A'].update(draft_lines=111, line=80, code=stream)
            frame['B'].update(code=['x' * 261], line=195, files={frame['B']['file']: 195})
            page.evaluate("f => draw(f, 66, 'code', 'REPLAY')", frame)
            self.assertIn('LAST', page.locator('#A .src .tail').inner_text())
            self.assertIn('111', page.locator('#A .src').inner_text())
            self.assertIn('Wrapped', page.locator('#B .sourcebar').text_content())
            self.assertEqual(page.locator('#B .src').text_content().count('x'), 261)
            self.assertTrue(page.evaluate("""() => [...document.querySelectorAll(
                '#stage,.panel,.pane,.tree,.src,.src div,.codehead'
            )].every(el => el.scrollWidth <= el.clientWidth+1 && el.scrollHeight <= el.clientHeight+1)"""))
            browser.close()

    def test_tick_only_emits_public_counters(self):
        with sandbox() as home, closing(sqlite3.connect(':memory:')) as db:
            db.execute('create table snapshots(t, arm, data)')
            root = home / 'A'
            (root / '.trial').mkdir(parents=True)
            side = show.Side('A', root)
            self.assertNotIn('meter', side.tick(0, 0, db))
            file = root / '.trial/meter.json'
            file.write_text(json.dumps(dict(SAMPLE, unknown='discard', requests=True)))
            meter = side.tick(1, 0, db)['meter']
            self.assertEqual(meter, dict(SAMPLE, cost_write=None, requests=None))
            with patch.object(show, 'live', (b'', 1, {'A': meter})):
                self.assertEqual(show.state(), dict(sample=1, playing=True, meters={'A': meter}))
            file.write_text(json.dumps(dict(SAMPLE, status='imaging', prompt='PRIVATE')))
            entry = replay.meter_snapshot(show.read_meter(root))
            self.assertEqual((entry['status'], entry['images'], entry['cost_images']), ('imaging', 1, .03142))
            self.assertNotIn('prompt', entry)
            file.write_text(json.dumps(dict(SAMPLE, status='retrying', retry=3, retry_delay=15, retries=6)))
            entry = replay.meter_snapshot(show.read_meter(root))
            self.assertEqual((entry['status'], entry['retry'], entry['retry_delay'], entry['retries'],
                              entry['uncertain']), ('retrying', 3, 15, 6, 1))
            for invalid in ('{', '[]', '{"status": "unexpected"}'):
                file.write_text(invalid)
                self.assertNotIn('meter', side.tick(2, 0, db))

    def test_stage_and_live_details(self):
        with sandbox(), show.sync_playwright() as pw:
            browser = pw.chromium.launch(channel='msedge', headless=True, args=['--disable-background-networking'])
            page = browser.new_page(viewport={'width': 1920, 'height': 1080})
            page.route('**/*', lambda route: route.abort())
            page.set_content((show.LAB / 'stage.html').read_text('utf8'))
            frame = sample_frame()
            for mode in ('code', 'graph', 'preview'):
                page.evaluate("([frame, mode]) => draw(frame, 34, mode)", [frame, mode])
                self.assertTrue(page.evaluate("""() => [...document.querySelectorAll(
                    '#stage,.panel,.meter,.tokens,.summary,.pending,.log,.spend,.tokens div'
                )].every(el => el.scrollWidth <= el.clientWidth+1 && el.scrollHeight <= el.clientHeight+1)"""))
            self.assertEqual(page.locator('#model').inner_text(), 'GPT-6.1 Terra • Extra high • API')
            self.assertIn('10,752', page.locator('#A .pending').inner_text())
            self.assertIn('$4.2457', page.locator('#A .spend').inner_text())
            self.assertEqual(page.locator('#A .images').inner_text(), '1 image · $0.0314')
            self.assertEqual(page.locator('#B .images').inner_text(), '0 images · $0.0000')
            self.assertEqual(page.locator('#A .uncertain').inner_text(), '1 unconfirmed')
            self.assertNotIn('reserved', page.locator('#A .meter').inner_text().lower())
            self.assertNotIn('Preview', page.locator('#B .pending').inner_text())
            self.assertEqual(page.locator('#A .tokens div:nth-child(3) b').inner_text(), '—')
            self.assertIn('$0.0030', page.locator('#B .tokens').inner_text())
            page.evaluate("f => {f.B.meter.status='imaging';draw(f, 34, 'code')}", frame)
            self.assertIn('Generating image', page.locator('#B .pending').inner_text())
            page.evaluate("""f => {
               Object.assign(f.A.meter,{status:'retrying',retry:3,retry_delay:15,retries:2,requests:125,uncertain:12})
               draw(f, 34, 'code')
            }""", frame)
            self.assertIn('Retry 3/5', page.locator('#A .pending').inner_text())
            self.assertIn('15 s delay', page.locator('#A .pending').inner_text())
            self.assertIn('12 unconfirmed', page.locator('#A .spend').inner_text())
            self.assertTrue(page.evaluate("""() => [...document.querySelectorAll(
                '#A .spend,#A .pending,#A .summary'
            )].every(el => el.scrollWidth <= el.clientWidth+1)"""))
            frame['A'].update(draft=True, draft_lines=31)
            page.evaluate("f => draw(f, 34, 'code')", frame)
            self.assertIn('Streaming draft', page.locator('#A .pane .bar').text_content())
            self.assertEqual(page.locator('#A .codehead small').inner_text(), '31 lines')
            self.assertIn('Saved source', page.locator('#B .pane .bar').text_content())
            self.assertEqual(page.locator('#B .codehead small').inner_text(), '2 lines')
            meters = {a: frame[a].pop('meter') for a in 'AB'}
            page.evaluate('f => draw(f, 0)', frame)
            self.assertEqual(page.locator('.meter').count(), 0)
            page.close()
            page = browser.new_page()
            page.route('**/*', lambda route: route.abort())
            page.evaluate('window.fetch=async()=>({json:async()=>({sample:0,playing:true})})')
            page.set_content((show.LAB / 'live.html').read_text('utf8'))
            self.assertTrue(page.locator('#toggle').is_hidden())
            page.evaluate('m => usage(m)', meters)
            page.click('#toggle')
            self.assertIn('$0.128930', page.locator('#entries .A').inner_text())
            self.assertIn('$4.245678', page.locator('#entries .A').inner_text())
            self.assertIn('$0.031420', page.locator('#entries .A').inner_text())
            self.assertIn('Running', page.locator('#entries .A').inner_text())
            self.assertIn('1 unconfirmed', page.locator('#entries .A').inner_text())
            page.evaluate("m => usage({A:{...m,status:'retrying',retry:2,retry_delay:7,retries:6}})", meters['A'])
            self.assertIn('Retry 2/5', page.locator('#entries .A').inner_text())
            self.assertIn('7 s delay', page.locator('#entries .A').inner_text())
            self.assertIn('6 retries', page.locator('#entries .A').inner_text())
            self.assertNotIn('$0.249500', page.locator('#entries .A').inner_text())
            browser.close()


if __name__ == '__main__':
    unittest.main()
