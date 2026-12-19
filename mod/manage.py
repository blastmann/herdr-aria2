"""Server-side bridge. The RPC token stays on the aria2 host."""

import base64
import fcntl
import hashlib
import http.client
import json
import os
import re
import stat
import sys
import time
from contextlib import contextmanager
from datetime import datetime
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


BIN = re.compile(r"\.herdr-trash-([a-f0-9]{16})-([0-9]{19})")
DIRECTORY = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
WEEK = 7 * 86400


@contextmanager
def folder(parent, name):
    fd = os.open(name, DIRECTORY, dir_fd=parent)
    try:
        yield fd
    finally:
        os.close(fd)


def signature(value):
    return (value.st_dev, value.st_ino, value.st_size, value.st_ctime_ns)


def walk_bin(fd, device, prefix=()):
    require(len(prefix) < 64, "Folder too deep")
    for name in sorted(os.listdir(fd)):
        path = prefix + (name,)
        st = os.stat(name, dir_fd=fd, follow_symlinks=False)
        require(st.st_dev == device, "Nested mount")
        if stat.S_ISDIR(st.st_mode):
            with folder(fd, name) as child:
                yield from walk_bin(child, device, path)
            yield path, True, signature(st)
        else:
            require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1, "Unsafe item")
            yield path, False, signature(st)


def inspect_bin(root, key):
    match = BIN.fullmatch(key)
    require(match, "Not a recycle folder")
    stamp = int(match[2]) / 1e9
    with folder(root, key) as fd:
        st = os.fstat(fd)
        require(st.st_uid == os.geteuid() and not st.st_mode & 0o077, "Not private")
        require(st.st_dev == os.fstat(root).st_dev, "Unexpected mount")
        tree = list(walk_bin(fd, st.st_dev))
    version = hashlib.sha256(repr((key, signature(st), tree)).encode()).hexdigest()
    files = [("/".join(path), info[2]) for path, is_dir, info in tree if not is_dir]
    latest = max([stamp, st.st_ctime] + [info[3] / 1e9 for _, _, info in tree])
    return dict(
        key=key,
        version=version,
        date=datetime.fromtimestamp(stamp).strftime("%Y-%m-%d %H:%M"),
        size=sum(n for _, n in files),
        count=len(files),
        files=[p for p, _ in files],
        eligible=latest <= time.time() - WEEK,
    ), tree


def inventory(root):
    items, skipped = [], 0
    for key in os.listdir(root):
        if not BIN.fullmatch(key):
            continue
        try:
            item, _ = inspect_bin(root, key)
            items.append(item)
        except (Refused, OSError):
            skipped += 1
    items.sort(key=lambda item: item["key"][-19:], reverse=True)
    return items, skipped


@contextmanager
def parent_fd(base, path, create=False):
    fd = os.dup(base)
    try:
        for name in path[:-1]:
            if create:
                try:
                    os.mkdir(name, 0o755, dir_fd=fd)
                except FileExistsError:
                    pass
            child = os.open(name, DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def transfer(root, item, tree, restore):
    key = item["key"]
    with folder(root, key) as src:
        if restore:
            # Link the entire set before unlinking any original. Never replace a destination.
            linked = []
            try:
                for path, is_dir, info in tree:
                    if is_dir:
                        continue
                    require(not path[0].startswith("."), "Invalid restore path")
                    with parent_fd(src, path) as a, parent_fd(root, path, True) as b:
                        require(
                            signature(
                                os.stat(path[-1], dir_fd=a, follow_symlinks=False)
                            )
                            == info,
                            "File changed",
                        )
                        os.link(
                            path[-1],
                            path[-1],
                            src_dir_fd=a,
                            dst_dir_fd=b,
                            follow_symlinks=False,
                        )
                        linked.append((path, info))
            except Exception:
                for path, info in reversed(linked):
                    with parent_fd(root, path) as b:
                        if (
                            signature(
                                os.stat(path[-1], dir_fd=b, follow_symlinks=False)
                            )[:2]
                            == info[:2]
                        ):
                            os.unlink(path[-1], dir_fd=b)
                raise
        for path, is_dir, info in tree:
            with parent_fd(src, path) as fd:
                current = signature(os.stat(path[-1], dir_fd=fd, follow_symlinks=False))
                require(
                    current[:2] == info[:2] and (is_dir or restore or current == info),
                    "File changed",
                )
                if is_dir:
                    os.rmdir(path[-1], dir_fd=fd)
                else:
                    os.unlink(path[-1], dir_fd=fd)
    os.rmdir(key, dir_fd=root)


def bin_operation(action, arg):
    with folder(None, downloads()) as root:
        fcntl.flock(root, fcntl.LOCK_EX | fcntl.LOCK_NB)
        items, skipped = inventory(root)
        snapshot = hashlib.sha256(
            "".join(i["version"] for i in items).encode()
        ).hexdigest()
        if action == "bin-list":
            return dict(items=items, skipped=skipped, snapshot=snapshot)
        if action == "bin-empty":
            require(snapshot == arg, "Contents changed - review again")
            targets = items
        elif action == "bin-expire":
            targets = [i for i in items if i["eligible"]]
        else:
            require(action in ("bin-restore", "bin-delete"), "Unknown operation")
            targets = [i for i in items if i["version"] == arg]
            require(len(targets) == 1, "Item changed - refresh")
        for old in targets:
            item, tree = inspect_bin(root, old["key"])
            require(item["version"] == old["version"], "Item changed - refresh")
            transfer(root, item, tree, action == "bin-restore")
        return len(targets)


def bin_scope():
    # Expiry opt-in belongs to a single host account and configured download tree.
    path = host.get("downloadRoot")
    if not path or host.get("allowTrash") is not True:
        return None
    try:
        root = downloads()
        st = root.stat()
        return hashlib.sha256(
            repr((str(root), st.st_dev, st.st_ino, os.geteuid())).encode()
        ).hexdigest()
    except (OSError, Refused):
        return None


def manage(action, arg):
    if action == "snapshot":
        return snapshot()
    require(host.get("allowWrites") is True, "Writes disabled on host")
    if action.startswith("bin-"):
        scope = bin_scope()
        require(
            scope and isinstance(arg, dict) and scope == arg.get("scope"),
            "Bin disabled or directory changed",
        )
        return bin_operation(action, arg.get("value"))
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
        trash=bin_scope(),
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
