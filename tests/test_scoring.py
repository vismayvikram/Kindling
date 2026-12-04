"""Unit tests for Phase 3: Pure scoring formulas, vitality, impact, neglect gap, and boundaries."""

from datetime import datetime, timedelta, timezone
import math
import pytest

from app.scoring.impact import (
    calculate_board_ranking_key,
    calculate_cohort_momentum_percentiles,
    calculate_difficulty,
    calculate_impact,
    calculate_momentum_percentile,
    calculate_neglect_gap,
    get_two_year_citation_count,
)
from app.scoring.vitality import (
    calculate_contributor_spread,
    calculate_hygiene,
    calculate_recency,
    calculate_responsiveness,
    calculate_vitality,
    check_readme_install_or_run,
    determine_badge,
    is_osi_approved_license,
)


# ==============================================================================
# 1. Recency R Fixtures and Tests
# ==============================================================================

def test_recency_archived_repo():
    """Boundary: archived repo must have R = 0.0 and is_archived = True."""
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    recent_commit = now - timedelta(days=5)

    r_score, raw = calculate_recency(
        last_commit_date=recent_commit,
        recent_release_or_tag_dates=[recent_commit],
        is_archived=True,
        now=now,
    )
    assert r_score == 0.0
    assert raw["is_archived"] is True
    assert raw["months_since_last_commit"] is None


def test_recency_no_commits():
    """Boundary: no commits on default branch must return R = 0.0."""
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    r_score, raw = calculate_recency(
        last_commit_date=None,
        is_archived=False,
        now=now,
    )
    assert r_score == 0.0
    assert raw["last_commit_date"] is None


def test_recency_exactly_36_months_stale():
    """Boundary: exactly 36 months stale -> 1 - 36/36 = 0 -> R = 0.0."""
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    # 36 months = 36 * 30.4375 days = 1095.75 days
    commit_date = now - timedelta(days=1095.75)

    r_score, raw = calculate_recency(
        last_commit_date=commit_date,
        is_archived=False,
        now=now,
    )
    assert r_score == 0.0
    assert math.isclose(raw["months_since_last_commit"], 36.0, abs_tol=0.05)


def test_recency_older_than_36_months():
    """Boundary: 40 months stale capped at 0."""
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    commit_date = now - timedelta(days=40 * 30.4375)

    r_score, raw = calculate_recency(
        last_commit_date=commit_date,
        is_archived=False,
        now=now,
    )
    assert r_score == 0.0


def test_recency_recent_release_bonus_and_cap():
    """Bonus of +10 if release/tag in last 12 months, capped at 100."""
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    # 18 months stale: base R = 100 * (1 - 18/36) = 50.0
    commit_date = now - timedelta(days=18 * 30.4375)
    release_date = now - timedelta(days=60)  # 2 months ago (< 12 months)

    r_with_release, raw1 = calculate_recency(
        last_commit_date=commit_date,
        recent_release_or_tag_dates=[release_date],
        is_archived=False,
        now=now,
    )
    assert math.isclose(r_with_release, 60.0, abs_tol=0.1)
    assert raw1["has_recent_release"] is True

    # Commit today: base R = 100. With release bonus -> capped at 100
    r_capped, raw2 = calculate_recency(
        last_commit_date=now,
        recent_release_or_tag_dates=[release_date],
        is_archived=False,
        now=now,
    )
    assert r_capped == 100.0


# ==============================================================================
# 2. Responsiveness S Fixtures and Tests
# ==============================================================================

def test_responsiveness_fewer_than_5_issues():
    """Boundary: fewer than 5 issues in 24 months -> S = 50.0, insufficient_data = True."""
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    issues = [
        {"createdAt": (now - timedelta(days=10)).isoformat(), "closedAt": None},
        {"createdAt": (now - timedelta(days=20)).isoformat(), "closedAt": None},
        {"createdAt": (now - timedelta(days=30)).isoformat(), "closedAt": None},
    ]  # 3 issues < 5

    s_score, raw = calculate_responsiveness(issues, now=now)
    assert s_score == 50.0
    assert raw["insufficient_data"] is True
    assert raw["issue_count_24mo"] == 3


def test_responsiveness_healthy_5_issues():
    """5 issues all closed immediately: c = 1.0, d = 0 -> S = 100.0."""
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    issues = []
    for i in range(5):
        created = now - timedelta(days=10 + i)
        issues.append({
            "createdAt": created.isoformat(),
            "closedAt": created.isoformat(),
            "first_comment_at": created.isoformat(),
        })

    s_score, raw = calculate_responsiveness(issues, now=now)
    assert s_score == 100.0
    assert raw["insufficient_data"] is False
    assert raw["close_rate"] == 1.0
    assert raw["median_days_to_response"] == 0.0


def test_responsiveness_unresponsive_5_issues():
    """5 issues all open with no comments -> c = 0, d = 60 -> S = 0.0."""
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    issues = [
        {"createdAt": (now - timedelta(days=100 + i * 10)).isoformat(), "closedAt": None, "first_comment_at": None}
        for i in range(5)
    ]

    s_score, raw = calculate_responsiveness(issues, now=now)
    assert s_score == 0.0
    assert raw["close_rate"] == 0.0
    assert raw["median_days_to_response"] == 60.0


# ==============================================================================
# 3. Contributor Spread B and Bus Factor Fixtures and Tests
# ==============================================================================

def test_contributor_spread_no_commits():
    """Boundary: no commits in last 36 months -> B = 0.0, bus_factor = 0."""
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    b_score, bus_factor, raw = calculate_contributor_spread([], now=now)
    assert b_score == 0.0
    assert bus_factor == 0
    assert raw["commits_36mo"] == 0


def test_contributor_spread_one_contributor():
    """Boundary: single contributor -> t = 1.0 -> B = 0.0, bus_factor = 1."""
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    commits = [
        {
            "committedDate": (now - timedelta(days=i)).isoformat(),
            "author": {"user": {"login": "solo_coder"}, "email": "solo@example.com"},
        }
        for i in range(20)
    ]

    b_score, bus_factor, raw = calculate_contributor_spread(commits, now=now)
    assert b_score == 0.0
    assert bus_factor == 1
    assert raw["distinct_authors"] == 1
    assert raw["top_contributor_share"] == 1.0


def test_contributor_spread_author_deduplication():
    """Deduplication: GitHub login takes precedence over email."""
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    commits = [
        {"committedDate": now.isoformat(), "author": {"user": {"login": "Alice"}, "email": "alice1@work.com"}},
        {"committedDate": now.isoformat(), "author": {"user": {"login": "alice"}, "email": "alice2@personal.com"}},
        {"committedDate": now.isoformat(), "author": {"user": None, "email": "bob@example.com"}},
    ]
    # Alice has 2 commits, Bob has 1 commit -> total 3 commits. t = 2/3
    b_score, bus_factor, raw = calculate_contributor_spread(commits, now=now)
    assert raw["distinct_authors"] == 2
    assert math.isclose(raw["top_contributor_share"], 2 / 3, abs_tol=0.01)
    assert bus_factor == 1


def test_contributor_spread_bus_factor_multiple_authors():
    """4 authors with 40%, 30%, 20%, 10% of commits -> bus_factor = 2 (40+30=70 >= 50)."""
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    commits = (
        [{"committedDate": now.isoformat(), "author": {"user": {"login": "user1"}}}] * 40
        + [{"committedDate": now.isoformat(), "author": {"user": {"login": "user2"}}}] * 30
        + [{"committedDate": now.isoformat(), "author": {"user": {"login": "user3"}}}] * 20
        + [{"committedDate": now.isoformat(), "author": {"user": {"login": "user4"}}}] * 10
    )
    b_score, bus_factor, raw = calculate_contributor_spread(commits, now=now)
    assert b_score == 60.0  # 100 * (1 - 0.40)
    assert bus_factor == 2


# ==============================================================================
# 4. Hygiene H Fixtures and Tests
# ==============================================================================

def test_hygiene_no_license():
    """Boundary: no license fails the license check (0/20)."""
    h_score, raw = calculate_hygiene(
        has_license=False,
        readme_text="Run pip install . to install",
        has_ci=True,
        has_citation_cff=True,
        has_dep_pinning=True,
    )
    assert h_score == 80.0
    assert raw["has_license"] is False


def test_hygiene_all_checks_passed():
    """All 5 checks passed -> H = 100.0."""
    h_score, raw = calculate_hygiene(
        has_license=True,
        readme_text="## Installation\n`pip install mypackage`\n## Quick Start\n`python main.py`",
        has_ci=True,
        has_citation_cff=True,
        has_dep_pinning=True,
    )
    assert h_score == 100.0
    assert all(raw.values())


def test_osi_approved_license_checker():
    """Check standard OSI-approved SPDX licenses."""
    assert is_osi_approved_license("MIT") is True
    assert is_osi_approved_license("Apache-2.0") is True
    assert is_osi_approved_license("GPL-3.0") is True
    assert is_osi_approved_license("BSD-3-Clause") is True
    assert is_osi_approved_license("custom-proprietary") is False
    assert is_osi_approved_license(None) is False


# ==============================================================================
# 5. Vitality V and Badge Threshold Edge Tests
# ==============================================================================

def test_vitality_formula():
    """V = 0.35 R + 0.25 S + 0.15 B + 0.25 H."""
    v, raw = calculate_vitality(r=100.0, s=100.0, b=100.0, h=100.0)
    assert v == 100.0

    v2, _ = calculate_vitality(r=0.0, s=50.0, b=0.0, h=40.0)
    # 0 + 0.25*50 + 0 + 0.25*40 = 12.5 + 10 = 22.5
    assert v2 == 22.5


def test_badge_threshold_edges():
    """Verify all badge threshold boundary edges from SPEC 3.5:
    - Healthy: V >= 70 and last commit within 12 months.
    - Dormant: last commit is over 24 months ago, repo is archived, or V < 35.
    - Fragile: otherwise.
    - Unlinked: confidence < 0.65.
    - Revived: active fork exists.
    """
    # 1. Healthy edge: V = 70.0, commit at 12.0 months
    badge1, _ = determine_badge(vitality=70.0, months_since_last_commit=12.0, is_archived=False)
    assert badge1 == "Healthy"

    # 2. Fragile edge: V = 69.9, commit at 12.0 months
    badge2, _ = determine_badge(vitality=69.9, months_since_last_commit=12.0, is_archived=False)
    assert badge2 == "Fragile"

    # 3. Fragile edge: V = 70.0, commit at 12.1 months
    badge3, _ = determine_badge(vitality=70.0, months_since_last_commit=12.1, is_archived=False)
    assert badge3 == "Fragile"

    # 4. Dormant edge: commit at 24.1 months
    badge4, _ = determine_badge(vitality=80.0, months_since_last_commit=24.1, is_archived=False)
    assert badge4 == "Dormant"

    # 5. Dormant edge: V = 34.9 even with recent commit
    badge5, _ = determine_badge(vitality=34.9, months_since_last_commit=1.0, is_archived=False)
    assert badge5 == "Dormant"

    # 6. Fragile edge: V = 35.0, commit at 18 months
    badge6, _ = determine_badge(vitality=35.0, months_since_last_commit=18.0, is_archived=False)
    assert badge6 == "Fragile"

    # 7. Dormant edge: archived repo
    badge7, _ = determine_badge(vitality=95.0, months_since_last_commit=1.0, is_archived=True)
    assert badge7 == "Dormant"

    # 8. Revived edge: active fork exists
    badge8, _ = determine_badge(vitality=20.0, months_since_last_commit=30.0, is_revived=True)
    assert badge8 == "Revived"

    # 9. Unlinked edge: link confidence < 0.65
    badge9, _ = determine_badge(vitality=85.0, months_since_last_commit=1.0, link_confidence=0.50)
    assert badge9 == "Unlinked"


# ==============================================================================
# 6. Impact, Neglect Gap, and Difficulty Tests
# ==============================================================================

def test_impact_calculation():
    """I = 0.5 x citation_normalized_percentile + 0.5 x momentum_percentile."""
    i_score, raw = calculate_impact(
        citation_normalized_percentile=90.0,
        momentum_percentile=80.0,
    )
    assert i_score == 85.0
    assert raw["I"] == 85.0


def test_neglect_gap_link_tiers():
    """G = I x (1 - V/100) x L.
    High link (>=0.85) -> L = 1.0.
    Medium link (0.65 to 0.85) -> L = 0.7.
    Low link (<0.65) -> L = 0.0 (excluded).
    """
    impact = 80.0
    vitality = 25.0
    # Base: 80 x (1 - 0.25) = 60.0

    # High confidence link
    g_high, raw_high = calculate_neglect_gap(impact, vitality, link_confidence=0.90)
    assert math.isclose(g_high, 60.0, abs_tol=0.01)
    assert raw_high["link_factor_L"] == 1.0

    # Medium confidence link
    g_med, raw_med = calculate_neglect_gap(impact, vitality, link_confidence=0.75)
    assert math.isclose(g_med, 42.0, abs_tol=0.01)  # 60.0 x 0.7
    assert raw_med["link_factor_L"] == 0.7

    # Low confidence link -> excluded
    g_low, raw_low = calculate_neglect_gap(impact, vitality, link_confidence=0.50)
    assert g_low == 0.0
    assert raw_low["link_factor_L"] == 0.0

    # Vitality 100 -> G = 0.0 regardless of impact
    g_zero, _ = calculate_neglect_gap(100.0, 100.0, link_confidence=1.0)
    assert g_zero == 0.0


def test_difficulty_heuristic_and_adjustments():
    """Difficulty from language bytes with test/CI level adjustments:
    - < 200 KB: easy. With tests & CI -> easy. Without both -> medium.
    - 500 KB: medium. With tests & CI -> easy. Without both -> hard.
    - 5 MB: hard. With tests & CI -> medium. Without both -> hard.
    """
    kb = 1024
    mb = 1024 * 1024

    # 100 KB
    d1, _ = calculate_difficulty(100 * kb, has_tests=True, has_ci=True)
    assert d1 == "easy"
    d2, _ = calculate_difficulty(100 * kb, has_tests=False, has_ci=False)
    assert d2 == "medium"

    # 500 KB (base medium)
    d3, _ = calculate_difficulty(500 * kb, has_tests=True, has_ci=True)
    assert d3 == "easy"
    d4, _ = calculate_difficulty(500 * kb, has_tests=True, has_ci=False)
    assert d4 == "medium"
    d5, _ = calculate_difficulty(500 * kb, has_tests=False, has_ci=False)
    assert d5 == "hard"

    # 5 MB (base hard)
    d6, _ = calculate_difficulty(5 * mb, has_tests=True, has_ci=True)
    assert d6 == "medium"
    d7, _ = calculate_difficulty(5 * mb, has_tests=False, has_ci=False)
    assert d7 == "hard"


def test_orphan_board_ranking_key():
    """G x (1 + 0.1 x log2(1 + depend_count))."""
    key_0 = calculate_board_ranking_key(gap=50.0, depend_count=0)
    assert key_0 == 50.0  # log2(1) = 0

    key_1 = calculate_board_ranking_key(gap=50.0, depend_count=1)
    # log2(2) = 1 -> 50 * (1 + 0.1*1) = 55.0
    assert math.isclose(key_1, 55.0, abs_tol=0.01)

    key_3 = calculate_board_ranking_key(gap=50.0, depend_count=3)
    # log2(4) = 2 -> 50 * (1 + 0.1*2) = 60.0
    assert math.isclose(key_3, 60.0, abs_tol=0.01)


def test_cohort_momentum_percentiles():
    """Compute cohort momentum percentiles."""
    counts_work_a = [{"year": 2024, "cited_by_count": 50}, {"year": 2025, "cited_by_count": 50}]
    counts_work_b = [{"year": 2024, "cited_by_count": 10}, {"year": 2025, "cited_by_count": 10}]
    counts_work_c = [{"year": 2024, "cited_by_count": 0}, {"year": 2025, "cited_by_count": 0}]

    cohort = [counts_work_a, counts_work_b, counts_work_c]
    pcts = calculate_cohort_momentum_percentiles(cohort)

    # Work A: 100 citations (highest) -> strictly less = 2, equal = 1 -> (2 + 0.5) / 3 * 100 = 83.33%
    # Work B: 20 citations (middle)  -> strictly less = 1, equal = 1 -> (1 + 0.5) / 3 * 100 = 50.0%
    # Work C: 0 citations (lowest)   -> strictly less = 0, equal = 1 -> (0 + 0.5) / 3 * 100 = 16.67%
    assert pcts[0] > pcts[1] > pcts[2]
    assert math.isclose(pcts[1], 50.0, abs_tol=0.1)


# ==============================================================================
# 7. Persistence and Active Fork Detection Tests
# ==============================================================================

def test_persistence_repo_and_impact(temp_db):
    """Test persisting repo scores and work impact to SQLite."""
    from app.db import get_connection
    from app.scoring.service import score_and_persist_repo, score_and_persist_impact

    conn = get_connection(temp_db)

    sample_repo = {
        "full_name": "kindling/test-repo-scored",
        "default_branch": "main",
        "last_commit_at": "2025-10-01T00:00:00Z",
        "archived": False,
        "license": "MIT",
        "readme_text": "Run pip install . to install",
        "has_ci": True,
        "has_citation_cff": True,
        "has_dep_pinning": True,
        "has_tests": True,
        "language_bytes": 150000,
        "commits": [
            {"committedDate": "2025-10-01T00:00:00Z", "author": {"user": {"login": "dev1"}}},
        ],
        "recent_issues": [],
        "recent_release_or_tag_dates": ["2025-10-01T00:00:00Z"],
        "is_revived": False,
        "available": True,
    }

    # Persist repo score
    repo_res = score_and_persist_repo(conn, sample_repo, link_confidence=0.90)
    assert repo_res["repo_id"] is not None
    assert repo_res["full_name"] == "kindling/test-repo-scored"

    # Insert mock work
    cur = conn.execute(
        """
        INSERT INTO works (openalex_id, doi, title)
        VALUES ('W12345', '10.1234/test.doi', 'Test Work Title')
        RETURNING id;
        """
    )
    work_id = cur.fetchone()["id"]

    # Persist impact
    impact_res = score_and_persist_impact(
        conn=conn,
        work_id=work_id,
        citation_normalized_percentile=95.0,
        momentum_percentile=85.0,
        vitality_score=repo_res["V"],
        link_confidence=0.90,
        language_bytes=150000,
        has_tests=True,
        has_ci=True,
    )
    assert impact_res["work_id"] == work_id
    assert impact_res["I"] == 90.0
    assert impact_res["difficulty"] == "easy"
    conn.close()


def test_detect_active_fork():
    """Verify active-fork detection when a fork has commits in last 6 months ahead of upstream."""
    from app.clients.github import GitHubClient

    gh = GitHubClient()
    now_dt = datetime(2026, 1, 1, tzinfo=timezone.utc)
    now_ts = now_dt.timestamp()

    # Upstream last commit 1 year ago (2025-01-01)
    upstream_commit = "2025-01-01T00:00:00Z"

    # Fork 1: committed 2 months ago (2025-11-01) - ahead of upstream
    fork_active = {
        "nameWithOwner": "contributor/test-repo",
        "pushedAt": "2025-11-01T00:00:00Z",
        "defaultBranchRef": {
            "name": "main",
            "target": {"committedDate": "2025-11-01T00:00:00Z"},
        },
    }

    # Fork 2: committed 8 months ago (2025-05-01) - stale (> 6 months)
    fork_stale = {
        "nameWithOwner": "old-fork/test-repo",
        "pushedAt": "2025-05-01T00:00:00Z",
        "defaultBranchRef": {
            "name": "main",
            "target": {"committedDate": "2025-05-01T00:00:00Z"},
        },
    }

    # Active fork should be detected as Revived
    is_revived = gh.detect_active_fork(
        owner="test-owner",
        name="test-repo",
        upstream_default_branch="main",
        upstream_last_commit=upstream_commit,
        forks_nodes=[fork_active],
        now=now_ts,
    )
    assert is_revived is True

    # Stale fork (> 6 months) should not mark Revived
    is_not_revived = gh.detect_active_fork(
        owner="test-owner",
        name="test-repo",
        upstream_default_branch="main",
        upstream_last_commit=upstream_commit,
        forks_nodes=[fork_stale],
        now=now_ts,
    )
    assert is_not_revived is False

