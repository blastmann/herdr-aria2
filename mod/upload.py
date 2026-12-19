"""Send an explicitly picked torrent on stdin to a trusted SSH alias."""

import base64
import re
import subprocess
import sys
from pathlib import Path


def send(alias, path):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", alias):
        raise ValueError()
    if path.suffix.lower() != ".torrent" or not path.is_file():
        raise ValueError()
    with path.open("rb") as src:
        data = src.read(8 * 1024**2 + 1)
    if not 0 < len(data) <= 8 * 1024**2:
        raise ValueError()
    bridge = Path(__file__).with_name("manage.py").read_bytes()
    request = b"upload=['torrent','" + base64.b64encode(data) + b"']\n"
    result = subprocess.run(
        [
            "ssh",
            "-T",
            "-o",
            "BatchMode=yes",
            "-o",
            "StrictHostKeyChecking=yes",
            "-o",
            "ConnectTimeout=5",
            alias,
            "python3",
            "-",
        ],
        input=request + bridge,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=True,
        timeout=40,
    )
    sys.stdout.buffer.write(result.stdout)


if __name__ == "__main__":
    try:
        send(sys.argv[1], Path(sys.argv[2]))
    except Exception:
        print('{"error":"Check SSH alias and torrent size (8 MiB max)"}')
