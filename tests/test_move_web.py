"""Simulações de deslocamento de módulos, sem tocar nos arquivos da aplicação."""
from pathlib import Path
import unittest
from unittest.mock import patch

from baliza.move_web import rewrite
from baliza.portable import Project


_MOVE = {"src/cart-total.js": "src/cart/cart-total.js"}


def plan(files, moves=None, skipped=()):
    project = Project(Path.cwd(), snapshot=(files.copy(), list(skipped)))
    with patch("builtins.open", side_effect=AssertionError("acesso ao disco")):
        changed = rewrite(project, moves if moves is not None else _MOVE)
    assert project.files == files
    return changed


class MoveWeb(unittest.TestCase):
    def test_nested_topics_at_different_depths(self):
        moves = {"sales-refund-card-rate.ts": "sales/refund/card/sales-refund-card-rate.ts",
                 "sales-round.ts": "sales/sales-round.ts"}
        files = {"sales-refund-card-rate.ts": "import './sales-round'; import './base.js';",
                 "sales-round.ts": "export * from './sales-refund-card-rate';",
                 "base.ts": "", "tests/rate.test.ts": "import '../sales-refund-card-rate.js';"}
        self.assertEqual(plan(files, moves), {
            "sales-refund-card-rate.ts": "import '../../sales-round'; import '../../../base.js';",
            "sales-round.ts": "export * from './refund/card/sales-refund-card-rate';",
            "tests/rate.test.ts": "import '../sales/refund/card/sales-refund-card-rate.js';",
        })

    def test_batch_inbound_outbound_internal_and_tests(self):
        moves = {**_MOVE, "src/cart-tax.js": "src/cart/cart-tax.js",
                 "src/pay.js": "src/billing/pay.js"}
        files = {
            "src/base.js": "export const rate = 1",
            "src/cart-tax.js": "import {total} from './cart-total.js';",
            "src/cart-total.js": "import './cart-tax.js';\r\nimport {rate} from './base.js';\r\n"
                                 "export {pay} from './pay.js';\r\n",
            "src/pay.js": 'export * as cart from "./cart-total.js";',
            "src/index.js": "export * from './cart-total.js'; export * from './cart-tax.js';",
            "test/run.cjs": "const {pay} = require( '../src/pay' ); require('../src/cart-tax.js');",
        }
        self.assertEqual(plan(files, moves), {
            "src/cart-total.js": "import './cart-tax.js';\r\nimport {rate} from '../base.js';\r\n"
                                 "export {pay} from '../billing/pay.js';\r\n",
            "src/pay.js": 'export * as cart from "../cart/cart-total.js";',
            "src/index.js": "export * from './cart/cart-total.js'; export * from './cart/cart-tax.js';",
            "test/run.cjs": "const {pay} = require( '../src/billing/pay' ); require('../src/cart/cart-tax.js');",
        })

    def test_typescript_resolution_style_and_index_directory(self):
        files = {
            "src/paymentsPrice.ts": "import foo, * as x from './lib'; import type {Key} from './keys.js';",
            "src/keys.ts": "", "src/lib/index.ts": "",
            "view.tsx": 'import type {Price} from "./src/paymentsPrice";\n'
                        'import { type Price as P } from "./src/paymentsPrice.js";\n'
                        'export type { Price } from "./src/paymentsPrice.ts";',
            "entry.cts": "import mod = require('./src/paymentsPrice');",
        }
        moves = {"src/paymentsPrice.ts": "src/billing/paymentsPrice.ts"}
        self.assertEqual(plan(files, moves), {
            "src/paymentsPrice.ts": "import foo, * as x from '../lib'; import type {Key} from '../keys.js';",
            "view.tsx": files["view.tsx"].replace("./src/", "./src/billing/"),
            "entry.cts": "import mod = require('./src/billing/paymentsPrice');",
        })

    def test_change_only_literal_in_static_declaration(self):
        header = ("// baliza:links[example] src/cart-total.js\r\n"
                  "// import './src/cart-total.js';\r\n"
                  'const label = "require(\'./src/cart-total.js\')";\r\n'
                  "const path = './src/cart-total.js';\r\n"
                  "const demo = `import('./src/cart-total.js')`;\r\n"
                  "/* export * from './src/cart-total.js'; */\r\n"
                  "import {\r\n  total /* old */ as sum\r\n} from /* here */ ")
        files = {"src/cart-total.js": "export const total=1;",
                 "main.js": header+"'./src/cart-total.js';"}
        self.assertEqual(plan(files), {"main.js": header+"'./src/cart/cart-total.js';"})

    def test_external_packages_unrelated_dynamic_paths_and_unchanged_modules(self):
        files = {"src/cart-total.js": "import assert from 'node:assert'; export default 1;",
                 "src/page.js": "const x = import('./other.js'); import './local.css'; require.resolve('node:fs');",
                 "src/other.js": "export const x = 0;",
                 "package.json": '{"main":"./src/other.js"}',
                 "index.html": '<!-- <script src="src/cart-total.js"></script> -->'}
        self.assertEqual(plan(files), {})
        self.assertEqual(plan(files, {}), {})

    def test_ambiguous_missing_or_newly_resolved_paths_are_rejected(self):
        for extra in (
            {"main.js": "import './src/cart-total'", "src/cart-total.ts": ""},
            {"main.js": "import './src/cart-total'", "src/cart-total/index.js": ""},
            {"main.js": "import './src/cart-total'", "src/cart/cart-total.ts": ""},
            {"main.js": "import './src/cart/cart-total.js'"},
            {"main.js": "import './src/CART-total.js'"},
            {"src/cart-total.js": "import './missing'"},
            {"src/cart/CART-total.js": ""},
        ):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                plan({"src/cart-total.js": "", **extra})

    def test_unsupported_references_and_aliases_stop_the_batch(self):
        for code in (
            "import('./src/cart-total.js')", "import('./src/cart-total.js?raw')",
            "import x from './src/cart-total.js?worker'", "require('./src/' + name)",
            "import(`./src/${name}.js`)", "const fn = require; fn('./src/cart-total.js')",
            "require.resolve('./src/cart-total.js')", "import.meta.glob('./src/*.js')",
            "new URL('./src/cart-total.js', import.meta.url)", "jest.mock('./src/cart-total.js')",
            "import x from '@/cart-total'", "import x from '/src/cart-total.js'",
        ):
            with self.subTest(code=code), self.assertRaises(ValueError):
                plan({"src/cart-total.js": "", "main.js": code})
        with self.assertRaises(ValueError):
            plan({"src/cart-total.js": "", "main.ts": "import '@/cart-total'",
                  "tsconfig.json": '{"compilerOptions":{"paths":{"@/*":["src/*"]}}}'})

    def test_resources_and_consumers_outside_plain_scripts(self):
        for source in ("import './total.css'", "import data from './items.json'",
                       "const dir = __dirname", "const uri = import.meta.url",
                       "fetch('./asset.txt')", "new URL('./img.png', import.meta.url)",
                       "const here = module.filename", "const icon = './media/cart.svg'"):
            with self.subTest(source=source), self.assertRaises(ValueError):
                plan({"src/cart-total.js": source, "src/total.css": ""})
        for path, source in (
            ("pages/a.html", '<script src="../src/cart-total.js?v=1"></script>'),
            ("index.html", '<base href="src/"><script type="module">import "./cart-total.js";</script>'),
            ("index.html", '<link href="src/cart-total.js" rel="modulepreload">'),
            ("index.html", '<script type="importmap">{"imports":{"totals":"./src/cart-total.js"}}</script>'),
            ("package.json", '{"main":"./src/cart-total.js"}'),
            ("tsconfig.json", '{"compilerOptions":{"paths":{"@price":["./src/cart-total"]}}}'),
            ("worker.js", "new Worker(`./src/cart-total.js`)"),
            ("app.vue", "<script>import './src/cart-total.js'</script>"),
            ("auto.ts", "// @generated\nimport './src/cart-total.js'"),
        ):
            with self.subTest(path=path), self.assertRaises(ValueError):
                plan({"src/cart-total.js": "", path: source})

    def test_partial_index_and_unsafe_destinations(self):
        with self.assertRaises(ValueError):
            plan({"src/cart-total.js": ""}, skipped=["missing.js"])
        for target in ("../cart-total.js", "src/../cart-total.js", "src/cart/different.js",
                       "src/cart/../deep/cart-total.js", "other/deep/cart-total.js"):
            with self.subTest(target=target), self.assertRaises(ValueError):
                plan({"src/cart-total.js": ""}, {"src/cart-total.js": target})
