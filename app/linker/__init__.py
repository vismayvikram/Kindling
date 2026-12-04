"""Paper-to-repo linker package (Phase 2)."""

from app.linker.models import Link
from app.linker.normalizer import (
    clean_doi,
    extract_distinctive_tokens,
    extract_github_urls,
    normalize_github_url,
)
from app.linker.aggregator import is_aggregator_repo
from app.linker.citation_cff import parse_citation_cff
from app.linker.date_window import is_within_date_window
from app.linker.fuzzy import score_fuzzy_candidate
from app.linker.linker import adjudicate, best_link, link_work

__all__ = [
    "Link",
    "link_work",
    "best_link",
    "adjudicate",
    "normalize_github_url",
    "extract_github_urls",
    "clean_doi",
    "extract_distinctive_tokens",
    "is_aggregator_repo",
    "parse_citation_cff",
    "is_within_date_window",
    "score_fuzzy_candidate",
]
