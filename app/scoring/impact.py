"""Deterministic pure functions for paper impact, Neglect Gap, and difficulty (Module C).

All functions are pure, deterministic, and return their score alongside raw inputs.
"""

import math
from typing import Any, Dict, List, Optional, Tuple, Union


def get_two_year_citation_count(
    counts_by_year: Optional[List[Dict[str, Any]]],
    target_years: Optional[List[int]] = None,
) -> int:
    """Sum citations received in the specified 2-year window (or the two most recent recorded years)."""
    if not counts_by_year:
        return 0

    if target_years is None:
        years = [item.get("year") for item in counts_by_year if item.get("year") is not None]
        if not years:
            return 0
        max_year = max(years)
        target_years = [max_year - 1, max_year]

    target_set = set(target_years)
    total = 0
    for item in counts_by_year:
        if item.get("year") in target_set:
            total += int(item.get("cited_by_count", 0) or 0)
    return total


def calculate_cohort_momentum_percentiles(
    works_counts_by_year: List[Optional[List[Dict[str, Any]]]],
    target_years: Optional[List[int]] = None,
) -> List[float]:
    """Compute citation momentum percentile (0 to 100) for each work within a cohort.
    
    The percentile is calculated from citations received in the last two years.
    """
    n = len(works_counts_by_year)
    if n == 0:
        return []
    if n == 1:
        return [50.0]

    # Find the target 2-year window across the entire cohort if not specified
    if target_years is None:
        all_years: List[int] = []
        for cby in works_counts_by_year:
            if cby:
                for item in cby:
                    yr = item.get("year")
                    if yr is not None:
                        all_years.append(yr)
        if all_years:
            max_yr = max(all_years)
            target_years = [max_yr - 1, max_yr]
        else:
            target_years = []

    two_yr_counts = [
        get_two_year_citation_count(cby, target_years=target_years)
        for cby in works_counts_by_year
    ]

    percentiles: List[float] = []
    for count in two_yr_counts:
        strictly_less = sum(1 for c in two_yr_counts if c < count)
        equal = sum(1 for c in two_yr_counts if c == count)
        pct = ((strictly_less + 0.5 * equal) / n) * 100.0
        percentiles.append(round(pct, 2))

    return percentiles


def calculate_momentum_percentile(
    target_counts: Optional[List[Dict[str, Any]]],
    cohort_counts: List[Optional[List[Dict[str, Any]]]],
    target_years: Optional[List[int]] = None,
) -> Tuple[float, Dict[str, Any]]:
    """Compute momentum percentile for a single work relative to a cohort."""
    if not cohort_counts:
        return 50.0, {"target_2yr_citations": 0, "cohort_size": 0, "momentum": 50.0}

    all_counts = [target_counts] + cohort_counts
    pcts = calculate_cohort_momentum_percentiles(all_counts, target_years=target_years)
    target_pct = pcts[0]

    raw_inputs = {
        "target_2yr_citations": get_two_year_citation_count(target_counts, target_years=target_years),
        "cohort_size": len(cohort_counts),
        "momentum": target_pct,
    }
    return target_pct, raw_inputs


def calculate_impact(
    citation_normalized_percentile: float,
    momentum_percentile: float,
) -> Tuple[float, Dict[str, Any]]:
    """Compute Impact I (0 to 100).
    
    I = 0.5 x citation-normalized percentile + 0.5 x momentum percentile.
    """
    i = 0.5 * citation_normalized_percentile + 0.5 * momentum_percentile
    i = round(max(0.0, min(100.0, i)), 2)
    raw_inputs = {
        "citation_normalized_percentile": citation_normalized_percentile,
        "momentum_percentile": momentum_percentile,
        "I": i,
    }
    return i, raw_inputs


def calculate_neglect_gap(
    impact_score: float,
    vitality_score: float,
    link_confidence: float,
) -> Tuple[float, Dict[str, Any]]:
    """Compute Neglect Gap G.
    
    G = I x (1 - V/100) x L, where L is the link factor:
    - 1.0 for high confidence (>= 0.85)
    - 0.7 for medium confidence (0.65 to 0.85)
    - 0.0 for low confidence / unlinked (< 0.65)
    """
    if link_confidence >= 0.85:
        l_factor = 1.0
        tier = "high"
    elif link_confidence >= 0.65:
        l_factor = 0.7
        tier = "medium"
    else:
        l_factor = 0.0
        tier = "low"

    if l_factor == 0.0:
        g = 0.0
    else:
        g = impact_score * (1.0 - (vitality_score / 100.0)) * l_factor
        g = round(max(0.0, min(100.0, g)), 2)

    raw_inputs = {
        "impact": impact_score,
        "vitality": vitality_score,
        "link_confidence": link_confidence,
        "link_tier": tier,
        "link_factor_L": l_factor,
        "gap": g,
    }
    return g, raw_inputs


def calculate_difficulty(
    language_bytes: int,
    has_tests: bool,
    has_ci: bool,
) -> Tuple[str, Dict[str, Any]]:
    """Compute Difficulty (easy, medium, hard).
    
    Heuristic from total language bytes:
    - < 200 KB easy (level 0)
    - up to 2 MB medium (level 1)
    - above 2 MB hard (level 2)
    Adjusted down a level if tests and CI exist, and up if neither does.
    """
    kb = 1024
    mb = 1024 * 1024

    if language_bytes < 200 * kb:
        base_level = 0
        base_label = "easy"
    elif language_bytes <= 2 * mb:
        base_level = 1
        base_label = "medium"
    else:
        base_level = 2
        base_label = "hard"

    level = base_level
    if has_tests and has_ci:
        level = max(0, level - 1)
    elif (not has_tests) and (not has_ci):
        level = min(2, level + 1)

    labels = {0: "easy", 1: "medium", 2: "hard"}
    final_label = labels[level]

    raw_inputs = {
        "language_bytes": language_bytes,
        "has_tests": bool(has_tests),
        "has_ci": bool(has_ci),
        "base_difficulty": base_label,
        "adjusted_difficulty": final_label,
    }
    return final_label, raw_inputs


def calculate_board_ranking_key(gap: float, depend_count: int = 0) -> float:
    """Compute Orphan Board ranking key: G x (1 + 0.1 x log2(1 + depend_count))."""
    key = gap * (1.0 + 0.1 * math.log2(1.0 + max(0, depend_count)))
    return round(key, 4)

