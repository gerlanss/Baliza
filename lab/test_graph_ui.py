"""Offline map checks with synthetic connections and legacy frames."""
import unittest

from lab.test_meter_ui import sample_frame, sandbox, show


class GraphUI(unittest.TestCase):
    def test_submission_holds_one_side_and_respects_manual_replay_modes(self):
        with sandbox(), show.sync_playwright() as pw:
            browser = pw.chromium.launch(channel='msedge', headless=True)
            page = browser.new_page(viewport={'width': 1920, 'height': 1080})
            page.route('**/*', lambda route: route.abort())
            page.set_content((show.LAB / 'stage.html').read_text('utf8'))
            frame = sample_frame()
            for arm in 'AB':
                frame[arm]['shots'] = {'login':'data:,'}
            def draw(t,mode="auto"):
                page.evaluate("([f,t,mode])=>draw(f,t,mode)", [frame,t,mode])
                return page.locator("#B").inner_html()
            frozen = draw(2)
            self.assertIn("Connection map",frozen)
            self.assertEqual(page.locator("#A .map").count(),0)
            for t in (10,21,37,64,105):
                self.assertEqual(draw(t),frozen)
            self.assertIn("Browser preview",page.locator("#A .pane").text_content())
            self.assertIn("Browser preview",draw(15,"preview"))
            self.assertNotIn("Connection map",draw(15,"code"))
            frame['B']['status']='Submitted'
            frame['B']['meter']['status']='running'
            self.assertIn("Browser preview",draw(15))
            frame['B'].pop('meter')
            self.assertIn("Connection map",draw(15))
            browser.close()

    def test_edges_ports_and_old_recordings(self):
        with sandbox(), show.sync_playwright() as pw:
            browser = pw.chromium.launch(channel='msedge', headless=True, args=['--disable-background-networking'])
            page = browser.new_page(viewport={'width': 1920, 'height': 1080})
            page.route('**/*', lambda route: route.abort())
            page.set_content((show.LAB / 'stage.html').read_text('utf8'))
            frame = sample_frame()
            web = [['index.html', 'app.js', 'asset'], ['index.html', 'style.css', 'asset'],
                   ['app.js', 'app.py', 'http'], ['app.py', 'index.html', 'asset']]
            backend = [['app.py', 'clinic/api.py', 'import'], ['tests/test_api.py', 'clinic/api.py', 'test'],
                       ['clinic/api.py', 'clinic/__init__.py', 'package']]
            for arm, links in [('A', web), ('B', web + backend)]:
                frame[arm]['m'].update(graph_links=links, graph_nodes={n: 15 for a, b, _ in links for n in (a, b)})
            page.evaluate("f=>draw(f, 10, 'auto')", frame)
            self.assertEqual(page.locator('.map').count(), 2)
            self.assertEqual(page.locator('#A .map .link').count(), 4)
            self.assertEqual(page.locator('#A .map .import').count(), 0)
            self.assertEqual(page.locator('#B .map .link[marker-end]').count(), 7)
            self.assertEqual(page.locator('#B .mapkey span').count(), 5)
            self.assertEqual(page.evaluate("""()=>new Set([...document.querySelectorAll(
                '#B .map .link')].map(e=>getComputedStyle(e).stroke)).size"""), 5)
            legacy = frame['A']['m']
            legacy.pop('graph_links')
            legacy.pop('graph_nodes')
            many = frame['B']['m']
            many['graph_nodes'].update({f'file{i}.py': 1 for i in range(30)})
            page.evaluate("f=>draw(f, 10, 'graph')", frame)
            self.assertEqual(page.locator('#A .map .import').count(), 1)
            self.assertEqual(page.locator('#B .map .node').count(), 14)
            self.assertTrue(page.evaluate("""()=>[...document.querySelectorAll('.pane,.mapkey')].every(
                el=>el.scrollWidth<=el.clientWidth+1 && el.scrollHeight<=el.clientHeight+1)"""))
            self.assertTrue(page.evaluate("""()=>{
                const cards=[...document.querySelectorAll('#B .node rect')].map(el=>el.getBoundingClientRect())
                return cards.every((a,i)=>cards.slice(i+1).every(b=>a.bottom<=b.top||b.bottom<=a.top||
                        a.right<=b.left||b.right<=a.left))
            }"""))
            legacy['edges'] = []
            page.evaluate("f=>draw(f, 10, 'graph')", frame)
            self.assertIn('No local links yet', page.locator('#A .map').text_content())
            browser.close()
