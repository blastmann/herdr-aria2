"""Integration tests. Only use a temporary loopback daemon."""

# Use an isolated namespace so the bridge never reads the production host file.
import base64
import hashlib
import http.server
import json
import os
import runpy
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import closing
from pathlib import Path

bridge = runpy.run_path(str(Path(__file__).parent / "mod" / "manage.py"))
manage = bridge["manage"]
recycle = bridge["recycle"]
Refused = bridge["Refused"]
call = bridge["call"]
state = manage.__globals__


def free():
    with closing(socket.socket()) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == "/bad" and not getattr(self.server, "retry", False):
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Length", "3")
        self.end_headers()
        self.wfile.write(b"abc")


def wait(gid, status):
    for _ in range(120):
        t = call("tellStatus", gid)
        if t["status"] == status:
            return t
        time.sleep(0.05)
    raise AssertionError((status, t["status"]))


with tempfile.TemporaryDirectory(prefix="herdr-isolated-") as temp:
    root = Path(temp)

    def downloads():
        return root

    secret = secrets.token_hex(16)
    port = free()
    state.update(
        secret=secret,
        port=port,
        downloads=downloads,
        container_dir=Path("/downloads"),
        host={},
    )
    try:
        manage("link", "http://127.0.0.1/")
        raise AssertionError()
    except Refused:
        pass
    state["host"].update(allowWrites=True, allowTrash=True)
    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:" + str(server.server_port)
    config = root / "aria.conf"
    config.write_text("rpc-secret=" + secret + "\n")
    daemon = subprocess.Popen(
        [
            "aria2c",
            "--conf-path=" + str(config),
            "--enable-rpc",
            "--rpc-listen-all=false",
            "--rpc-listen-port=" + str(port),
            "--dir=" + temp,
            "--enable-dht=false",
            "--enable-dht6=false",
            "--disable-ipv6=true",
            "--bt-enable-lpd=false",
            "--enable-peer-exchange=false",
            "--max-tries=1",
            "--no-proxy=127.0.0.1",
            "--listen-port=" + str(free()),
            "--seed-time=0",
            "--stop-with-process=" + str(os.getpid()),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        cwd=temp,
    )
    try:
        for _ in range(80):
            try:
                call("getVersion")
                break
            except OSError:
                time.sleep(0.06)
        assert daemon.poll() is None
        hostfile = root / ".config" / "herdr-aria2" / "host.json"
        hostfile.parent.mkdir(parents=True)
        hostfile.write_text(json.dumps({"aria2Config": str(config), "port": port}))

        def request(op, arg):
            raw = subprocess.check_output(
                [
                    sys.executable,
                    str(Path(__file__).resolve().parent / "mod" / "manage.py"),
                    json.dumps([op, arg]),
                ],
                env={**os.environ, "HOME": temp},
            )
            assert secret.encode() not in raw
            return json.loads(raw)

        assert not request("snapshot", None)["result"]["writable"]
        assert "error" in request("link", base + "/blocked")
        print("PASS host config, read-only default and credential redaction")
        assert manage("snapshot", None)["rows"][4]["version"]
        for uri in ["file:///etc/passwd", "magnet:?xt=bad"]:
            try:
                manage("link", uri)
                raise AssertionError()
            except Refused:
                pass
        ids = [manage("link", base + "/" + s) for s in ["one", "two", "bad"]]
        wait(ids[0], "complete")
        wait(ids[1], "complete")
        wait(ids[2], "error")
        assert "1/2" in manage("clear", [ids[0], ids[2]])
        assert (root / "one").read_bytes() == b"abc"
        print("PASS HTTP batch, validation, selective clear")
        server.retry = True
        manage("retry", [ids[2], "error"])
        for _ in range(70):
            if (root / "bad").exists() and (root / "bad").read_bytes() == b"abc":
                break
            time.sleep(0.05)
        assert (root / "bad").read_bytes() == b"abc"
        print("PASS failed HTTP retry")
        manage("remove", [ids[1], "complete"])
        assert (root / "two").exists()
        magnet = manage("link", "magnet:?xt=urn:btih:" + secrets.token_hex(20))
        wait(magnet, "active")
        call("pause", magnet)
        wait(magnet, "paused")
        call("unpause", magnet)
        wait(magnet, "active")
        manage("remove", [magnet, "active"])
        print("PASS magnet, pause/resume, remove, preserve files")
        data = (
            b"d4:infod6:lengthi3e4:name4:test12:piece lengthi16384e6:pieces20:"
            + hashlib.sha1(b"abc").digest()
            + b"ee"
        )
        torrent = manage("torrent", base64.b64encode(data).decode())
        wait(torrent, "active")
        manage("remove", [torrent, "active"])
        print("PASS torrent upload")
        # Map the temporary directory to a synthetic container mount.
        original = call

        def call(method, *args):
            r = original(method, *args)
            for t in r if isinstance(r, list) else [r]:
                if isinstance(t, dict):
                    for f in t.get("files", []):
                        f["path"] = f["path"].replace(temp, "/downloads")
            return r

        state["call"] = call
        gid = manage("link", base + "/recycle")
        wait(gid, "complete")
        try:
            manage("trash", [gid, "active"])
            raise AssertionError()
        except Refused:
            pass
        folder = manage("trash", [gid, "complete"]).split()[-1]
        assert (
            not (root / "recycle").exists()
            and (root / folder / "recycle").read_bytes() == b"abc"
        )
        for path in ["/etc/passwd", "/downloads/../one", "/downloads/symlink"]:
            if path.endswith("symlink"):
                (root / "symlink").symlink_to(root / "one")
            try:
                recycle(
                    {"gid": "0" * 16, "files": [{"path": path}], "status": "complete"}
                )
                raise AssertionError()
            except Refused:
                pass
        print("PASS quarantine, stale selection, traversal and symlink safeguards")
    finally:
        daemon.terminate()
        daemon.wait(timeout=15)
        server.shutdown()
