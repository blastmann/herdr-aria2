"""Install the panel without changing a workspace or copying any credentials."""

import argparse
import os
import shutil
import subprocess
from pathlib import Path

files = (
    "mod.json",
    "main.js",
    "actions.js",
    "demo.js",
    "rpc.js",
    "manage.py",
    "upload.py",
)
source = Path(__file__).resolve().parent / "mod"
home = Path(os.environ.get("HERDR_APP_HOME") or Path.home() / ".config" / "herdr-app")
dest = home / "mods" / "herdr-aria2"
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument(
    "--install", action="store_true", help="Copy into a new mod directory"
)
args = parser.parse_args()
print("Target", dest)
subprocess.run(["herdr-app", "check", str(source)], check=True)
if args.install:
    if not (home / "herdr.d.ts").is_file():
        raise SystemExit("Start Herdr first or check HERDR_APP_HOME")
    if dest.exists() or dest.is_symlink():
        raise SystemExit(
            "Target exists. Back it up and move it outside mods before installing."
        )
    dest.mkdir(parents=True, exist_ok=False)
    for name in files:
        shutil.copyfile(source / name, dest / name)
    subprocess.run(["herdr-app", "check", str(dest)], check=True)
    print("Installed. Select a terminal, then open Violet Pulse from the palette.")
