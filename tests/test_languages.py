"""Exemplos mínimos de símbolos e referências. Nenhuma fonte é executada."""
from textwrap import dedent
import unittest

from baliza.languages import LANGUAGES, analyze


class Languages(unittest.TestCase):
    def scan(self, extension, source):
        return analyze("src/code" + extension, dedent(source).strip("\n"))

    def test_all_programming_languages(self):
        examples = {
            ".py": "async def process(item):\n    return await store.save(item)",
            ".dart": "Future<void> process(int n) async { store.save(n); }",
            ".cs": "class Repo { public void process(int n) { store.save(n); } }",
            ".java": "class Repo { public final void process(int n) { store.save(n); } }",
            ".go": "func (db Repo) process(n int) (bool, error) { return db.save(n) }",
            ".rs": "pub fn process<'a>(n: &'a str) -> bool { store::save(n) }",
            ".lua": "function repo:process(n) if n then store:save(n) end end",
            ".cpp": "bool Repo::process(int n) const { return store->save(n); }",
            ".php": "<?php function process($n): bool { return $store->save($n); }",
            ".ts": "export async function process(n: number): Promise<void> { await store.save(n) }",
            ".js": "export const process = async input => store.save(input);",
        }
        for ext, source in examples.items():
            with self.subTest(lang=LANGUAGES[ext]):
                data = self.scan(ext, source)
                self.assertIn("process", {r["name"] for r in data["symbols"]})
                self.assertEqual([r["name"] for r in data["calls"]], ["save"])

    def test_js_ts_signatures_qualified_and_component_references(self):
        source = """\
            export async function settlePayments(
              payments: Input[], total: number
            ): Promise<PaymentSettlement> {
              return client.receipts.submit<number>(payments, total);
            }
            const Receipt = React.forwardRef<HTMLDivElement, Props>(
              (props, ref) => <Summary onClick={printReceipt} ref={ref} />
            );
            const close = closeCustomerTabAction.bind(null, tabId);
        """
        data = self.scan(".tsx", source)
        self.assertEqual(data["symbols"], [
            dict(name="settlePayments", line=1, end=5, kind="function"),
            dict(name="Receipt", line=6, end=8, kind="component"),
        ])
        refs = {item["name"]:item["line"] for item in data["calls"]}
        self.assertEqual(refs["submit"], 4)
        self.assertEqual(refs["Summary"], 7)
        self.assertEqual(refs["printReceipt"], 7)
        self.assertEqual(refs["closeCustomerTabAction"], 9)
        self.assertNotIn("settlePayments", refs)
        self.assertNotIn("HTMLDivElement", refs)

    def test_class_methods_arrow_and_return_type(self):
        data = self.scan(".ts", """\
            export class Invoice {
              async submit(payment: Payment): Promise<Item> {
                return this.save(payment);
              }
            }
            export const commit = async (payment: Payment): Promise<void> => {
              await services.post(payment);
            };
            const issue = <T>(x: T) => handle(x);
            function lookup(n: number): { value: number } { return { value: get(n) }; }
        """)
        self.assertEqual([(r["name"],r["line"],r["end"]) for r in data["symbols"]],
                         [("Invoice",1,5),("submit",2,4),("commit",6,8),("issue",9,9),("lookup",10,10)])
        self.assertEqual([r["name"] for r in data["calls"]], ["save","post","handle","get"])

    def test_javascript_and_typescript_variants(self):
        for ext in (".js",".jsx",".mjs",".cjs",".ts",".tsx",".mts",".cts"):
            with self.subTest(extension=ext):
                data = self.scan(ext, "const pay = function(item) { people.charge?.(item) }")
                self.assertEqual([r["name"] for r in data["symbols"]], ["pay"])
                self.assertEqual(data["calls"], [dict(name="charge",line=1)])

    def test_cpp_variants(self):
        for ext in (".cc", ".cpp", ".cxx", ".h", ".hpp"):
            data = self.scan(ext, "inline int charge() { return ledger.save(); }")
            self.assertEqual([r["name"] for r in data["symbols"]], ["charge"])
            self.assertEqual(data["calls"], [dict(name="save",line=1)])

    def test_typed_callbacks_qualified_components_and_alternative_definitions(self):
        data = self.scan(".tsx", """\
            export const Render: (x: Price) => JSX.Element = item => (
              <ui.Preview value={item} />
            );
        """)
        self.assertEqual(data["symbols"], [dict(name="Render",line=1,end=3,kind="function")])
        self.assertEqual(data["calls"], [dict(name="Preview",line=2)])
        for ext, source in [
            (".go", "type Report struct { Price int }"),
            (".lua", "local Report = function() return {} end"),
            (".java", "public void Report() throws IOException {}"),
        ]:
            with self.subTest(extension=ext):
                self.assertEqual(self.scan(ext,source)["symbols"][0]["name"], "Report")

    def test_comments_literals_and_expression_bodies(self):
        data = self.scan(".js", """\
            // function nope() { invalid() }
            /* function nope() {
               return invalid( ); } */
            const value = 'function nope() { invalid() }'
            const regex = /invalid(foo)/;
            const text = `
              function nope() { another() }
            `;
            function run() {
              const close = "}";
              if (ready()) { runNow(); }
            }
        """)
        self.assertEqual(data["symbols"], [dict(name="run",line=9,end=12,kind="function")])
        self.assertEqual(data["calls"], [dict(name="ready",line=11),dict(name="runNow",line=11)])
        lua = self.scan(".lua", "--[[ function nope() end ]]\nfunction start()\n send()\nend")
        self.assertEqual(lua["symbols"], [dict(name="start",line=2,end=4,kind="function")])
        self.assertEqual(lua["calls"], [dict(name="send",line=3)])

    def test_sql_and_prisma(self):
        for ext in (".sql", ".psql", ".ddl"):
            data = self.scan(ext, """\
                -- CREATE TABLE false_table (id INT);
                CREATE TABLE IF NOT EXISTS public."Receipt" (
                  id INT PRIMARY KEY
                );
                CREATE VIEW Sales AS SELECT * FROM "Receipt";
                SELECT 'FROM phantom';
            """)
            self.assertEqual(data["symbols"], [
                dict(name="Receipt",line=2,end=4,kind="table"),
                dict(name="Sales",line=5,end=5,kind="view"),
            ])
            self.assertEqual(data["calls"], [dict(name="Receipt",line=5)])
        data = self.scan(".prisma", "model Receipt {\n id String @id @default(cuid())\n}\n")
        self.assertEqual(data["symbols"], [dict(name="Receipt",line=1,end=3,kind="model")])
        self.assertFalse(data["calls"])

    def test_html_and_component_scripts(self):
        for ext in (".html",".vue",".svelte"):
            with self.subTest(extension=ext):
                data = self.scan(ext, """\
                    <!-- <Hidden /> -->
                    <script lang="ts">
                      function open() { client.show(); }
                    </script>
                    <main id="counter">
                      <SaleSummary />
                    </main>
                    <style>.text-sales { color: red }</style>
                """)
                self.assertEqual([s["name"] for s in data["symbols"]], ["open","counter",".text-sales"])
                self.assertEqual(data["calls"], [dict(name="show",line=3),dict(name="SaleSummary",line=6)])

    def test_css_selectors_and_comments(self):
        data = self.scan(".css", """\
            /* .hidden {} */
            @media (width >= 700px) {
              .my-card, #panel:hover {
                content: ".phantom {}";
              }
            }
        """)
        self.assertEqual([(r["name"],r["line"],r["end"]) for r in data["symbols"]],
                         [(".my-card",3,5),("#panel",3,5)])
        self.assertFalse(data["calls"])

    def test_unrecognized_paths_empty_and_partially_written_sources(self):
        self.assertEqual(self.scan(".txt", "function unknown() {}"), dict(symbols=[],calls=[]))
        for ext in LANGUAGES:
            self.assertEqual(self.scan(ext, ""), dict(symbols=[],calls=[]))
            self.scan(ext, "function incomplete(\n if (ref(")
        self.assertFalse(self.scan(".ts","const text = 'a string // misleading()")["calls"])
        self.assertFalse(self.scan(".py","def incomplete(")["symbols"])
