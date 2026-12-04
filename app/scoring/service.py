"""Service layer to compute, combine, and persist repo_scores and impact data to SQLite."""

from datetime import datetime, timezone
import json
import logging
from typing import Any, Dict, List, Optional
import sqlite3

from app.db import get_db
from app.scoring.impact import (
    calculate_difficulty,
    calculate_impact,
    calculate_momentum_percentile,
    calculate_neglect_gap,
)
from app.scoring.vitality import (
    calculate_contributor_spread,
    calculate_hygiene,
    calculate_recency,
    calculate_responsiveness,
    calculate_vitality,
    determine_badge,
    is_osi_approved_license,
)

logger = logging.getLogger("kindling.scoring.service")


def score_and_persist_repo(
    conn: sqlite3.Connection,
    repo_details: Dict[str, Any],
    link_confidence: float = 1.0,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Score repository vitality and persist to repos and repo_scores tables.
    
    Returns the scored result dict.
    """
    full_name = repo_details.get("full_name")
    if not full_name:
        raise ValueError("repo_details must contain full_name")

    available = repo_details.get("available", True)
    default_branch = repo_details.get("default_branch") or "main"
    license_spdx = repo_details.get("license")
    archived = 1 if repo_details.get("archived") else 0
    language_bytes = repo_details.get("language_bytes", 0)
    last_commit_at = repo_details.get("last_commit_at")
    readme_text = repo_details.get("readme_text")
    has_ci = bool(repo_details.get("has_ci"))
    has_citation_cff = bool(repo_details.get("has_citation_cff"))
    has_dep_pinning = bool(repo_details.get("has_dep_pinning"))
    has_tests = bool(repo_details.get("has_tests"))
    commits = repo_details.get("commits") or []
    issues = repo_details.get("recent_issues") or []
    recent_release_or_tag_dates = repo_details.get("recent_release_or_tag_dates") or []
    is_revived = bool(repo_details.get("is_revived"))

    # Upsert into repos table
    cur = conn.execute(
        """
        INSERT INTO repos (full_name, default_branch, license, archived, language_bytes, last_commit_at, fetched_at)
        VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(full_name) DO UPDATE SET
            default_branch = excluded.default_branch,
            license = excluded.license,
            archived = excluded.archived,
            language_bytes = excluded.language_bytes,
            last_commit_at = excluded.last_commit_at,
            fetched_at = CURRENT_TIMESTAMP
        RETURNING id;
        """,
        (full_name, default_branch, license_spdx, archived, language_bytes, last_commit_at),
    )
    repo_row = cur.fetchone()
    if not repo_row:
        cur = conn.execute("SELECT id FROM repos WHERE full_name = ?", (full_name,))
        repo_row = cur.fetchone()
    repo_id = repo_row["id"]

    if not available:
        # Repository is missing, 404, or empty
        raw_inputs = {
            "available": False,
            "reason": repo_details.get("reason", "unavailable"),
            "full_name": full_name,
        }
        badge = "Dormant"
        r_score, s_score, b_score, h_score, v_score, bus_factor = 0.0, 0.0, 0.0, 0.0, 0.0, 0
    else:
        # Compute pure vitality sub-scores
        r_score, raw_r = calculate_recency(
            last_commit_date=last_commit_at,
            recent_release_or_tag_dates=recent_release_or_tag_dates,
            is_archived=bool(archived),
            now=now,
        )

        s_score, raw_s = calculate_responsiveness(
            issues=issues,
            now=now,
        )

        b_score, bus_factor, raw_b = calculate_contributor_spread(
            commits=commits,
            now=now,
        )

        has_osi_license = is_osi_approved_license(license_spdx)
        h_score, raw_h = calculate_hygiene(
            has_license=has_osi_license,
            readme_text=readme_text,
            has_ci=has_ci,
            has_citation_cff=has_citation_cff,
            has_dep_pinning=has_dep_pinning,
        )

        v_score, raw_v = calculate_vitality(
            r=r_score,
            s=s_score,
            b=b_score,
            h=h_score,
        )

        months_stale = raw_r.get("months_since_last_commit")
        badge, raw_badge = determine_badge(
            vitality=v_score,
            months_since_last_commit=months_stale,
            is_archived=bool(archived),
            link_confidence=link_confidence,
            is_revived=is_revived,
        )

        raw_inputs = {
            "R": raw_r,
            "S": raw_s,
            "B": raw_b,
            "H": raw_h,
            "V": raw_v,
            "badge": raw_badge,
            "has_tests": has_tests,
            "is_revived": is_revived,
        }

    raw_inputs_json = json.dumps(raw_inputs)

    # Persist to repo_scores table
    conn.execute("DELETE FROM repo_scores WHERE repo_id = ?", (repo_id,))
    conn.execute(
        """
        INSERT INTO repo_scores (repo_id, computed_at, R, S, B, H, V, bus_factor, badge, raw_inputs)
        VALUES (?, CURRENT_TIMESTAMP, ?, ?, ?, ?, ?, ?, ?, ?);
        """,
        (repo_id, r_score, s_score, b_score, h_score, v_score, bus_factor, badge, raw_inputs_json),
    )

    return {
        "repo_id": repo_id,
        "full_name": full_name,
        "R": r_score,
        "S": s_score,
        "B": b_score,
        "H": h_score,
        "V": v_score,
        "bus_factor": bus_factor,
        "badge": badge,
        "raw_inputs": raw_inputs,
    }


def score_and_persist_impact(
    conn: sqlite3.Connection,
    work_id: int,
    citation_normalized_percentile: float,
    momentum_percentile: float,
    vitality_score: float,
    link_confidence: float,
    language_bytes: int = 0,
    has_tests: bool = False,
    has_ci: bool = False,
) -> Dict[str, Any]:
    """Compute and persist Impact I, Neglect Gap G, and difficulty to impact table."""
    i_score, raw_i = calculate_impact(
        citation_normalized_percentile=citation_normalized_percentile,
        momentum_percentile=momentum_percentile,
    )

    gap_score, raw_gap = calculate_neglect_gap(
        impact_score=i_score,
        vitality_score=vitality_score,
        link_confidence=link_confidence,
    )

    difficulty_label, raw_diff = calculate_difficulty(
        language_bytes=language_bytes,
        has_tests=has_tests,
        has_ci=has_ci,
    )

    conn.execute("DELETE FROM impact WHERE work_id = ?", (work_id,))
    conn.execute(
        """
        INSERT INTO impact (work_id, I, momentum, gap, difficulty, computed_at)
        VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP);
        """,
        (work_id, i_score, momentum_percentile, gap_score, difficulty_label),
    )

    return {
        "work_id": work_id,
        "I": i_score,
        "momentum": momentum_percentile,
        "gap": gap_score,
        "difficulty": difficulty_label,
    }

