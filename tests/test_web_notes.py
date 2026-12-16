"""Asynchronous decisions with local evidence in JavaScript and TypeScript sources."""
import unittest

from baliza.languages import analyze
from baliza.web_notes import facts


_SEARCH = """export async function search(term: string) {
    pending.current?.abort();
    pending.current = new AbortController();
    return fetch('/private', {
        signal: pending.current.signal
    });
}"""

_GUARD = """const refresh = async () => {
    const req = ++version.current;
    const response = await api.list();
    if (req !== version.current) return;
    setItems(response);
}"""

_SAVE = """async function save(next) {
    const before = items;
    setItems(next);
    try {
        await api.update(next);
    } catch (error) {
        setItems(before);
    }
}"""


def inspect(source, path="src/items.tsx"):
    return facts(path, source, analyze(path, source))


class WebNotes(unittest.TestCase):
    def test_locations_are_decisions_and_do_not_include_literals_or_comments(self):
        source = "\n".join([_SEARCH, _GUARD, _SAVE.replace("try {", "try { // SECRET")])
        self.assertEqual(inspect(source), [
            dict(kind="race", line=2, name="search"),
            dict(kind="race", line=11, name="refresh"),
            dict(kind="rollback", line=20, name="save"),
        ])

    def test_plain_controller_and_reversed_comparison(self):
        simple = _SEARCH.replace(".current", "").replace("?.", ".")
        self.assertEqual(inspect(simple), [dict(kind="race", line=2, name="search")])
        local = _SEARCH.replace("pending.current = new AbortController();",
                                "const ctrl = new AbortController(); pending.current = ctrl;")
        local = local.replace("pending.current.signal", "ctrl.signal")
        self.assertEqual(inspect(local), [dict(kind="race", line=2, name="search")])
        guard = _GUARD.replace("req !== version.current) return;", "version.current !== req) { return; }")
        self.assertEqual(inspect(guard, "cache.mjs"), [dict(kind="race", line=4, name="refresh")])

    def test_rollback_inside_method_with_no_catch_binding(self):
        method = _SAVE.replace("function ", "").replace("catch (error)", "catch")
        self.assertEqual(inspect("class Cart { " + method + " }", "cart.js"),
                         [dict(kind="rollback", line=7, name="save")])

    def test_plain_requests_and_partial_evidence_are_quiet(self):
        for source in (
            "async function search() { return await fetch('/items'); }",
            "function sum(a, b) { return a + b; }",
            _SEARCH.replace("pending.current?.abort();", ""),
            _SEARCH.replace("pending.current.signal", "other.signal"),
            _SEARCH.replace("pending.current = new", "other = new"),
            _SEARCH.replace("return fetch", "pending.current = other; return fetch"),
            _SEARCH.replace("return fetch", "return schedule(() => fetch").replace("});", "}));"),
            _SEARCH.replace("pending.current?.", "const cancel = () => pending.current?."),
            _GUARD.replace("await ", ""),
            _GUARD.replace("req !==", "response !=="),
            _GUARD.replace("return;", "report();"),
            _GUARD.replace("await api.list()", "async () => await api.list()"),
            _SAVE.replace("setItems(next);", ""),
            _SAVE.replace("setItems(next);", "setItems(before);"),
            _SAVE.replace("await ", ""),
            _SAVE.replace("setItems(before)", "setError(before)"),
            _SAVE.replace("const before = items", "const before = customer"),
            _SAVE.replace("const before = items", "const before = items.length"),
            _SAVE.replace("setItems(before)", "setItems(error)"),
            _SAVE.replace("catch (error)", "catch (before)"),
            _SAVE.replace("setItems(before)", "const before = error; setItems(before)"),
            _SAVE.replace("setItems(next);", "onClick(() => setItems(next));"),
            _SAVE.replace("setItems(before);", "function reset() { setItems(before); }"),
        ):
            with self.subTest(source=source):
                self.assertEqual(inspect(source), [])

    def test_examples_inside_comments_strings_and_separate_functions(self):
        for source in (
            "/* " + _SEARCH + " */",
            "const example = `" + _GUARD + "`;",
            'const example = "' + _SAVE.replace("\n", " ") + '";',
            "// " + _GUARD.replace("\n", " "),
            _GUARD.replace("const response", "}\nasync function other() { const response"),
            _SAVE.replace("try {", "async function submit() { try {") + "}",
            _SEARCH[:-1],
        ):
            with self.subTest(source=source):
                self.assertEqual(inspect(source), [])

    def test_explanations_are_local_and_ignore_strings_and_generic_markers(self):
        explained = "/**\n * Evita respostas fora de ordem.\n */\n" + _SEARCH
        self.assertEqual(inspect(explained), [])
        self.assertEqual(inspect(_SAVE.replace("try {", "try { // Reverte se a API falhar.")), [])
        self.assertEqual(inspect(_GUARD.replace("if (", "/* Ignore stale responses */ if (")), [])
        self.assertEqual(inspect(explained + "\n" + _SAVE), [dict(kind="rollback", line=17, name="save")])
        for note in ("// TODO", "// FIXME avoid stale responses", "const why = '// Avoid stale responses';"):
            self.assertEqual(inspect(_GUARD.replace("if (", note+"\n    if (")),
                             [dict(kind="race", line=5, name="refresh")])

    def test_skips_generated_files_tests_unsupported_languages_and_large_sources(self):
        for path in ("src/generated/items.ts", "src/items.gen.ts", "src/items.min.js",
                     "src/__tests__/items.tsx", "src/items.spec.ts", "items.test.js", "items.d.ts",
                     "tests/items.js", "items.java"):
            with self.subTest(path=path):
                self.assertEqual(inspect(_SAVE, path), [])
        for header in ("// @generated", "// Automatically generated by example", "// NÃO EDITE"):
            self.assertEqual(inspect(header+"\n"+_SAVE), [])
        self.assertEqual(facts("items.js", _SAVE + " "*(256*1024), analyze("items.js", _SAVE)), [])
