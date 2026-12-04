"""Aggregator repository detection rules."""

import re
from typing import Optional, Set

# Aggregator keywords indicating collections, surveys, lists, datasets, tutorials, or leaderboards
AGGREGATOR_PATTERNS = [
    r"\bawesome\b",
    r"\bpaper[-_\s]*list\b",
    r"\bpapers[-_\s]*list\b",
    r"\breading[-_\s]*list\b",
    r"\breading[-_\s]*group\b",
    r"\bpaper[-_\s]*reading\b",
    r"\bpaper[-_\s]*presentation\b",
    r"\bpresentations?\b",
    r"\bsurveys?\b",
    r"\bcollections?\b",
    r"\bleaderboards?\b",
    r"\bcurated[-_\s]*list\b",
    r"\blist[-_\s]*of[-_\s]*papers\b",
    r"\bbenchmark[-_\s]*collection\b",
    r"\btutorials?\b",
    r"\bgallery\b",
    r"\bresources?\b",
    r"\bnotes\b",
    r"[-_]data\b",
    r"\bdata[-_]",
    r"\bdatasets?\b",
    r"\btrackers?\b",
    r"\btracking\b",
    r"\bseminars?\b",
    r"\blectures?\b",
    r"\bcourses?\b",
    r"\breproductions?\b",
    r"\breproduce\b",
    r"\bassignments?\b",
]

COMPILED_AGGREGATOR_RE = [re.compile(p, re.IGNORECASE) for p in AGGREGATOR_PATTERNS]


def is_aggregator_repo(repo_name: str, description: Optional[str] = None) -> bool:
    """Check if repository is an aggregator/collection based on name or description.
    
    Returns True if the repository is an aggregator (names or descriptions containing
    awesome, paper list, reading list, survey, collection, leaderboard, etc.).
    """
    text_to_check = f"{repo_name} {description or ''}".lower()

    for pattern in COMPILED_AGGREGATOR_RE:
        if pattern.search(text_to_check):
            return True

    return False
