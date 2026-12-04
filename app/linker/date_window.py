"""Date window calculation for linking validation."""

from datetime import date, datetime
from typing import Any, Optional, Tuple


def parse_date(value: Any) -> Optional[datetime]:
    """Parse various date formats (ISO string, date, int year) to datetime."""
    if value is None:
        return None

    if isinstance(value, datetime):
        return value

    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)

    if isinstance(value, int):
        # Treated as a publication year
        if 1900 <= value <= 2100:
            return datetime(value, 7, 1)  # Mid-year approximation
        return None

    if isinstance(value, str):
        val = value.strip()
        # ISO timestamp e.g. 2021-07-15T12:34:56Z
        if "T" in val:
            try:
                # Remove trailing Z for fromisoformat compatibility
                clean_iso = val.replace("Z", "+00:00")
                return datetime.fromisoformat(clean_iso).replace(tzinfo=None)
            except Exception:
                pass

        # YYYY-MM-DD
        try:
            parts = val.split("-")
            if len(parts) == 3:
                return datetime(int(parts[0]), int(parts[1]), int(parts[2]))
            elif len(parts) == 2:
                return datetime(int(parts[0]), int(parts[1]), 1)
            elif len(parts) == 1 and parts[0].isdigit() and len(parts[0]) == 4:
                return datetime(int(parts[0]), 7, 1)
        except Exception:
            pass

    return None


def is_within_date_window(
    repo_created_at: Any,
    paper_pub_date: Any,
    window_months: int = 12,
) -> Tuple[bool, float]:
    """Check if repository creation date is within window_months of paper publication date.
    
    Returns:
        (within_window, diff_months)
        
        diff_months is the absolute difference in approximate months (days / 30.4375).
        If either date cannot be parsed, returns (False, float('inf')).
    """
    repo_dt = parse_date(repo_created_at)
    paper_dt = parse_date(paper_pub_date)

    if repo_dt is None or paper_dt is None:
        return False, float("inf")

    delta_days = abs((repo_dt - paper_dt).days)
    diff_months = delta_days / 30.4375

    within = diff_months <= float(window_months)
    return within, diff_months
