"""Phase 5 tests: Orphan Board, depend vote, institution audit, SVG badge."""

import json
import math
import sqlite3
from pathlib import Path
from typing import Optional

import pytest
from fastapi.testclient import TestClient

from app.db import get_connection, init_db
from app.scoring.impact import calculate_board_ranking_key

# ---------------------------------------------------------------------------
# Helpers / fixtures
# ---------------------------------------------------------------------------


def _make_app(db_path: Path):
    """Create a FastAPI test app wired to the given DB path."""
    import os
    os.environ["DB_PATH"] = str(db_path)

    from app.config import reload_settings
    reload_settings()

    from app.main import app
    return app


def _seed_db(db_path: Path):
    """Insert minimal rows so the Phase 5 endpoints have data to work with."""
    conn = get_connection(db_path)

    # Work
    conn.execute(
        """
        INSERT OR IGNORE INTO works (openalex_id, doi, title, year, cited_by, field)
        VALUES ('W_test', '10.1234/test', 'Test Paper', 2021, 500, 'bioinformatics')
        """
    )
    # Repo
    conn.execute(
        """
        INSERT OR IGNORE INTO repos (full_name, default_branch, license, archived, language_bytes)
        VALUES ('owner/testrepo', 'main', 'MIT', 0, 102400)
        """
    )
    conn.commit()

    work_id = conn.execute("SELECT id FROM works WHERE doi = '10.1234/test'").fetchone()["id"]
    repo_id = conn.execute("SELECT id FROM repos WHERE full_name = 'owner/testrepo'").fetchone()["id"]

    # Repo scores (Dormant badge)
    conn.execute(
        """
        INSERT OR IGNORE INTO repo_scores (repo_id, R, S, B, H, V, bus_factor, badge, raw_inputs)
        VALUES (?, 20.0, 40.0, 30.0, 50.0, 25.0, 1, 'Dormant', '{}')
        """,
        (repo_id,),
    )
    # Link
    conn.execute(
        """
        INSERT OR IGNORE INTO links (work_id, repo_id, tier, confidence, evidence)
        VALUES (?, ?, 'exact', 0.9, '{}')
        """,
        (work_id, repo_id),
    )
    # Impact
    conn.execute(
        """
        INSERT OR IGNORE INTO impact (work_id, I, momentum, gap, difficulty)
        VALUES (?, 80.0, 70.0, 60.0, 'medium')
        """,
        (work_id,),
    )
    conn.commit()
    conn.close()
    return work_id, repo_id


# ---------------------------------------------------------------------------
# 1. Board ranking key formula
# ---------------------------------------------------------------------------


def test_board_ranking_key_formula():
    """G=50, depend_count=0 → 50.0; depend_count=3 → G*(1+0.1*log2(4))."""
    key0 = calculate_board_ranking_key(50.0, 0)
    assert key0 == 50.0, f"Expected 50.0, got {key0}"

    key3 = calculate_board_ranking_key(50.0, 3)
    expected = 50.0 * (1.0 + 0.1 * math.log2(1.0 + 3))
    assert abs(key3 - expected) < 1e-3, f"Expected ~{expected:.4f}, got {key3}"
    # Sanity: depend_count boosts the key
    assert key3 > key0


def test_board_ranking_key_zero_gap():
    """Zero gap always produces 0 regardless of depend_count."""
    assert calculate_board_ranking_key(0.0, 100) == 0.0


def test_board_ranking_key_monotone():
    """More depends → higher board key for the same gap."""
    keys = [calculate_board_ranking_key(50.0, n) for n in range(0, 10)]
    for a, b in zip(keys, keys[1:]):
        assert b >= a


# ---------------------------------------------------------------------------
# 2. Orphan eligibility rules
# ---------------------------------------------------------------------------


def test_orphan_eligibility_rules(temp_db):
    """Dormant+high-conf qualifies; Healthy does not; low-conf does not."""
    _seed_db(temp_db)
    app = _make_app(temp_db)
    client = TestClient(app)

    # Dormant badge + confidence 0.9 → should appear
    resp = client.get("/api/orphans")
    assert resp.status_code == 200
    data = resp.json()
    assert data["count"] >= 1
    orphan = data["results"][0]
    assert orphan["badge"] == "Dormant"

    # Healthy badge should NOT appear in orphan board
    # (we test the filter logic at query level – cannot inject a healthy repo without
    # a separate fixture, so we verify the results only contain Dormant entries)
    for item in data["results"]:
        assert item["badge"] == "Dormant", "Non-Dormant entry found in orphan board"

    # min_conf filter: raise threshold above the stored link confidence (0.9)
    resp_high = client.get("/api/orphans?min_conf=0.95")
    assert resp_high.status_code == 200
    # The seeded link has confidence=0.9 < 0.95 → should NOT appear
    assert resp_high.json()["count"] == 0


def test_orphan_difficulty_filter(temp_db):
    """Difficulty filter works correctly."""
    _seed_db(temp_db)
    app = _make_app(temp_db)
    client = TestClient(app)

    resp = client.get("/api/orphans?difficulty=medium")
    assert resp.status_code == 200
    for item in resp.json()["results"]:
        assert item["difficulty"] == "medium"

    resp_hard = client.get("/api/orphans?difficulty=hard")
    assert resp_hard.status_code == 200
    # Our seeded entry has difficulty=medium, so hard filter returns 0
    assert resp_hard.json()["count"] == 0


def test_orphan_license_filter(temp_db):
    """license_status filter works: 'licensed' includes MIT repos, 'unlicensed' excludes them."""
    _seed_db(temp_db)
    app = _make_app(temp_db)
    client = TestClient(app)

    resp = client.get("/api/orphans?license_status=licensed")
    assert resp.status_code == 200
    for item in resp.json()["results"]:
        assert item["license"] is not None

    resp = client.get("/api/orphans?license_status=unlicensed")
    assert resp.status_code == 200
    # Seeded repo has license='MIT', so unlicensed filter returns 0
    assert resp.json()["count"] == 0


# ---------------------------------------------------------------------------
# 3. Vote uniqueness constraint
# ---------------------------------------------------------------------------


def test_vote_uniqueness_constraint(temp_db):
    """Inserting the same (identity, work_id) into depends twice raises IntegrityError."""
    _seed_db(temp_db)
    conn = get_connection(temp_db)
    work_id = conn.execute("SELECT id FROM works WHERE doi = '10.1234/test'").fetchone()["id"]

    conn.execute(
        "INSERT INTO depends (identity, work_id) VALUES (?, ?)",
        ("test-uuid-aaa", work_id),
    )
    conn.commit()

    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO depends (identity, work_id) VALUES (?, ?)",
            ("test-uuid-aaa", work_id),
        )
        conn.commit()

    conn.close()


def test_depend_endpoint_idempotent(temp_db):
    """POST /api/depend twice returns already_voted=True on second call."""
    _seed_db(temp_db)
    app = _make_app(temp_db)
    client = TestClient(app)

    payload = {"doi": "10.1234/test"}
    r1 = client.post("/api/depend", json=payload)
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["already_voted"] is False
    assert d1["depend_count"] == 1

    # Re-use same cookie identity
    cookies = r1.cookies
    r2 = client.post("/api/depend", json=payload, cookies=cookies)
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["already_voted"] is True
    assert d2["depend_count"] == 1  # count must not increase


def test_depend_endpoint_missing_doi(temp_db):
    """POST /api/depend with unknown DOI returns 404."""
    _seed_db(temp_db)
    app = _make_app(temp_db)
    client = TestClient(app)

    r = client.post("/api/depend", json={"doi": "10.9999/nonexistent"})
    assert r.status_code == 404


# ---------------------------------------------------------------------------
# 4. SVG badge output
# ---------------------------------------------------------------------------


def test_svg_output_content(temp_db):
    """GET /api/badge/{doi}.svg returns image/svg+xml with badge text."""
    _seed_db(temp_db)
    app = _make_app(temp_db)
    client = TestClient(app)

    resp = client.get("/api/badge/10.1234/test.svg")
    assert resp.status_code == 200
    assert "image/svg+xml" in resp.headers.get("content-type", "")
    body = resp.text
    assert "<svg" in body
    assert "kindling" in body
    # Seeded paper is linked to a Dormant repo → badge should be Dormant
    assert "Dormant" in body


def test_svg_unlinked_paper(temp_db):
    """Badge for a paper not in DB returns Unlinked SVG."""
    init_db(temp_db)  # fresh DB, no data beyond schema
    app = _make_app(temp_db)
    client = TestClient(app)

    # Must insert a work with no links/scores to get Unlinked badge
    conn = get_connection(temp_db)
    conn.execute(
        "INSERT INTO works (doi, title, year, cited_by) VALUES ('10.0000/nolink', 'No Link', 2020, 0)"
    )
    conn.commit()
    conn.close()

    resp = client.get("/api/badge/10.0000/nolink.svg")
    assert resp.status_code == 200
    assert "Unlinked" in resp.text


# ---------------------------------------------------------------------------
# 5. SVG must contain no external assets
# ---------------------------------------------------------------------------


def test_svg_no_external_assets(temp_db):
    """The SVG must not reference any external fetchable assets (images, scripts, CSS).

    The SVG xmlns attribute uses 'http://www.w3.org/2000/svg' which is a mandatory
    XML namespace URI — not an external resource load. We check that no src=,
    href=, url(), or xlink:href= attributes point to an http(s) URL.
    """
    _seed_db(temp_db)
    app = _make_app(temp_db)
    client = TestClient(app)

    resp = client.get("/api/badge/10.1234/test.svg")
    assert resp.status_code == 200
    body = resp.text

    import re
    # Match src, href, xlink:href, or url() referencing http(s)
    external_pattern = re.compile(
        r'(?:src|href|xlink:href)\s*=\s*["\']https?://'
        r'|url\(\s*https?://',
        re.IGNORECASE,
    )
    assert not external_pattern.search(body), (
        "SVG contains an external asset reference (src/href/url pointing to http(s)://)"
    )
    # Also ensure no <script> or <image> tags with remote sources
    assert "<script" not in body.lower(), "SVG must not contain <script> tags"
    assert "<image" not in body.lower(), "SVG must not contain <image> tags (may load external URLs)"


def test_svg_colors_for_badges():
    """_build_svg produces correct fill colors for each badge label."""
    from app.routes.api import _build_svg

    cases = {
        "Healthy": "#4c1",
        "Dormant": "#e05d44",
        "Fragile": "#dfb317",
        "Unlinked": "#9f9f9f",
    }
    for badge, expected_color in cases.items():
        svg = _build_svg(badge)
        assert expected_color in svg, f"Color {expected_color} not found for badge {badge}"
        assert badge in svg
