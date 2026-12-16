"""Run a disposable Pawline server with only its staging directory mounted."""
from contextlib import contextmanager
import itertools
import os
import re
import socket
import socketserver
import struct
import subprocess
import tempfile
import threading


NETWORK = "pawline-private"
IMAGE = "python:3.12-slim"

# The app may bind only to loopback. Keep its PORT unchanged for generated URLs.
# Some Docker Desktop versions omit the published port on internal networks.
# In that case stdin/stdout carry frames (connection ID, byte count, payload).
_RELAY = r'''
import asyncio, errno, os, socket, struct, sys

port = int(os.environ["PORT"])
header = struct.Struct("!II")

async def pump(reader, writer):
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
        writer.write_eof()
    except OSError:
        pass

async def forward(reader, writer):
    try:
        r, w = await asyncio.open_connection("127.0.0.1", port)
        try:
            await asyncio.gather(pump(reader, w), pump(r, writer))
        finally:
            w.close()
    finally:
        writer.close()

def send(key, data):
    sys.stdout.buffer.write(header.pack(key, len(data)) + data)
    sys.stdout.buffer.flush()

async def pipe():
    clients = {}
    tasks = set()
    async def receive(key, reader, writer):
        try:
            while data := await reader.read(65536):
                send(key, data)
        except OSError:
            pass
        finally:
            clients.pop(key, None)
            writer.close()
            send(key, b"")

    stream = asyncio.StreamReader()
    await asyncio.get_running_loop().connect_read_pipe(lambda: asyncio.StreamReaderProtocol(stream), sys.stdin)
    send(0, b"")
    while True:
        key, size = header.unpack(await stream.readexactly(header.size))
        if not size:
            writer = clients.pop(key, None)
            if writer:
                writer.close()
            continue
        data = await stream.readexactly(size)
        try:
            if key not in clients:
                reader, writer = await asyncio.open_connection("127.0.0.1", port)
                clients[key] = writer
                task = asyncio.create_task(receive(key, reader, writer))
                tasks.add(task)
                task.add_done_callback(tasks.discard)
            clients[key].write(data)
            await clients[key].drain()
        except OSError:
            send(key, b"")

async def main():
    discard = asyncio.subprocess.DEVNULL
    app = await asyncio.create_subprocess_exec(sys.executable, "-B", "app.py",
                                               stdin=discard, stdout=discard, stderr=discard)
    while app.returncode is None:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=.2):
                break
        except OSError:
            await asyncio.sleep(.1)
    if app.returncode is not None:
        return app.returncode
    try:
        relay = await asyncio.start_server(forward, socket.gethostbyname(socket.gethostname()), port)
    except OSError as exc:
        if exc.errno != errno.EADDRINUSE:
            raise
    tasks = [asyncio.create_task(app.wait()), asyncio.create_task(pipe())]
    await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)

sys.exit(asyncio.run(main()))
'''


def _options(config):
    # An empty CLI config also prevents implicit proxy credentials in the guest.
    env = {k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR", "PATH") if k in os.environ}
    env.update(TEMP=config, TMP=config, TMPDIR=config)
    return dict(env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def _docker(config, *args):
    try:
        result = subprocess.run(
            ["docker", "--config", config, *args], stdin=subprocess.DEVNULL,
            timeout=15, **_options(config),
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"Docker {args[0]} timed out") from exc
    if result.returncode:
        raise RuntimeError(f"Docker {args[0]} failed (code {result.returncode})")
    return result.stdout.decode("ascii").strip()


_FRAME = struct.Struct("!II")


def _close(client):
    try:
        client.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


class _Connection(socketserver.BaseRequestHandler):
    def handle(self):
        bridge = self.server.bridge
        if not bridge.ready:
            return
        key = next(bridge.ids)
        bridge.clients[key] = self.request
        self.request.settimeout(30)
        try:
            while data := self.request.recv(65536):
                bridge.send(key, data)
        except OSError:
            pass
        finally:
            bridge.clients.pop(key, None)
            bridge.send(key, b"")


class _Bridge:
    """The guest can reply only on connections already accepted on localhost."""
    def __init__(self, process):
        self.process = process
        self.clients = {}
        self.ids = itertools.count(1)
        self.lock = threading.Lock()
        self.started = threading.Event()
        self.ready = False

    def send(self, key, data):
        with self.lock:
            try:
                self.process.stdin.write(_FRAME.pack(key, len(data)) + data)
                self.process.stdin.flush()
            except (OSError, ValueError):
                pass

    def receive(self):
        source = self.process.stdout
        try:
            self.ready = source.read(_FRAME.size) == _FRAME.pack(0, 0)
            self.started.set()
            while self.ready:
                head = source.read(_FRAME.size)
                if len(head) != _FRAME.size:
                    break
                key, size = _FRAME.unpack(head)
                if size > 65536:
                    break
                data = source.read(size)
                if len(data) != size:
                    break
                client = self.clients.get(key)
                if client:
                    try:
                        if data:
                            client.sendall(data)
                        else:
                            _close(client)
                    except OSError:
                        _close(client)
        except (OSError, ValueError):
            pass
        finally:
            self.ready = False
            self.started.set()
            for client in list(self.clients.values()):
                _close(client)


@contextmanager
def _endpoint(config, container, port, stop):
    cmd = ["docker", "--config", config, "start", "-ai", container]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, **_options(config)) as process:
        bridge = _Bridge(process)
        listener = threading.Thread(target=bridge.receive, daemon=True)
        listener.start()
        try:
            for _ in range(100):
                if stop.exists():
                    raise InterruptedError
                if bridge.started.wait(.15):
                    break
            if not bridge.ready:
                raise RuntimeError("Container app did not start on PORT")
            address = ("127.0.0.1", port)
            try:
                proxy = socketserver.ThreadingTCPServer(address, _Connection)
            except OSError:
                if f"127.0.0.1:{port}" not in _docker(config, "port", container, f"{port}/tcp").splitlines():
                    raise RuntimeError("Preview port unavailable")
                with socket.create_connection(address, timeout=2):
                    pass
                yield
                return
            with proxy:
                proxy.daemon_threads = True
                proxy.bridge = bridge
                thread = threading.Thread(target=proxy.serve_forever, args=(0.05,), daemon=True)
                thread.start()
                try:
                    yield
                finally:
                    proxy.shutdown()
                    thread.join()
        finally:
            if process.poll() is None:
                process.terminate()
            listener.join(timeout=1)


@contextmanager
def serve(work, port, stop):
    if stop.exists():
        raise InterruptedError
    with tempfile.TemporaryDirectory(prefix="preview-cli-", dir=work.parent) as config:
        if _docker(config, "network", "inspect", "--format", "{{.Internal}}", NETWORK) != "true":
            raise RuntimeError("Preview network must be internal")
        user = f"{os.getuid()}:{os.getgid()}" if hasattr(os, "getuid") and os.getuid() else "65534:65534"
        container = _docker(
            config, "create", "--interactive", "--pull=never", "--init", "--network", NETWORK,
            "--publish", f"127.0.0.1:{port}:{port}", "--workdir", "/app",
            "--mount", f"type=bind,src={work.resolve()},dst=/app",
            "--user", user, "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
            "--cpus=1", "--memory=384m", "--memory-swap=384m", "--pids-limit=64",
            "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=32m,mode=1777", "--log-driver=none",
            "--env", f"PORT={port}", "--env", "DB_PATH=/app/preview.db",
            IMAGE, "python", "-I", "-B", "-c", _RELAY,
        )
        if not re.fullmatch(r"[0-9a-f]{64}", container):
            raise RuntimeError("Docker returned an invalid container ID")
        try:
            with _endpoint(config, container, port, stop):
                if stop.exists():
                    raise InterruptedError
                yield f"http://127.0.0.1:{port}/"
        finally:
            try:
                _docker(config, "stop", "--time=1", container)
            finally:
                _docker(config, "rm", container)
