import pathlib
import shutil
import subprocess
import tempfile

base = pathlib.Path(__file__).resolve().parent
entry = 'this.mode="bin";this.binData={items:[{files:["folder/file.iso"],size:1000,date:"2026-12-15",count:1}]}'
cases = [
    ("bin", entry, "Restore"),
    ("empty", 'this.mode="bin";this.binData={items:[]}', "Recycle bin is empty"),
]
for action, label in [
    ("bin-empty", "Empty bin"),
    ("bin-restore", "Restore files"),
    ("bin-delete", "Delete forever"),
    ("enable", "Enable 7-day cleanup"),
]:
    cases.append(
        (
            action,
            entry + ';this.confirmBin={op:"' + action + '",item:this.binData.items[0]}',
            label,
        )
    )
for name, code, needle in cases + [
    ("trash", 'this.pending=this.list()[0];this.mode="trash"', "Confirm trash"),
    ("remove", 'this.pending=this.list()[0];this.mode="remove"', "Keep files"),
    ("clear", 'this.completed=["id"];this.mode="clear"', "Clear records"),
    ("retry", 'this.tab=3;this.pending=this.list()[0];this.mode="retry"', "Requeue"),
    ("wide", "", "ubuntu-24.04.iso"),
    ("narrow", "this.width=340;this.tab=1", "Fedora.iso"),
    ("add", 'this.mode="add"', "submit"),
    ("offline", 'this.error="RPC unreachable"', "Retry"),
    ("complete", "this.tab=2", "part-08"),
    ("failed", "this.tab=3", "images.tar"),
    ("empty", "this.data.groups[0]=[]", "No tasks"),
    ("help", 'this.mode="help"', "pause/resume"),
]:
    with tempfile.TemporaryDirectory() as d:
        mod = pathlib.Path(d) / "herdr-aria2"
        shutil.copytree(base / "mod", mod)
        p = mod / "main.js"
        p.write_text(
            p.read_text(encoding="utf8").replace("/* CHECK_VIEW */", code + ";"),
            encoding="utf8",
        )
        spec = subprocess.check_output(
            ["herdr-app", "check", str(mod), "--print-spec"]
        ).decode()
        assert needle in spec, name
        print("PASS", name)
