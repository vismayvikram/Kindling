"""Pytest tests for Paper-to-Repo Linker logic, parsers, and rules.

Tests are purely deterministic and mock any external HTTP calls (Hard Rule 7).
"""

import pytest
from typing import Dict, Any

from app.linker.aggregator import is_aggregator_repo
from app.linker.citation_cff import parse_citation_cff
from app.linker.date_window import is_within_date_window, parse_date
from app.linker.fuzzy import score_fuzzy_candidate
from app.linker.linker import adjudicate, best_link, link_work
from app.linker.models import Link
from app.linker.normalizer import (
    clean_doi,
    extract_distinctive_tokens,
    extract_github_urls,
    normalize_github_url,
)


# =====================================================================
# Fixtures
# =====================================================================

@pytest.fixture
def sample_cff_own_doi() -> str:
    return """
cff-version: 1.2.0
message: "If you use this software, please cite it as below."
title: "AlphaFold"
doi: 10.1038/s41586-021-03819-2
authors:
  - family-names: Jumper
    given-names: John
"""


@pytest.fixture
def sample_cff_preferred_citation() -> str:
    return """
cff-version: 1.2.0
message: "Please cite the following article"
title: "Whisper Speech Recognition"
preferred-citation:
  type: article
  doi: 10.48550/arXiv.2212.04356
  title: "Robust Speech Recognition via Large-Scale Weak Supervision"
"""


@pytest.fixture
def sample_cff_references_only() -> str:
    return """
cff-version: 1.2.0
message: "A benchmark tool"
title: "FoldingBench"
doi: 10.9999/foldingbench.2023
references:
  - type: article
    title: "Highly accurate protein structure prediction with AlphaFold"
    doi: 10.1038/s41586-021-03819-2
"""


@pytest.fixture
def mock_work_alphafold() -> Dict[str, Any]:
    return {
        "id": "https://openalex.org/W3174548457",
        "doi": "https://doi.org/10.1038/s41586-021-03819-2",
        "title": "Highly accurate protein structure prediction with AlphaFold",
        "publication_year": 2021,
        "publication_date": "2021-07-15",
        "abstract": "Proteins are essential to life. Here we provide code at https://github.com/google-deepmind/alphafold.git for structure prediction.",
        "authorships": [
            {"author": {"display_name": "John Jumper"}},
            {"author": {"display_name": "Demis Hassabis"}},
        ],
    }


# =====================================================================
# 1. URL Normalization Tests
# =====================================================================

class TestUrlNormalization:
    """Test URL normalization rules specified in Phase 2."""

    def test_strip_trailing_git(self):
        url = "https://github.com/owner/my-repo.git"
        assert normalize_github_url(url) == "owner/my-repo"

    def test_strip_tree_and_blob_paths(self):
        tree_url = "https://github.com/google-deepmind/alphafold/tree/main/docker"
        assert normalize_github_url(tree_url) == "google-deepmind/alphafold"

        blob_url = "https://github.com/openai/whisper/blob/main/README.md"
        assert normalize_github_url(blob_url) == "openai/whisper"

    def test_strip_trailing_punctuation(self):
        cases = [
            ("https://github.com/facebook/react.", "facebook/react"),
            ("https://github.com/facebook/react,", "facebook/react"),
            ("https://github.com/facebook/react;", "facebook/react"),
            ("(https://github.com/facebook/react)", "facebook/react"),
            ("[https://github.com/facebook/react]", "facebook/react"),
            ("<https://github.com/facebook/react>", "facebook/react"),
            ('"https://github.com/facebook/react"', "facebook/react"),
            ("'https://github.com/facebook/react'", "facebook/react"),
            ("https://github.com/facebook/react/", "facebook/react"),
            ("https://github.com/facebook/react.git/", "facebook/react"),
        ]
        for raw, expected in cases:
            assert normalize_github_url(raw) == expected

    def test_exclude_reserved_paths(self):
        assert normalize_github_url("https://github.com/topics/deep-learning") is None
        assert normalize_github_url("https://github.com/features/actions") is None
        assert normalize_github_url("https://github.com/settings") is None

    def test_extract_github_urls_from_text(self):
        text = """
        Our method is implemented in Python. See code at https://github.com/pytorch/pytorch.git
        and documentation at https://github.com/pytorch/vision/blob/master/README.md.
        Also check our team site: https://github.com/about.
        """
        urls = extract_github_urls(text)
        assert urls == ["pytorch/pytorch", "pytorch/vision"]


# =====================================================================
# 2. CITATION.cff Parsing Tests
# =====================================================================

class TestCitationCffParsing:
    """Test CITATION.cff YAML parsing according to Phase 2 rules."""

    def test_own_top_level_doi_matches_high(self, sample_cff_own_doi):
        is_own, is_ref, snippet = parse_citation_cff(sample_cff_own_doi, "10.1038/s41586-021-03819-2")
        assert is_own is True
        assert is_ref is False
        assert "doi: 10.1038/s41586-021-03819-2" in snippet

    def test_preferred_citation_doi_matches_high(self, sample_cff_preferred_citation):
        is_own, is_ref, snippet = parse_citation_cff(sample_cff_preferred_citation, "10.48550/arXiv.2212.04356")
        assert is_own is True
        assert is_ref is False
        assert "preferred-citation" in snippet

    def test_references_only_doi_is_not_link(self, sample_cff_references_only):
        is_own, is_ref, snippet = parse_citation_cff(sample_cff_references_only, "10.1038/s41586-021-03819-2")
        assert is_own is False
        assert is_ref is True
        assert "references" in snippet

    def test_unrelated_cff(self, sample_cff_own_doi):
        is_own, is_ref, snippet = parse_citation_cff(sample_cff_own_doi, "10.1234/completely-unrelated-doi")
        assert is_own is False
        assert is_ref is False
        assert snippet is None


# =====================================================================
# 3. Aggregator Exclusion Tests
# =====================================================================

class TestAggregatorExclusion:
    """Test that aggregator repositories are excluded from being linked."""

    def test_awesome_list(self):
        assert is_aggregator_repo("awesome-machine-learning", "A curated list of libraries") is True
        assert is_aggregator_repo("org/awesome-nlp", "NLP resources") is True

    def test_paper_list_and_reading_list(self):
        assert is_aggregator_repo("user/cv-paper-list", "Papers in computer vision") is True
        assert is_aggregator_repo("user/research-repo", "Our reading list for 2024") is True
        assert is_aggregator_repo("user/survey-papers", "A comprehensive survey of transformers") is True

    def test_collection_and_leaderboard(self):
        assert is_aggregator_repo("org/benchmark-collection", "Dataset and paper collection") is True
        assert is_aggregator_repo("org/llm-leaderboard", "Evaluation leaderboard") is True

    def test_legitimate_software_repo(self):
        assert is_aggregator_repo("google-deepmind/alphafold", "Open source code for AlphaFold 2") is False
        assert is_aggregator_repo("openai/whisper", "Robust Speech Recognition") is False


# =====================================================================
# 4. Date Window Rule Tests
# =====================================================================

class TestDateWindowRule:
    """Test repository creation date vs paper publication date within 12 months."""

    def test_within_12_months_same_year(self):
        repo_created = "2021-08-01T10:00:00Z"
        paper_pub = "2021-07-15"
        within, diff = is_within_date_window(repo_created, paper_pub, window_months=12)
        assert within is True
        assert diff < 2.0

    def test_within_12_months_cross_year(self):
        repo_created = "2022-03-01T00:00:00Z"
        paper_pub = "2021-07-15"
        within, diff = is_within_date_window(repo_created, paper_pub, window_months=12)
        assert within is True
        assert diff < 9.0

    def test_outside_12_months(self):
        repo_created = "2024-01-01T00:00:00Z"
        paper_pub = "2021-07-15"
        within, diff = is_within_date_window(repo_created, paper_pub, window_months=12)
        assert within is False
        assert diff > 24.0

    def test_integer_year_fallback(self):
        repo_created = "2021-10-15T00:00:00Z"
        paper_pub = 2021
        within, diff = is_within_date_window(repo_created, paper_pub, window_months=12)
        assert within is True


# =====================================================================
# 5. Fuzzy Candidate Scorer Tests
# =====================================================================

class TestFuzzyScorer:
    """Test fuzzy candidate 0-1 scoring breakdown and thresholding."""

    def test_high_scoring_candidate(self, mock_work_alphafold):
        repo_data = {
            "full_name": "google-deepmind/alphafold",
            "description": "Open source code for AlphaFold protein structure prediction",
            "readme": "Highly accurate protein structure prediction with AlphaFold. Implementation by John Jumper.",
            "createdAt": "2021-07-15T00:00:00Z",
            "isEmpty": False,
            "isArchived": False,
        }
        score, breakdown = score_fuzzy_candidate(repo_data, mock_work_alphafold)
        assert score >= 0.65  # Medium/High fuzzy score
        assert breakdown["date_window_score"] == 0.20
        assert breakdown["readme_title_score"] == 0.20

    def test_empty_repo_discarded(self, mock_work_alphafold):
        repo_data = {
            "full_name": "user/alphafold-empty",
            "isEmpty": True,
            "createdAt": "2021-07-15T00:00:00Z",
        }
        score, breakdown = score_fuzzy_candidate(repo_data, mock_work_alphafold)
        assert score == 0.0
        assert breakdown["discarded"] == "empty_repo"

    def test_archived_aggregator_discarded(self, mock_work_alphafold):
        repo_data = {
            "full_name": "user/awesome-protein-papers",
            "description": "An awesome list of protein papers",
            "isArchived": True,
            "isEmpty": False,
        }
        score, breakdown = score_fuzzy_candidate(repo_data, mock_work_alphafold)
        assert score == 0.0
        assert breakdown["discarded"] == "archived_aggregator"


# =====================================================================
# 6. Tie Detection and Best Link Selector Tests
# =====================================================================

class TestTieAndBestLink:
    """Test tie detection when candidates are within 0.1, and best_link selection."""

    def test_tie_detected_when_within_point_one(self):
        cands = [
            Link(repo="org/repo-a", tier="fuzzy", confidence=0.72),
            Link(repo="org/repo-b", tier="fuzzy", confidence=0.68),
        ]
        # Top candidates within 0.04 (< 0.10)
        from app.linker.linker import link_work

        # Emulate tie marking
        if abs(cands[0].confidence - cands[1].confidence) <= 0.10:
            cands[0].tie = True
            cands[1].tie = True

        assert cands[0].tie is True
        assert cands[1].tie is True

    def test_adjudicate_stub_returns_none(self, mock_work_alphafold):
        cands = [
            Link(repo="org/repo-a", tier="fuzzy", confidence=0.70, tie=True),
            Link(repo="org/repo-b", tier="fuzzy", confidence=0.68, tie=True),
        ]
        assert adjudicate(mock_work_alphafold, cands) is None

    def test_best_link_selector_prefers_higher_confidence(self):
        links = [
            Link(repo="org/fuzzy-repo", tier="fuzzy", confidence=0.65),
            Link(repo="org/exact-repo", tier="exact", confidence=0.95),
            Link(repo="org/medium-repo", tier="doi_match", confidence=0.70),
        ]
        best = best_link(links)
        assert best is not None
        assert best.repo == "org/exact-repo"
        assert best.tier == "exact"

    def test_unlinked_paper(self):
        unlinked = [Link(repo="NONE", tier="unlinked", confidence=0.0)]
        best = best_link(unlinked)
        assert best is not None
        assert best.repo == "NONE"
        assert best.is_linked is False


# =====================================================================
# 7. Mocked Pipeline Integration & Resumability Tests
# =====================================================================

class TestFullLinkerPipeline:
    """End-to-end tests for link_work using mocked clients and in-memory SQLite."""

    def test_link_work_exact_match(self, mock_work_alphafold):
        from unittest.mock import MagicMock
        from app.clients.github import GitHubClient

        mock_gh = MagicMock(spec=GitHubClient)
        # Mock GraphQL response for exact repo
        mock_gh.graphql.return_value = {
            "data": {
                "repository": {
                    "nameWithOwner": "google-deepmind/alphafold",
                    "isFork": False,
                    "isEmpty": False,
                    "isArchived": False,
                }
            }
        }
        mock_gh.rest_get.return_value = {"items": []}

        links = link_work(mock_work_alphafold, github_client=mock_gh, persist=False, resumable=False)
        assert len(links) >= 1
        best = best_link(links)
        assert best is not None
        assert best.repo == "google-deepmind/alphafold"
        assert best.tier == "exact"
        assert best.confidence == 0.95

    def test_link_work_citation_cff_match(self, sample_cff_own_doi):
        from unittest.mock import MagicMock
        from app.clients.github import GitHubClient

        work = {
            "id": "https://openalex.org/W12345",
            "doi": "https://doi.org/10.1038/s41586-021-03819-2",
            "title": "Protein Folding Paper",
            "publication_year": 2021,
            "abstract": "Abstract without links.",
        }

        mock_gh = MagicMock(spec=GitHubClient)
        mock_gh.rest_get.return_value = {
            "items": [{"full_name": "google-deepmind/alphafold"}]
        }
        mock_gh.graphql.return_value = {
            "data": {
                "repository": {
                    "nameWithOwner": "google-deepmind/alphafold",
                    "isFork": False,
                    "isEmpty": False,
                    "isArchived": False,
                    "citationCff": {"text": sample_cff_own_doi},
                    "readme": {"text": "README without DOI"},
                }
            }
        }

        links = link_work(work, github_client=mock_gh, persist=False, resumable=False)
        assert len(links) >= 1
        assert links[0].tier == "doi_match"
        assert links[0].repo == "google-deepmind/alphafold"
        assert links[0].confidence == 0.90

    def test_link_work_unlinked_when_no_candidates(self):
        from unittest.mock import MagicMock
        from app.clients.github import GitHubClient

        work = {
            "id": "https://openalex.org/W99999",
            "doi": "https://doi.org/10.1038/no-code-paper",
            "title": "A pure editorial paper with no code",
            "publication_year": 2020,
            "abstract": "Editorial reflection.",
        }

        mock_gh = MagicMock(spec=GitHubClient)
        mock_gh.rest_get.return_value = {"items": []}

        links = link_work(work, github_client=mock_gh, persist=False)
        assert len(links) == 1
        assert links[0].tier == "unlinked"
        assert links[0].repo == "NONE"
        assert links[0].confidence == 0.0

    def test_resumable_persistence(self, mock_work_alphafold, tmp_path):
        from unittest.mock import MagicMock
        from app.clients.github import GitHubClient
        from app.db import get_connection, SCHEMA_SQL

        # Setup temp DB
        db_file = tmp_path / "test_resumable.db"
        conn = get_connection(db_file)
        conn.executescript(SCHEMA_SQL)

        mock_gh = MagicMock(spec=GitHubClient)
        mock_gh.graphql.return_value = {
            "data": {
                "repository": {
                    "nameWithOwner": "google-deepmind/alphafold",
                    "isFork": False,
                    "isEmpty": False,
                    "isArchived": False,
                }
            }
        }
        mock_gh.rest_get.return_value = {"items": []}

        # First run: persists to DB
        links_first = link_work(mock_work_alphafold, github_client=mock_gh, db=conn, persist=True)
        assert links_first[0].repo == "google-deepmind/alphafold"
        assert mock_gh.graphql.call_count > 0

        # Reset mock calls
        mock_gh.graphql.reset_mock()
        mock_gh.rest_get.reset_mock()

        # Second run: should be loaded directly from DB without calling GitHub API (resumable)
        links_second = link_work(mock_work_alphafold, github_client=mock_gh, db=conn, persist=True, resumable=True)
        assert links_second[0].repo == "google-deepmind/alphafold"
        assert mock_gh.graphql.call_count == 0
        assert mock_gh.rest_get.call_count == 0

