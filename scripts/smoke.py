"""Smoke test script for Kindling foundations.

Fetches one known DOI (10.1038/s41586-021-03819-2) and one known repo (google-deepmind/alphafold),
prints key fields, repeats the calls to verify cache hits, and prints OpenAlex remaining budget.
"""

import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.cache import default_cache, normalize_cache_key
from app.clients.github import GitHubClient
from app.clients.openalex import OpenAlexClient, reconstruct_abstract


def format_budget(status: dict) -> str:
    rl = status.get("rate_limit", {})
    usd = rl.get("daily_remaining_usd")
    credits_rem = rl.get("credits_remaining")
    if usd is not None:
        return f"${usd:.4f} USD ({credits_rem} credits remaining)"
    return str(rl)


def main() -> None:
    print("=" * 70)
    print("KINDLING SMOKE TEST - PHASE 1 FOUNDATIONS")
    print("=" * 70)

    openalex = OpenAlexClient()
    github = GitHubClient()

    # 1. Check initial OpenAlex budget
    print("\n[1/5] Checking initial OpenAlex rate limit status...")
    rl_before = openalex.rate_limit_status()
    print(f"OpenAlex budget before: {format_budget(rl_before)}")

    # 2. Fetch known DOI
    test_doi = "10.1038/s41586-021-03819-2"
    print(f"\n[2/5] Fetching known DOI: {test_doi} ...")
    work_1 = openalex.get_work_by_doi(test_doi)
    abstract = reconstruct_abstract(work_1.get("abstract_inverted_index"))
    preview = (abstract[:120] + "...") if abstract else "N/A"

    print("  Title:           ", work_1.get("title"))
    print("  Publication Year:", work_1.get("publication_year"))
    print("  Cited By Count:  ", work_1.get("cited_by_count"))
    print("  Open Access URL: ", work_1.get("open_access", {}).get("oa_url"))
    print("  Abstract Preview:", preview)

    # 3. Fetch known repo
    test_repo = "google-deepmind/alphafold"
    print(f"\n[3/5] Fetching known GitHub repo: {test_repo} ...")
    repo_1 = github.rest_get(f"/repos/{test_repo}")

    print("  Full Name:       ", repo_1.get("full_name"))
    print("  Default Branch:  ", repo_1.get("default_branch"))
    print("  License:         ", (repo_1.get("license") or {}).get("spdx_id"))
    print("  Archived:        ", repo_1.get("archived"))
    print("  Description:     ", repo_1.get("description"))

    # 4. Repeat same calls to verify cache hits
    print("\n[4/5] Repeating same requests to verify cache hits...")
    work_2 = openalex.get_work_by_doi(test_doi)
    if openalex.last_request_cached:
        print("  [OpenAlex] cache hit: True (Served from local SQLite api_cache)")
    else:
        print("  [OpenAlex] cache hit: FALSE")

    repo_2 = github.rest_get(f"/repos/{test_repo}")
    if github.last_request_cached:
        print("  [GitHub] cache hit: True (Served from local SQLite api_cache)")
    else:
        print("  [GitHub] cache hit: FALSE")

    # 5. Check final OpenAlex budget
    print("\n[5/5] Checking final OpenAlex rate limit status...")
    rl_after = openalex.rate_limit_status()
    print(f"OpenAlex budget before: {format_budget(rl_before)}")
    print(f"OpenAlex budget after:  {format_budget(rl_after)}")

    print("\n" + "=" * 70)
    print("SMOKE TEST COMPLETED SUCCESSFULLY.")
    print("=" * 70)


if __name__ == "__main__":
    main()
