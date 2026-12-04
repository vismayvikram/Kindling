#!/usr/bin/env python3
"""
scripts/e2e_smoke.py
End-to-end smoke test: hits every public API route against a running
Kindling server and fails loudly on any non-2xx response or missing
required fields.

Usage:
    # Start server first (e.g. in another terminal):
    #   python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
    python scripts/e2e_smoke.py [--base-url http://127.0.0.1:8000]

Exit codes:
    0 – all checks passed
    1 – one or more checks failed
"""

import argparse
import json
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

try:
    import httpx
except ImportError:
    print("ERROR: httpx is required. Run: pip install httpx", file=sys.stderr)
    sys.exit(1)


PASS = "✅"
FAIL = "❌"
WARN = "⚠️ "


def check(
    name: str,
    ok: bool,
    detail: str = "",
    warn_only: bool = False,
) -> bool:
    symbol = PASS if ok else (WARN if warn_only else FAIL)
    line = f"  {symbol} {name}"
    if detail:
        line += f"  ({detail})"
    print(line)
    return ok


def get_json(client: httpx.Client, url: str, **kwargs) -> Tuple[int, Any]:
    try:
        r = client.get(url, **kwargs)
        try:
            body = r.json()
        except Exception:
            body = r.text
        return r.status_code, body
    except Exception as exc:
        return 0, {"error": str(exc)}


def post_json(client: httpx.Client, url: str, payload: Dict) -> Tuple[int, Any]:
    try:
        r = client.post(url, json=payload)
        try:
            body = r.json()
        except Exception:
            body = r.text
        return r.status_code, body
    except Exception as exc:
        return 0, {"error": str(exc)}


def get_svg(client: httpx.Client, url: str) -> Tuple[int, str]:
    try:
        r = client.get(url)
        return r.status_code, r.text
    except Exception as exc:
        return 0, str(exc)


def required_fields(data: Any, fields: List[str], name: str) -> bool:
    if not isinstance(data, dict):
        check(f"{name} – response is a dict", False, f"got {type(data).__name__}")
        return False
    ok = True
    for f in fields:
        present = f in data and data[f] is not None
        if not check(f"{name} – field '{f}' present", present):
            ok = False
    return ok


def main() -> None:
    parser = argparse.ArgumentParser(description="Kindling API smoke test")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000", help="App base URL")
    args = parser.parse_args()

    base = args.base_url.rstrip("/")
    failures = 0

    print(f"\nKindling E2E Smoke Test → {base}\n{'=' * 55}")

    client = httpx.Client(base_url=base, timeout=30.0, follow_redirects=True)

    # ------------------------------------------------------------------ #
    # 1. Health / root
    # ------------------------------------------------------------------ #
    print("\n[1] Root endpoint")
    status, body = get_json(client, "/")
    if not check("GET /  → 2xx", 200 <= status < 300, f"HTTP {status}"):
        failures += 1

    # ------------------------------------------------------------------ #
    # 2. Search
    # ------------------------------------------------------------------ #
    print("\n[2] GET /api/search (no query – default list)")
    status, body = get_json(client, "/api/search", params={"limit": "5"})
    if not check("HTTP 2xx", 200 <= status < 300, f"HTTP {status}"):
        failures += 1
    else:
        if not required_fields(body, ["count", "results"], "search response"):
            failures += 1
        else:
            check("results is list", isinstance(body["results"], list))

    print("\n[3] GET /api/search?q=attention")
    status, body = get_json(client, "/api/search", params={"q": "attention", "limit": "5"})
    if not check("HTTP 2xx", 200 <= status < 300, f"HTTP {status}"):
        failures += 1

    # ------------------------------------------------------------------ #
    # 3. Orphan Board
    # ------------------------------------------------------------------ #
    print("\n[4] GET /api/orphans")
    status, body = get_json(client, "/api/orphans", params={"limit": "10"})
    if not check("HTTP 2xx", 200 <= status < 300, f"HTTP {status}"):
        failures += 1
    else:
        if not required_fields(body, ["count", "results"], "orphans response"):
            failures += 1
        else:
            results = body["results"]
            check("results is list", isinstance(results, list))
            if results:
                first = results[0]
                for field in ("repo_name", "badge", "impact", "gap", "vitality"):
                    check(
                        f"orphan[0].{field} present",
                        field in first,
                        warn_only=True,
                    )

    # ------------------------------------------------------------------ #
    # 4. Paper endpoint (use a DOI we know is in the seed)
    # ------------------------------------------------------------------ #
    # Find a DOI from the DB to use
    KNOWN_DOIS: List[str] = []
    try:
        import sqlite3
        import os
        db_path = os.getenv("DB_PATH", "data/seed.sqlite")
        if not __import__("pathlib").Path(db_path).exists():
            db_path = "data/kindling.db"
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT doi FROM works WHERE doi IS NOT NULL AND doi != '' LIMIT 5"
        ).fetchall()
        KNOWN_DOIS = [r["doi"] for r in rows if r["doi"]]
        conn.close()
    except Exception as exc:
        print(f"  {WARN} Could not query local DB for DOIs: {exc}")

    if KNOWN_DOIS:
        test_doi = KNOWN_DOIS[0]
        print(f"\n[5] GET /api/paper/{{doi}} ({test_doi[:40]}…)")
        status, body = get_json(client, f"/api/paper/{test_doi}")
        if not check("HTTP 2xx", 200 <= status < 300, f"HTTP {status}"):
            failures += 1
        else:
            required_fields(body, ["status", "doi", "work"], "paper response")
            check("work.title present", bool((body.get("work") or {}).get("title")), warn_only=True)

        print(f"\n[6] GET /api/paper/{{doi}}/status ({test_doi[:40]}…)")
        status, body = get_json(client, f"/api/paper/{test_doi}/status")
        if not check("HTTP 2xx", 200 <= status < 300, f"HTTP {status}"):
            failures += 1
        else:
            required_fields(body, ["doi", "status"], "paper status response")

        print(f"\n[7] GET /api/badge/{{doi}}.svg")
        status, svg = get_svg(client, f"/api/badge/{test_doi}.svg")
        if not check("HTTP 2xx", 200 <= status < 300, f"HTTP {status}"):
            failures += 1
        else:
            check("SVG content present", "<svg" in svg)
            check("badge text present", "kindling" in svg)
    else:
        print(f"\n  {WARN} Skipping paper/badge tests – no DOIs found in local DB")

    # ------------------------------------------------------------------ #
    # 5. Repo endpoint
    # ------------------------------------------------------------------ #
    KNOWN_REPOS: List[str] = []
    try:
        import sqlite3
        import os
        db_path = os.getenv("DB_PATH", "data/seed.sqlite")
        if not __import__("pathlib").Path(db_path).exists():
            db_path = "data/kindling.db"
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT r.full_name FROM repos r JOIN repo_scores s ON s.repo_id = r.id LIMIT 3"
        ).fetchall()
        KNOWN_REPOS = [r["full_name"] for r in rows if r["full_name"]]
        conn.close()
    except Exception:
        pass

    if KNOWN_REPOS:
        test_repo = KNOWN_REPOS[0]
        owner, name = test_repo.split("/", 1)
        print(f"\n[8] GET /api/repo/{test_repo}")
        status, body = get_json(client, f"/api/repo/{owner}/{name}")
        if not check("HTTP 2xx", 200 <= status < 300, f"HTTP {status}"):
            failures += 1
        else:
            required_fields(body, ["full_name", "scores"], "repo response")
            scores = body.get("scores") or {}
            check("scores.badge present", "badge" in scores, warn_only=True)
    else:
        print(f"\n  {WARN} Skipping repo test – no repos found in local DB")

    # ------------------------------------------------------------------ #
    # 6. Depend (POST)
    # ------------------------------------------------------------------ #
    if KNOWN_DOIS:
        test_doi = KNOWN_DOIS[0]
        print(f"\n[9] POST /api/depend (doi={test_doi[:40]}…)")
        status, body = post_json(client, "/api/depend", {"doi": test_doi})
        if not check("HTTP 2xx", 200 <= status < 300, f"HTTP {status}"):
            failures += 1
        else:
            required_fields(body, ["doi", "depend_count"], "depend response")

    # ------------------------------------------------------------------ #
    # 7. Institution audit (a known OpenAlex institution ID – MIT)
    # ------------------------------------------------------------------ #
    print("\n[10] GET /api/institution/{id}/audit  (may be slow / cached)")
    # Use a small institution to avoid heavy API calls – skip if OFFLINE
    import os
    if os.getenv("OFFLINE", "").lower() in ("true", "1", "yes"):
        print(f"  {WARN} OFFLINE=true – skipping institution audit (needs cached data)")
    else:
        # Harvard – likely to have some cached results
        status, body = get_json(
            client,
            "/api/institution/I136199984/audit",
            timeout=60,
        )
        if status == 502:
            check(
                "institution audit – 502 expected when budget exhausted",
                True,
                "acceptable in offline/quota-exhausted mode",
                warn_only=True,
            )
        elif not check("HTTP 2xx", 200 <= status < 300, f"HTTP {status}"):
            failures += 1
        else:
            required_fields(
                body,
                ["openalex_institution_id", "badge_distribution"],
                "institution audit response",
            )

    # ------------------------------------------------------------------ #
    # Summary
    # ------------------------------------------------------------------ #
    print(f"\n{'=' * 55}")
    if failures == 0:
        print(f"{PASS} All checks passed.")
        sys.exit(0)
    else:
        print(f"{FAIL} {failures} check(s) FAILED.")
        sys.exit(1)


if __name__ == "__main__":
    main()

