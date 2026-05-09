#!/usr/bin/env python3
"""Check X (Twitter) username availability in bulk.

Inspired by https://den.dev/blog/find-short-twitter-username/

Hits the undocumented endpoint
    https://api.x.com/i/users/username_available.json?username=<name>

Response shape (when reachable):
    {"valid": true,  "desc": "..."}   -> available
    {"valid": false, "desc": "..."}   -> taken / invalid

Usage:
    python check.py candidates.txt
    python check.py candidates.txt --out results.json
    python check.py candidates.txt --delay 2.0
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from urllib.parse import quote

import urllib.request
import urllib.error

# Public web bearer used by the X.com signup flow. Not a secret -- shipped in
# the web client. Subject to change on X's side.
BEARER = (
    "AAAAAAAAAAAAAAAAAAAAANRILgAAAAAAnNwIzUejRCOuH5E6I8xnZz4puTs"
    "%3DbjaTXUe7bmsSpBKaibRqq3cHFsl0r9I3p4o3mJ8zFqK3KQwiV7"
)

ENDPOINTS = [
    "https://api.x.com/i/users/username_available.json?username={u}",
    "https://api.twitter.com/i/users/username_available.json?username={u}",
    "https://twitter.com/i/api/i/users/username_available.json?username={u}",
]


def _get_guest_token() -> str | None:
    req = urllib.request.Request(
        "https://api.x.com/1.1/guest/activate.json",
        method="POST",
        headers={
            "Authorization": f"Bearer {BEARER}",
            "User-Agent": "Mozilla/5.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read()).get("guest_token")
    except Exception:
        return None


def _check_via_api(name: str, guest_token: str | None) -> dict | None:
    headers = {
        "Authorization": f"Bearer {BEARER}",
        "User-Agent": "Mozilla/5.0 (X-username-checker)",
        "Accept": "application/json",
    }
    if guest_token:
        headers["x-guest-token"] = guest_token

    for tmpl in ENDPOINTS:
        url = tmpl.format(u=quote(name))
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            try:
                body = json.loads(e.read())
                if "valid" in body:
                    return body
            except Exception:
                pass
            continue
        except Exception:
            continue
    return None


def _check_via_profile(name: str) -> dict | None:
    """Fallback: hit the public profile page. 200 = exists (taken),
    404 = available. Works without auth but is slower and less precise.
    """
    url = f"https://x.com/{quote(name)}"
    req = urllib.request.Request(
        url,
        method="HEAD",
        headers={"User-Agent": "Mozilla/5.0"},
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            if r.status == 200:
                return {"valid": False, "desc": "profile exists"}
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return {"valid": True, "desc": "no profile (likely available)"}
        return {"valid": None, "desc": f"HTTP {e.code}"}
    except Exception as e:
        return {"valid": None, "desc": str(e)}
    return None


def check_username(name: str, guest_token: str | None) -> dict:
    res = _check_via_api(name, guest_token)
    if res is not None and "valid" in res:
        return {"username": name, "via": "api", **res}
    res = _check_via_profile(name)
    if res is not None:
        return {"username": name, "via": "profile", **res}
    return {"username": name, "via": "none", "valid": None,
            "desc": "all methods failed (sandbox / network / auth)"}


def load_candidates(path: Path) -> list[str]:
    out = []
    for line in path.read_text().splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        out.append(s)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("candidates", type=Path, help="file with one handle per line")
    ap.add_argument("--out", type=Path, default=Path("results.json"))
    ap.add_argument("--delay", type=float, default=1.8,
                    help="seconds between requests (~500/15min ≈ 1.8s)")
    args = ap.parse_args()

    names = load_candidates(args.candidates)
    if not names:
        print("no candidates", file=sys.stderr)
        return 1

    guest = _get_guest_token()
    print(f"guest_token: {'ok' if guest else 'unavailable'}", file=sys.stderr)
    print(f"checking {len(names)} candidates...", file=sys.stderr)

    results: list[dict] = []
    available: list[str] = []
    for i, name in enumerate(names, 1):
        res = check_username(name, guest)
        results.append(res)
        valid = res.get("valid")
        desc = res.get("desc", res.get("error", ""))
        via = res.get("via", "?")
        marker = "AVAILABLE" if valid is True else ("taken/invalid" if valid is False else "?")
        print(f"[{i}/{len(names)}] @{name:<16} {marker:<14} ({via}) {desc}")
        if valid is True:
            available.append(name)
        if i < len(names):
            time.sleep(args.delay)

    args.out.write_text(json.dumps(results, indent=2))
    print(f"\nwrote {args.out}")
    print(f"\n{len(available)} available:")
    for n in available:
        print(f"  @{n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
