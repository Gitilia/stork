"""Seed starter first names into a local or remote Stork instance.

Usage:
  # against local make run (cookies via invite):
  STORK_URL=http://127.0.0.1:8094 STORK_INVITE=local-dev-invite \\
    .venv/bin/python scripts/seed_names.py

  # against prod after deploy:
  STORK_URL=https://stork.levkin.ca STORK_INVITE="$(ssh root@10.0.10.45 grep STORK_INVITE_TOKEN /opt/stork/.env | cut -d= -f2-)" \\
    .venv/bin/python scripts/seed_names.py
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
SEED = ROOT / "data" / "seed-names.example.json"


def main() -> int:
    base = os.environ.get("STORK_URL", "http://127.0.0.1:8094").rstrip("/")
    invite = os.environ.get("STORK_INVITE", "").strip()
    display = os.environ.get("STORK_DISPLAY_NAME", "Ilia").strip() or "Ilia"
    if not invite:
        print("Set STORK_INVITE", file=sys.stderr)
        return 1
    names = json.loads(SEED.read_text())["names"]
    with httpx.Client(base_url=base, timeout=30.0) as client:
        session = client.post("/api/session", json={"invite": invite, "display_name": display})
        session.raise_for_status()
        for item in names:
            res = client.post("/api/names", json=item)
            if res.status_code == 400 and "already exists" in res.text:
                print(f"skip {item['spelling']} (exists)")
                continue
            res.raise_for_status()
            print(f"added {item['kind']}: {item['spelling']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
