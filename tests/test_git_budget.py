"""A revisão só carrega blobs históricos depois de conferir todos os tamanhos."""
from io import BytesIO
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from baliza.git_scope import before_bounded, before_many, git


LIMIT = 2 * 1024 * 1024


class GitBudget(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name).resolve()
        git(cls.root, "init", "-q", "--template=")
        # Vários caminhos com o mesmo blob permitem testar 32 MiB sem criar 32 MiB em disco.
        cls.large = [f"src/{i:02}.ts" for i in range(17)]
        index = []
        for paths, content in [
            (cls.large, b"a"*LIMIT),
            (["excesso.ts"], b"b"*(LIMIT+1)),
            (["vazio.ts"], b""),
            (["src/a ação.ts"], b"\nA\r\n\0B"),
        ]:
            oid = subprocess.check_output(["git", "-C", str(cls.root), "hash-object", "-w", "--stdin"],
                                          input=content).strip()
            index.extend(b"100644 "+oid+b"\t"+p.encode()+b"\0" for p in paths)
        subprocess.run(["git", "-C", str(cls.root), "update-index", "-z", "--index-info"],
                       input=b"".join(index), check=True)
        git(cls.root, "-c", "core.hooksPath=unused", "-c", "user.name=Test",
            "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false", "commit", "-qm", "base")

    def test_distinguishes_new_empty_and_binary_blobs(self):
        paths = ["src/a ação.ts", "vazio.ts", "novo.ts"]
        originals = before_bounded(self.root, "HEAD", iter(paths))
        self.assertEqual(originals, before_many(self.root, "HEAD", paths))
        self.assertEqual(originals, {"src/a ação.ts": b"\nA\r\n\0B", "vazio.ts": b"", "novo.ts": None})
        self.assertEqual(before_bounded(self.root, "HEAD", ["novo.ts"]), {"novo.ts": None})
        self.assertEqual(before_bounded(self.root, "HEAD", []), {})

    def test_exact_limits_and_batch_by_object_id(self):
        with patch("baliza.git_scope.subprocess.run", wraps=subprocess.run) as run:
            originals = before_bounded(self.root, "HEAD", self.large[:16])
        self.assertEqual(len(originals), 16)
        self.assertTrue(all(len(data) == LIMIT for data in originals.values()))
        self.assertEqual(run.call_count, 2)
        self.assertEqual(run.call_args.kwargs["input"].count(b"\n"), 1)

    def test_oversized_blob_or_total_never_requests_content(self):
        for paths in (["vazio.ts", "excesso.ts"], self.large):
            with patch("baliza.git_scope.subprocess.run", wraps=subprocess.run) as run:
                self.assertIsNone(before_bounded(self.root, "HEAD", paths))
            self.assertEqual(run.call_count, 1)
            self.assertIn("--batch-check", run.call_args.args[0])

    def test_invalid_reference_or_tree_is_not_a_new_file(self):
        for ref, path in [("no-such-ref", "novo.ts"), ("HEAD", "src"), ("HEAD\n", "vazio.ts"),
                          ("HEAD", "nome\r.ts"), ("HEAD", "a\nb"), ("HEAD", "../a"),
                          ("HEAD", "C:/abs.ts"), ("HEAD", "/abs.ts"), ("HEAD", None)]:
            with self.subTest(ref=ref, path=path):
                self.assertIsNone(before_bounded(self.root, ref, [path]))

    def test_incomplete_or_inconsistent_responses_abort_the_entire_batch(self):
        commit = b"a"*40 + b" commit 100\n"
        header = b"b"*40 + b" blob 3\n"
        for meta, content in [
                (commit, b""), (commit+b"other missing\n", b""), (commit+header, header+b"ab\n"),
                (commit+header, b"c"*40+b" blob 3\nabc\n"), (commit+header, header+b"abc\nextra")]:
            with patch("baliza.git_scope._batch", side_effect=[BytesIO(meta), BytesIO(content)]):
                self.assertIsNone(before_bounded(self.root, "HEAD", ["a.ts"]))
