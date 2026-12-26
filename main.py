"""Offline sandbox entrypoint for predicted-stocks-week-01 (Python 3.13, stdlib only).

Copies PREDICTED.json from the repository root to /output/PREDICTED.json with
byte-identical determinism and zero network/secret access.
"""

from __future__ import annotations

from pathlib import Path
import shutil
import sys


def main() -> int:
    src = Path(__file__).resolve().parent / "PREDICTED.json"
    out_dir = Path("/output")
    if not src.is_file():
        print(f"Missing {src}", file=sys.stderr)
        return 1
    out_dir.mkdir(parents=True, exist_ok=True)
    dst = out_dir / "PREDICTED.json"
    shutil.copyfile(src, dst)
    print(f"Copied {src.name} ({dst.stat().st_size} bytes) to {dst}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
