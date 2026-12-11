"""Capture real offline command output as a 25-second asciinema presentation."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "docs/demo.cast")
    args = parser.parse_args()
    commands = [
        ("extsearch doctor", [sys.executable, "-m", "extsearch.cli", "doctor"]),
        ("python examples/demo.py", [sys.executable, str(ROOT / "examples/demo.py")]),
    ]
    events = []
    for start, (label, command) in zip((1, 9), commands, strict=True):
        result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True,
                                timeout=15, check=True)
        events.extend([
            [start, "o", f"$ {label}\r\n"],
            [start + 1, "o", result.stdout.replace("\n", "\r\n") + "\r\n"],
        ])
    header = {"version": 2, "width": 110, "height": 32,
              "title": "extsearch — offline diagnostics and synthetic partial-result demo",
              "env": {"TERM": "xterm-256color"}}
    events.append([25, "o", "Offline demo finished. Prices above are synthetic, not live quotes.\r\n"])
    with args.output.open("x", encoding="utf-8") as output:
        for value in (header, *events):
            output.write(json.dumps(value, ensure_ascii=False) + "\n")
    print(f"Saved {args.output}; presentation timing is not a latency benchmark.")


if __name__ == "__main__":
    main()
