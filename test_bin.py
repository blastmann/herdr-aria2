import tempfile
from pathlib import Path
from unittest.mock import patch

from mod import manage as api


def run(action, arg=None):
    return api.manage("bin-" + action, {"value": arg, "scope": api.bin_scope()})


def snapshot():
    return run("list")["snapshot"]


def items():
    return run("list")["items"]


def put(t):
    p = root / (".herdr-trash-0123456789abcdef-" + str(t))
    p.mkdir(mode=0o700)
    (p / "sub").mkdir()
    (p / "sub" / "a").write_bytes(b"one")
    (p / "sub" / "b").write_bytes(b"two")
    return p


def refused(action, arg):
    try:
        run(action, arg)
    except (api.Refused, FileExistsError, OSError):
        return
    raise AssertionError(action)


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    api.downloads = lambda: root
    api.host = {"downloadRoot": tmp, "allowWrites": False, "allowTrash": True}
    refused("list", None)
    api.host.update(allowWrites=True, allowTrash=False)
    refused("expire", None)
    api.host.update(allowTrash=True)
    try:
        api.manage("bin-expire", {"scope": "stale"})
        raise AssertionError()
    except api.Refused:
        pass
    print("PASS write, trash and directory scope gates")
    now = api.time.time_ns()
    first = put(now)
    entry = items()[0]
    assert entry["count"] == 2 and entry["size"] == 6
    (root / "sub").mkdir()
    (root / "sub" / "b").write_bytes(b"conflict")
    refused("restore", entry["version"])
    assert not (root / "sub" / "a").exists() and (first / "sub" / "a").exists()
    assert (root / "sub" / "b").read_bytes() == b"conflict"
    (root / "sub" / "b").rename(root / "retained")
    assert run("restore", items()[0]["version"]) == 1
    assert (root / "sub" / "b").read_bytes() == b"two" and not first.exists()
    print("PASS list, sizes, conflict rollback, restore")
    second = put(now + 1)
    before = snapshot()
    third = put(now + 2)
    refused("empty", before)
    assert third.exists() and second.exists()
    assert (
        run("delete", items()[0]["version"]) == 1
        and second.exists()
        and not third.exists()
    )
    bad = put(now + 3)
    (bad / "unsafe").symlink_to(root / "retained")
    (root / (".herdr-trash-" + "f" * 16 + "-" + str(now + 4))).symlink_to(root)
    assert run("list")["skipped"] == 2
    assert run("empty", snapshot()) == 1 and not second.exists() and bad.exists()
    assert (root / "retained").read_bytes() == b"conflict"
    print("PASS stale confirmation, single delete, empty, symlink rejection")
    old = put(now - 9 * 86400 * 10**9)
    assert run("expire") == 0
    with patch.object(api.time, "time", return_value=now / 1e9 + 8 * 86400):
        assert run("expire") == 1 and not old.exists() and bad.exists()
    print("PASS 7-day expiry and recently changed item protection")
