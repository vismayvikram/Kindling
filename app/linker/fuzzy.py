"""Fuzzy matching candidate scoring and filtering."""

import re
from typing import Any, Dict, List, Optional, Set, Tuple

from app.linker.aggregator import is_aggregator_repo
from app.linker.date_window import is_within_date_window
from app.linker.normalizer import extract_distinctive_tokens


def extract_author_surnames(authorships: Optional[List[Dict[str, Any]]]) -> List[str]:
    """Extract author surnames and normalized names from OpenAlex authorships."""
    if not authorships:
        return []

    surnames: List[str] = []
    seen: Set[str] = set()

    for item in authorships:
        author = item.get("author") or {}
        display_name = author.get("display_name", "")
        if not display_name:
            continue

        parts = display_name.strip().split()
        if parts:
            surname = parts[-1].lower()
            surname_clean = re.sub(r'[^a-z0-9]', '', surname)
            if len(surname_clean) >= 3 and surname_clean not in seen:
                seen.add(surname_clean)
                surnames.append(surname_clean)

    return surnames


def score_fuzzy_candidate(
    repo_data: Dict[str, Any],
    work_data: Dict[str, Any],
) -> Tuple[float, Dict[str, Any]]:
    """Score a candidate repository from 0.0 to 1.0 based on fuzzy evidence.
    
    Exclusions:
    - Empty repos -> discarded (0.0)
    - Archived aggregator repos -> discarded (0.0)
    
    Formula components:
    - Title-token overlap with repo name, description, README: up to 0.35
    - Owner or contributor names vs author names: up to 0.25
    - Creation date within 12 months of publication: up to 0.20
    - README mentions paper title: up to 0.20
    
    Returns:
        (total_score, breakdown_dict)
    """
    full_name = repo_data.get("full_name") or repo_data.get("nameWithOwner") or ""
    repo_name = full_name.split("/")[-1] if "/" in full_name else full_name
    owner = full_name.split("/")[0] if "/" in full_name else ""
    description = repo_data.get("description") or ""
    readme = repo_data.get("readme") or ""
    created_at = repo_data.get("createdAt")
    is_empty = repo_data.get("isEmpty", False)
    is_archived = repo_data.get("isArchived", False)

    # Exclusions
    if is_empty:
        return 0.0, {"discarded": "empty_repo", "reason": "Repository is empty"}

    if is_archived and is_aggregator_repo(full_name, description):
        return 0.0, {"discarded": "archived_aggregator", "reason": "Archived aggregator repository"}

    title = work_data.get("title") or ""
    pub_date = work_data.get("publication_date") or work_data.get("publication_year")
    authorships = work_data.get("authorships") or []

    # 1. Title token overlap (max 0.35)
    title_tokens = extract_distinctive_tokens(title)
    matched_tokens: List[str] = []
    token_score = 0.0

    combined_repo_text = f"{full_name} {description} {readme[:5000]}".lower()

    if title_tokens:
        for tok in title_tokens:
            if tok in combined_repo_text:
                matched_tokens.append(tok)
        overlap_ratio = len(matched_tokens) / len(title_tokens)
        token_score = overlap_ratio * 0.35
        # Bonus if repo name directly contains a key title token
        if any(tok in repo_name.lower() for tok in title_tokens):
            token_score = min(0.35, token_score + 0.05)
    else:
        overlap_ratio = 0.0

    # 2. Owner vs author match (max 0.25)
    author_surnames = extract_author_surnames(authorships)
    author_match_score = 0.0
    matched_author: Optional[str] = None

    owner_clean = re.sub(r'[^a-z0-9]', '', owner.lower())
    for sname in author_surnames:
        if sname in owner_clean or owner_clean in sname:
            author_match_score = 0.25
            matched_author = sname
            break
        elif sname in combined_repo_text:
            # Author mentioned in description or top of README
            if author_match_score < 0.10:
                author_match_score = 0.10
                matched_author = sname

    # 3. Creation date within 12 months (max 0.20)
    date_score = 0.0
    within_12m, diff_months = is_within_date_window(created_at, pub_date, window_months=12)
    if within_12m:
        date_score = 0.20
    elif diff_months <= 24.0:
        date_score = 0.05

    # 4. README mentions title (max 0.20)
    readme_title_score = 0.0
    clean_title = re.sub(r'[^a-z0-9\s]', '', title.lower()).strip()
    clean_readme = re.sub(r'[^a-z0-9\s]', '', readme[:10000].lower()).strip()

    if clean_title and clean_title in clean_readme:
        readme_title_score = 0.20
    elif len(title_tokens) >= 3:
        # Check if at least 3 distinctive tokens appear together
        distinctive_count = sum(1 for t in title_tokens if t in clean_readme)
        if distinctive_count >= len(title_tokens) * 0.75:
            readme_title_score = 0.15

    total_score = round(token_score + author_match_score + date_score + readme_title_score, 3)

    # Discard rule: A repo with no author match created > 24 months after publication
    # is a downstream project, tutorial, or clone, not the paper's own codebase.
    if author_match_score == 0.0 and diff_months > 24.0:
        total_score = min(total_score, 0.35)

    total_score = min(1.0, max(0.0, total_score))

    breakdown = {
        "title_overlap_score": round(token_score, 3),
        "matched_tokens": matched_tokens,
        "total_distinctive_tokens": len(title_tokens),
        "author_match_score": round(author_match_score, 3),
        "matched_author": matched_author,
        "date_window_score": round(date_score, 3),
        "diff_months": round(diff_months, 1) if diff_months != float("inf") else None,
        "readme_title_score": round(readme_title_score, 3),
        "total_score": total_score,
    }

    return total_score, breakdown
