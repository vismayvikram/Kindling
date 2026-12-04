"""Deterministic pure functions for repository vitality scoring (Module B).

Vitality V (0 to 100) = 0.35 R + 0.25 S + 0.15 B + 0.25 H.
All functions are pure, deterministic, and return their score and raw inputs.
"""

from collections import Counter
from datetime import datetime, timezone
import re
import statistics
from typing import Any, Dict, List, Optional, Tuple, Union

OSI_APPROVED_SPDX_IDS = {
    "0bsd",
    "afl-3.0",
    "agpl-3.0",
    "agpl-3.0-only",
    "agpl-3.0-or-later",
    "apache-2.0",
    "artistic-2.0",
    "bsd-2-clause",
    "bsd-3-clause",
    "bsd-3-clause-clear",
    "bsl-1.0",
    "cc0-1.0",
    "cecill-2.1",
    "epl-1.0",
    "epl-2.0",
    "eupl-1.1",
    "eupl-1.2",
    "gpl-2.0",
    "gpl-2.0-only",
    "gpl-2.0-or-later",
    "gpl-3.0",
    "gpl-3.0-only",
    "gpl-3.0-or-later",
    "isc",
    "lgpl-2.1",
    "lgpl-2.1-only",
    "lgpl-2.1-or-later",
    "lgpl-3.0",
    "lgpl-3.0-only",
    "lgpl-3.0-or-later",
    "mit",
    "mpl-2.0",
    "ms-pl",
    "ncsa",
    "postgresql",
    "python-2.0",
    "unlicense",
    "upl-1.0",
    "w3c",
    "zlib",
}


def is_osi_approved_license(spdx_id: Optional[str]) -> bool:
    """Return True if license SPDX ID is in the OSI-approved list."""
    if not spdx_id:
        return False
    clean_id = spdx_id.strip().lower()
    if clean_id in OSI_APPROVED_SPDX_IDS:
        return True
    # Strip common suffixes/prefixes
    clean_id_simple = clean_id.replace(" license", "").replace("licence", "").strip()
    return clean_id_simple in OSI_APPROVED_SPDX_IDS


def _parse_datetime(dt_val: Union[str, datetime, None]) -> Optional[datetime]:
    """Parse string or datetime to UTC-aware datetime."""
    if dt_val is None:
        return None
    if isinstance(dt_val, datetime):
        if dt_val.tzinfo is None:
            return dt_val.replace(tzinfo=timezone.utc)
        return dt_val.astimezone(timezone.utc)
    if isinstance(dt_val, str):
        cleaned = dt_val.strip().replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(cleaned)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone(timezone.utc)
        except Exception:
            return None
    return None


def calculate_recency(
    last_commit_date: Optional[Union[str, datetime]],
    recent_release_or_tag_dates: Optional[List[Union[str, datetime]]] = None,
    is_archived: bool = False,
    now: Optional[datetime] = None,
) -> Tuple[float, Dict[str, Any]]:
    """Compute Recency R (0 to 100).
    
    R = 100 x max(0, 1 - m/36), where m is months since last commit on default branch.
    Add 10 (capped at 100) if a release or tag exists in the last 12 months.
    Archived repo: R = 0 and an Archived flag.
    """
    current_time = _parse_datetime(now) or datetime.now(timezone.utc)

    # Check for recent release/tag within 12 months (365.25 days)
    has_recent_release = False
    twelve_months_sec = 365.25 * 86400.0
    if recent_release_or_tag_dates:
        for r_date in recent_release_or_tag_dates:
            dt = _parse_datetime(r_date)
            if dt and (current_time - dt).total_seconds() <= twelve_months_sec:
                has_recent_release = True
                break

    if is_archived:
        raw_inputs = {
            "months_since_last_commit": None,
            "is_archived": True,
            "has_recent_release": has_recent_release,
            "last_commit_date": str(last_commit_date) if last_commit_date else None,
        }
        return 0.0, raw_inputs

    commit_dt = _parse_datetime(last_commit_date)
    if commit_dt is None:
        raw_inputs = {
            "months_since_last_commit": None,
            "is_archived": False,
            "has_recent_release": has_recent_release,
            "last_commit_date": None,
        }
        return 0.0, raw_inputs

    delta_sec = (current_time - commit_dt).total_seconds()
    # Average month length: 30.4375 days
    months_m = max(0.0, delta_sec / (30.4375 * 86400.0))

    base_r = 100.0 * max(0.0, 1.0 - (months_m / 36.0))
    final_r = min(100.0, base_r + 10.0) if has_recent_release else base_r
    final_r = round(max(0.0, min(100.0, final_r)), 2)

    raw_inputs = {
        "months_since_last_commit": round(months_m, 2),
        "is_archived": False,
        "has_recent_release": has_recent_release,
        "last_commit_date": commit_dt.isoformat(),
        "base_r": round(base_r, 2),
    }
    return final_r, raw_inputs


def calculate_responsiveness(
    issues: List[Dict[str, Any]],
    now: Optional[datetime] = None,
) -> Tuple[float, Dict[str, Any]]:
    """Compute Responsiveness S (0 to 100).
    
    Over issues opened in the last 24 months, close rate c and median days to first response d (capped at 60).
    S = 60c + 40(1 - d/60).
    With fewer than 5 issues, S = 50 and insufficient_data flag is True.
    """
    current_time = _parse_datetime(now) or datetime.now(timezone.utc)
    twenty_four_months_sec = 24.0 * 30.4375 * 86400.0

    window_issues: List[Dict[str, Any]] = []
    for iss in issues:
        created_dt = _parse_datetime(iss.get("createdAt"))
        if created_dt and (current_time - created_dt).total_seconds() <= twenty_four_months_sec:
            window_issues.append(iss)

    issue_count = len(window_issues)
    if issue_count < 5:
        raw_inputs = {
            "issue_count_24mo": issue_count,
            "insufficient_data": True,
            "close_rate": None,
            "median_days_to_response": None,
        }
        return 50.0, raw_inputs

    closed_count = sum(1 for iss in window_issues if iss.get("closedAt"))
    c = closed_count / issue_count

    response_days_list: List[float] = []
    for iss in window_issues:
        created_dt = _parse_datetime(iss.get("createdAt"))
        if not created_dt:
            continue

        first_comment_dt = _parse_datetime(iss.get("first_comment_at"))
        closed_dt = _parse_datetime(iss.get("closedAt"))

        if first_comment_dt:
            diff_days = max(0.0, (first_comment_dt - created_dt).total_seconds() / 86400.0)
            response_days_list.append(min(60.0, diff_days))
        elif closed_dt:
            diff_days = max(0.0, (closed_dt - created_dt).total_seconds() / 86400.0)
            response_days_list.append(min(60.0, diff_days))
        else:
            # Open with no response
            response_days_list.append(60.0)

    d = statistics.median(response_days_list) if response_days_list else 60.0
    d = min(60.0, max(0.0, float(d)))

    s = 60.0 * c + 40.0 * (1.0 - (d / 60.0))
    s = round(max(0.0, min(100.0, s)), 2)

    raw_inputs = {
        "issue_count_24mo": issue_count,
        "closed_count_24mo": closed_count,
        "close_rate": round(c, 4),
        "median_days_to_response": round(d, 2),
        "insufficient_data": False,
    }
    return s, raw_inputs


def calculate_contributor_spread(
    commits: List[Dict[str, Any]],
    now: Optional[datetime] = None,
) -> Tuple[float, int, Dict[str, Any]]:
    """Compute Contributor Spread B (0 to 100) and Bus Factor.
    
    Over commits in the last 36 months (sample up to 200), top-contributor share t.
    B = 100 x (1 - t).
    Bus factor: smallest number of authors covering >= 50% of commits.
    Deduplicate authors by GitHub login, falling back to email, then name.
    """
    current_time = _parse_datetime(now) or datetime.now(timezone.utc)
    thirty_six_months_sec = 36.0 * 30.4375 * 86400.0

    valid_authors: List[str] = []
    # Sample up to 200 commits
    sampled_commits = commits[:200]

    for c in sampled_commits:
        commit_dt = _parse_datetime(c.get("committedDate"))
        if commit_dt and (current_time - commit_dt).total_seconds() > thirty_six_months_sec:
            continue

        author_obj = c.get("author") or {}
        user_obj = author_obj.get("user") or {}
        login = user_obj.get("login")
        email = author_obj.get("email")
        name = author_obj.get("name")

        if login and str(login).strip():
            author_id = str(login).strip().lower()
        elif email and str(email).strip():
            author_id = str(email).strip().lower()
        elif name and str(name).strip():
            author_id = str(name).strip().lower()
        else:
            author_id = "unknown"

        valid_authors.append(author_id)

    total_commits = len(valid_authors)
    if total_commits == 0:
        raw_inputs = {
            "commits_36mo": 0,
            "distinct_authors": 0,
            "top_contributor_share": 1.0,
            "bus_factor": 0,
        }
        return 0.0, 0, raw_inputs

    counts = Counter(valid_authors)
    sorted_counts = [count for _, count in counts.most_common()]

    top_count = sorted_counts[0]
    t = top_count / total_commits
    b = round(max(0.0, min(100.0, 100.0 * (1.0 - t))), 2)

    # Bus factor: smallest number of authors covering >= 50% of commits
    half_commits = 0.5 * total_commits
    cum = 0
    bus_factor = 0
    for count in sorted_counts:
        cum += count
        bus_factor += 1
        if cum >= half_commits:
            break

    raw_inputs = {
        "commits_36mo": total_commits,
        "distinct_authors": len(counts),
        "top_contributor_share": round(t, 4),
        "bus_factor": bus_factor,
    }
    return b, bus_factor, raw_inputs


def check_readme_install_or_run(readme_text: Optional[str]) -> bool:
    """Check if README text contains install or run steps."""
    if not readme_text:
        return False
    patterns = [
        r"\b(install|installation|setup|getting started|quick start|quickstart|how to run|usage)\b",
        r"\b(pip install|conda create|conda env|docker run|npm install|yarn add|cargo build|make install|python -m|Rscript)\b",
    ]
    for pat in patterns:
        if re.search(pat, readme_text, re.IGNORECASE):
            return True
    return False


def calculate_hygiene(
    has_license: bool,
    readme_text: Optional[str],
    has_ci: bool,
    has_citation_cff: bool,
    has_dep_pinning: bool,
) -> Tuple[float, Dict[str, Any]]:
    """Compute Hygiene H (0 to 100).
    
    Five checks worth 20 each:
    - OSI-approved license
    - README with install or run steps
    - CI configuration
    - CITATION.cff
    - Dependency pinning
    """
    has_install_or_run = check_readme_install_or_run(readme_text)

    checks = {
        "has_license": bool(has_license),
        "has_install_or_run": bool(has_install_or_run),
        "has_ci": bool(has_ci),
        "has_citation_cff": bool(has_citation_cff),
        "has_dep_pinning": bool(has_dep_pinning),
    }

    score = 20.0 * sum(1 for v in checks.values() if v)
    return round(score, 2), checks


def calculate_vitality(
    r: float,
    s: float,
    b: float,
    h: float,
) -> Tuple[float, Dict[str, Any]]:
    """Compute overall Vitality V (0 to 100).
    
    V = 0.35 R + 0.25 S + 0.15 B + 0.25 H.
    """
    v = 0.35 * r + 0.25 * s + 0.15 * b + 0.25 * h
    v = round(max(0.0, min(100.0, v)), 2)
    raw_inputs = {"R": r, "S": s, "B": b, "H": h, "V": v}
    return v, raw_inputs


def determine_badge(
    vitality: float,
    months_since_last_commit: Optional[float],
    is_archived: bool = False,
    link_confidence: float = 1.0,
    is_revived: bool = False,
) -> Tuple[str, Dict[str, Any]]:
    """Determine trust badge for a repository.
    
    - Healthy: V >= 70 and last commit within 12 months (and not archived).
    - Dormant: last commit is over 24 months ago, repo is archived, or V < 35.
    - Fragile: otherwise.
    - Unlinked: if no link of medium or higher confidence (< 0.65).
    - Revived marker: if an active fork exists (commits in last 6 months ahead of upstream).
    """
    raw_inputs = {
        "vitality": vitality,
        "months_since_last_commit": months_since_last_commit,
        "is_archived": is_archived,
        "link_confidence": link_confidence,
        "is_revived": is_revived,
    }

    # Unlinked if link confidence < 0.65 (no link of medium or higher)
    if link_confidence < 0.65:
        return "Unlinked", raw_inputs

    # Active fork mark
    if is_revived:
        return "Revived", raw_inputs

    # Healthy: V >= 70 and last commit within 12 months and not archived
    if (
        vitality >= 70.0
        and months_since_last_commit is not None
        and months_since_last_commit <= 12.0
        and not is_archived
    ):
        return "Healthy", raw_inputs

    # Dormant: last commit over 24 months, archived, or V < 35
    if (
        months_since_last_commit is None
        or months_since_last_commit > 24.0
        or is_archived
        or vitality < 35.0
    ):
        return "Dormant", raw_inputs

    # Fragile otherwise
    return "Fragile", raw_inputs

