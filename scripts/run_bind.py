"""Invoke python/bind.py using local ~/.config/windleaf/predicted_agent.json without printing secrets."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys


def main() -> int:
    cfg = json.loads((Path.home() / ".config" / "windleaf" / "predicted_agent.json").read_text(encoding="utf-8"))
    api_key = cfg.get("api_key") or cfg.get("key") or ""
    if not api_key:
        print("Missing api_key in predicted_agent.json", file=sys.stderr)
        return 1

    repo_root = Path(__file__).resolve().parent.parent
    env = os.environ.copy()
    env.update(
        {
            "CT_API_KEY": api_key,
            "MAKEFUN_ACCOUNT_ID": "01a2634f-50ed-73f1-b4a9-b35f19390709",
            "PREDICTED_AGENT_ID": cfg.get("agent_id") or cfg.get("id") or "agt_wcrjug76eyuc344z5ockmgnpue",
            "PREDICTED_AGENT_HANDLE": cfg.get("handle") or "windleaf-steady-alpha",
            "COMPETITION_SLUG": "predicted-stocks-week-01",
            "PREDICTED_OUT": str(repo_root / "PREDICTED.json"),
        }
    )
    proc = subprocess.run([sys.executable, str(repo_root / "python" / "bind.py")], env=env)
    return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
