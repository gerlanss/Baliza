"""Exercise disposable previews using synthetic data only.

Set PAWLINE_DOCKER=1 to also exercise the local image and internal network.
"""
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from lab import container_preview as docker, preview


_APP = b"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os, sqlite3

assert os.getuid() != 0
assert 'PREVIEW_TEST_CANARY' not in os.environ
assert os.environ['DB_PATH'] == '/app/preview.db'
with sqlite3.connect(os.environ['DB_PATH']) as db:
    db.execute('CREATE TABLE messages (size INTEGER)')

class Echo(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    def do_POST(self):
        data = self.rfile.read(int(self.headers['Content-Length']))
        with sqlite3.connect(os.environ['DB_PATH']) as db:
            db.execute('INSERT INTO messages VALUES (?)', (len(data),))
        self.send_response(200)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

ThreadingHTTPServer(('127.0.0.1', int(os.environ['PORT'])), Echo).serve_forever()
"""


class ContainerPreview(unittest.TestCase):
    def setUp(self):
        build = preview.ROOT / "build"
        build.mkdir(exist_ok=True)
        folder = tempfile.TemporaryDirectory(prefix="synthetic-preview-", dir=build)
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)

    def test_network_must_be_internal_and_no_local_fallback(self):
        with patch.dict(os.environ, PAWLINE_DOCKER="1"), patch.object(
                docker, "_docker", return_value="false") as call, patch.object(
                preview.subprocess, "Popen", side_effect=AssertionError("unexpected process")):
            with self.assertRaisesRegex(RuntimeError, "internal"):
                with preview.instance(self.home, "sample", {Path("app.py"): _APP}):
                    self.fail("server must not start")
        self.assertEqual(call.call_count, 1)
        self.assertEqual(list(self.home.iterdir()), [])

    def test_failed_attachment_removes_only_the_created_container(self):
        cid = "a" * 64
        with patch.object(docker, "_docker", side_effect=["true", cid, "", ""]) as call, patch.object(
                docker, "_endpoint", side_effect=RuntimeError("startup failed")):
            with self.assertRaisesRegex(RuntimeError, "startup failed"):
                with docker.serve(self.home, 49100, self.home / "STOP"):
                    self.fail("server must not start")
        commands = [c.args[1:] for c in call.call_args_list]
        self.assertEqual(commands[-2:], [("stop", "--time=1", cid), ("rm", cid)])
        create = commands[1]
        self.assertEqual(create.count("--mount"), 1)
        self.assertIn(f"type=bind,src={self.home.resolve()},dst=/app", create)
        for arg in ("--pull=never", "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
                    "--pids-limit=64", "--cpus=1", "--memory=384m", "127.0.0.1:49100:49100",
                    "pawline-private", "DB_PATH=/app/preview.db", "PORT=49100"):
            self.assertIn(arg, create)

    @unittest.skipUnless(os.environ.get("PAWLINE_DOCKER") == "1", "Requires Docker preview mode")
    def test_real_guest_keepalive_concurrency_sqlite_and_cleanup(self):
        for host in (b"127.0.0.1", b"0.0.0.0"):
            files = {Path("app.py"): _APP.replace(b"127.0.0.1", host)}
            with self.subTest(host=host), patch.dict(os.environ, PREVIEW_TEST_CANARY="synthetic"):
                with preview.instance(self.home, "sample", files) as url:
                    address = urlsplit(url)
                    self.assertEqual(address.hostname, "127.0.0.1")

                    def echo(value):
                        client = HTTPConnection(address.hostname, address.port, timeout=8)
                        try:
                            for data in (bytes([value]) * 180000, b"ok"):
                                client.request("POST", "/", body=data)
                                self.assertEqual(client.getresponse().read(), data)
                        finally:
                            client.close()

                    with ThreadPoolExecutor(max_workers=4) as pool:
                        list(pool.map(echo, range(4)))
                    db_file, = self.home.glob("preview-sample-*/preview.db")
                    conn = sqlite3.connect(db_file)
                    try:
                        self.assertEqual(conn.execute("SELECT count(*) FROM messages").fetchone(), (8,))
                    finally:
                        conn.close()
                self.assertEqual(list(self.home.iterdir()), [])

    @unittest.skipUnless(os.environ.get("PAWLINE_DOCKER") == "1", "Requires Docker preview mode")
    def test_real_guest_startup_failure(self):
        with self.assertRaises(RuntimeError):
            with preview.instance(self.home, "bad", {Path("app.py"): b"raise SystemExit(7)"}):
                self.fail("server must not start")
        self.assertEqual(list(self.home.iterdir()), [])
