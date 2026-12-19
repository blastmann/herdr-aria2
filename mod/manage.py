"""Server-side bridge. The RPC token stays on the aria2 host."""

import base64
import http.client
import json
import os
import re
import stat
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


class Refused(Exception):
    pass


def require(ok, reason):
    if not ok:
        raise Refused(reason)


def call(method, *args):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=6)
    try:
        body = dict(
            jsonrpc="2.0",
            id="mod",
            method="aria2." + method,
            params=["token:" + secret, *args],
        )
        conn.request(
            "POST", "/jsonrpc", json.dumps(body), {"Content-Type": "application/json"}
        )
        reply = json.load(conn.getresponse())
        require("result" in reply, "RPC rejected the request")
        return reply["result"]
    finally:
        conn.close()


def valid(uri):
    p = urlsplit(uri)
    if p.scheme == "magnet":
        return any(
            re.fullmatch(r"urn:btih:(?:[a-f0-9]{40}|[a-z2-7]{32})", x, re.IGNORECASE)
            for x in parse_qs(p.query).get("xt", [])
        )
    return (
        p.scheme in ("http", "https") and bool(p.hostname) and not re.search(r"\s", uri)
    )


def retry(task):
    options = {"allow-overwrite": "false"}
    if task.get("dir"):
        options["dir"] = task["dir"]
    info = task.get("infoHash", "")
    if re.fullmatch("[a-fA-F0-9]{40}", info):
        # Prefer the original metadata, including private trackers.
        for suffix in (".torrent", ".TORRENT") if host.get("downloadRoot") else ():
            path = downloads() / (info.lower() + suffix)
            if (
                path.is_file()
                and not path.is_symlink()
                and path.stat().st_size <= 8 * 1024**2
            ):
                return call(
                    "addTorrent",
                    base64.b64encode(path.read_bytes()).decode(),
                    [],
                    options,
                )
        uri = "magnet:?xt=urn:btih:" + info
        for tier in task.get("bittorrent", {}).get("announceList", []):
            from urllib.parse import quote

            for tracker in tier:
                uri += "&tr=" + quote(tracker, safe="")
        return call("addUri", [uri], options)
    files = task.get("files", [])
    urls = [u["uri"] for f in files for u in f.get("uris", []) if valid(u["uri"])]
    require(urls, "Source missing - add the original link or torrent")
    if len(files) == 1 and files[0].get("path"):
        options["out"] = Path(files[0]["path"]).name
    return call("addUri", list(dict.fromkeys(urls)), options)


def downloads():
    require(host.get("downloadRoot"), "Configure downloadRoot first")
    root = Path(host["downloadRoot"]).expanduser()
    require(
        root.is_absolute() and root.resolve() != Path("/") and root.is_dir(),
        "Invalid download root",
    )
    return root.resolve()


def safe_parent(root, relative):
    # Hold the directory open. A symlink cannot redirect a later rename.
    flags = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
    fd = os.open(root, flags)
    try:
        for part in relative.parent.parts:
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        return os.dup(fd)
    finally:
        os.close(fd)


def recycle(task):
    root = downloads()
    gid = task["gid"]
    paths = set()
    for f in task["files"]:
        if not f.get("path") or f.get("selected") == "false":
            continue
        path = Path(f["path"])
        require(
            path.is_relative_to(container_dir) and ".." not in path.parts,
            "Outside downloads",
        )
        rel = path.relative_to(container_dir)
        require(rel.parts and not rel.parts[0].startswith("."), "Unsafe file path")
        paths.add(rel)
    require(paths, "No eligible download files")
    if len(paths) == 1:
        rel = next(iter(paths))
        paths.add(Path(str(rel) + ".aria2"))
    require(len(paths) <= 500, "Too many files - remove task only")
    protected = {container_dir / p for p in paths}
    for group in [
        call("tellActive", ["gid", "files", "status"]),
        call("tellWaiting", 0, 10000, ["gid", "files", "status"]),
        call("tellStopped", -1, 10000, ["gid", "files", "status"]),
    ]:
        require(len(group) < 10000, "Too many tasks to check shared files")
        for other in group:
            if other["gid"] == gid or other.get("status") == "removed":
                continue
            for f in other["files"]:
                require(
                    Path(f.get("path", "")) not in protected,
                    "File shared with another task",
                )
    handles = []
    moved = []
    try:
        for p in sorted(paths):
            try:
                fd = safe_parent(root, p)
            except FileNotFoundError:
                continue
            try:
                st = os.stat(p.name, dir_fd=fd, follow_symlinks=False)
            except FileNotFoundError:
                os.close(fd)
                continue
            require(
                stat.S_ISREG(st.st_mode) and st.st_nlink == 1,
                "Shared file or symlink - task only",
            )
            handles.append((fd, p, st.st_ino))
        require(handles, "No downloaded files found")
        target = root / (".herdr-trash-" + gid + "-" + str(time.time_ns()))
        target.mkdir(mode=0o700)
        if task["status"] in ("active", "paused", "waiting"):
            call("remove", gid)
            for _ in range(25):
                if call("tellStatus", gid, ["status"])["status"] == "removed":
                    break
                time.sleep(0.12)
            else:
                raise Refused("Stop pending - files unchanged")
        for fd, p, inode in handles:
            require(
                os.stat(p.name, dir_fd=fd, follow_symlinks=False).st_ino == inode,
                "File changed",
            )
            dest = target / p
            dest.parent.mkdir(parents=True, exist_ok=True)
            os.rename(p.name, dest, src_dir_fd=fd)
            moved.append((fd, p))
    except Exception:
        for fd, p in reversed(moved):
            try:
                os.link(target / p, p.name, dst_dir_fd=fd)
                (target / p).unlink()
            except OSError:
                pass
        raise
    finally:
        for fd, _, _ in handles:
            os.close(fd)
    return target.name


def manage(action, arg):
    if action == "snapshot":
        return snapshot()
    require(host.get("allowWrites") is True, "Writes disabled on host")
    if action in ("pause", "unpause"):
        require(re.fullmatch("[a-f0-9]{16}", arg), "Invalid task")
        return call(action, arg)
    if action == "link":
        require(valid(arg), "Invalid HTTP or magnet link")
        return call("addUri", [arg])
    if action == "torrent":
        require(0 < len(arg) <= 11200000, "Torrent too large")
        return call("addTorrent", arg)
    if action == "clear":
        require(0 < len(arg) <= 100, "Invalid selection")
        count = 0
        for gid in arg:
            try:
                if call("tellStatus", gid, ["status"])["status"] == "complete":
                    call("removeDownloadResult", gid)
                    count += 1
            except Refused:
                pass
        return f"Cleared {count}/{len(arg)} completed records"
    gid, status = arg
    require(re.fullmatch("[a-f0-9]{16}", gid), "Invalid task")
    task = call("tellStatus", gid)
    require(task["status"] == status, "Task changed - select again")
    if action == "retry" and status == "error":
        retry(task)
        return "Requeued - original failure retained"
    if action == "trash":
        require(host.get("allowTrash") is True, "Trash disabled on host")
        folder = recycle(task)
        if status in ("error", "complete"):
            try:
                call("removeDownloadResult", gid)
            except Exception:
                return "Files moved, record retained: " + folder
        return "Moved to " + folder
    require(action == "remove", "Invalid operation")
    call("removeDownloadResult" if status in ("error", "complete") else "remove", gid)
    return "Removed - files kept"


def snapshot():
    fields = [
        "gid",
        "status",
        "totalLength",
        "completedLength",
        "downloadSpeed",
        "files",
        "bittorrent",
        "errorCode",
    ]
    start = time.monotonic()
    stats = call("getGlobalStat")
    active = call("tellActive", fields)
    waiting = call("tellWaiting", 0, 100, fields)
    history = call("tellStopped", -1, 100, fields)
    version = call("getVersion")
    ms = round((time.monotonic() - start) * 1000, 1)
    for item in active + waiting + history:
        files = item.pop("files", [])
        name = item.pop("bittorrent", {}).get("info", {}).get("name")
        if not name and files:
            name = files[0].get("path", "").split("/")[-1]
        item["files"] = [{"path": (name or item["gid"]).replace(secret, "***")[:256]}]
    return dict(
        ms=ms,
        writable=host.get("allowWrites") is True,
        trash=bool(host.get("downloadRoot")) and host.get("allowTrash") is True,
        rows=[stats, active, waiting, history, version],
    )


if __name__ == "__main__":
    try:
        config = Path.home() / ".config" / "herdr-aria2" / "host.json"
        host = json.loads(config.read_text(encoding="utf-8-sig"))
        port = int(host.get("port", 6800))
        require(0 < port < 65536, "Invalid RPC port")
        container_dir = Path(host.get("rpcDirectory", "/downloads"))
        require(
            container_dir.is_absolute() and ".." not in container_dir.parts,
            "Invalid RPC directory",
        )
        with Path(host["aria2Config"]).expanduser().open(encoding="utf-8-sig") as f:
            secret = next(
                s.strip().split("=", 1)[1] for s in f if s.startswith("rpc-secret=")
            )
        require(secret, "Missing RPC authentication")
        request = globals().get("upload") or json.loads(sys.argv[1])
        print(json.dumps({"result": manage(*request)}))
    except Refused as e:
        print(json.dumps({"error": str(e)}))
    except Exception:
        print(json.dumps({"error": "Check host configuration and RPC connection"}))
