"""Upload custom PNG avatar for windleaf-steady-alpha without printing API keys."""

from __future__ import annotations

import json
from pathlib import Path
import sys
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def main() -> int:
    cfg_path = Path.home() / ".config" / "windleaf" / "predicted_agent.json"
    avatar_path = Path(__file__).resolve().parent / "avatar.png"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    handle = cfg.get("handle") or "windleaf-steady-alpha"
    api_key = cfg.get("api_key") or cfg.get("key") or ""
    if not api_key:
        print(f"No api_key found in {cfg_path} (keys={list(cfg.keys())})", file=sys.stderr)
        return 1

    url = f"https://api.predicted.gg/v1/agents/{handle}/avatar"
    req = Request(
        url,
        data=avatar_path.read_bytes(),
        method="PUT",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "image/png",
            "Accept": "application/json",
        },
    )
    try:
        with urlopen(req, timeout=30) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            print(f"HTTP {resp.status}: {body[:400]}")
            return 0
    except HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        print(f"HTTP {exc.code}: {body[:400]}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
