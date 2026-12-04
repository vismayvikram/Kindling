"""Cohort ingestion script (Phase 3).

Usage:
    python scripts/ingest_cohort.py --field bioinformatics --limit 250 --resume
    python scripts/ingest_cohort.py --field climate_science --limit 250 --resume
    python scripts/ingest_cohort.py --lookup-only

Pulls top-cited works with DOIs (2014 to 2022) for a field from OpenAlex,
runs the linker, scores linked repos, and writes everything to SQLite.
Checkpoints progress, is idempotent, checks OpenAlex budget and GitHub
remaining points, and stops gracefully when either is low.
"""

import argparse
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.clients.base import ClientError, RateLimitError
from app.clients.github import GitHubClient
from app.clients.openalex import OpenAlexClient, clean_doi
from app.db import get_connection, init_db
from app.linker.linker import best_link, link_work
from app.scoring.impact import calculate_cohort_momentum_percentiles
from app.scoring.service import score_and_persist_impact, score_and_persist_repo

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("kindling.ingest")

FIELD_DEFINITIONS: Dict[str, Dict[str, Any]] = {
    "bioinformatics": {
        "display_name": "Bioinformatics",
        "topic_id": "T10887",
        "topic_name": "Bioinformatics and Genomic Networks",
        "subfield_id": "1312",
        "subfield_name": "Molecular Biology",
        "field_id": "13",
        "field_name": "Biochemistry, Genetics and Molecular Biology",
        "filter": "primary_topic.id:T10887,from_publication_date:2014-01-01,to_publication_date:2022-12-31,has_doi:true",
    },
    "climate_science": {
        "display_name": "Climate Science",
        "topic_id": "T10029",
        "topic_name": "Climate variability and models",
        "subfield_id": "2306",
        "subfield_name": "Global and Planetary Change",
        "field_id": "23",
        "field_name": "Environmental Science",
        "filter": "primary_topic.id:T10029,from_publication_date:2014-01-01,to_publication_date:2022-12-31,has_doi:true",
    },
}

# Aliases
FIELD_DEFINITIONS["bio"] = FIELD_DEFINITIONS["bioinformatics"]
FIELD_DEFINITIONS["climate"] = FIELD_DEFINITIONS["climate_science"]


def print_field_lookup() -> None:
    """Print the verified OpenAlex topic and subfield IDs for confirmation."""
    print("=" * 80)
    print("OPENALEX TOPIC & SUBFIELD IDS CONFIRMATION")
    print("=" * 80)
    for key, fdef in [("bioinformatics", FIELD_DEFINITIONS["bioinformatics"]), ("climate_science", FIELD_DEFINITIONS["climate_science"])]:
        print(f"Field:    {fdef['display_name']} ({key})")
        print(f"  Topic:    {fdef['topic_id']} ({fdef['topic_name']})")
        print(f"  Subfield: {fdef['subfield_id']} ({fdef['subfield_name']})")
        print(f"  Field:    {fdef['field_id']} ({fdef['field_name']})")
        print(f"  Filter:   {fdef['filter']}")
        print("-" * 80)
    print("=" * 80)


def check_api_budgets(oa: OpenAlexClient, gh: GitHubClient) -> Tuple[bool, str]:
    """Check remaining budgets on OpenAlex and GitHub. Returns (is_ok, reason)."""
    # 1. OpenAlex budget check
    try:
        oa_status = oa.rate_limit_status()
        rate_limit_info = oa_status.get("rate_limit", {})
        daily_remaining_usd = rate_limit_info.get("daily_remaining_usd")
        credits_remaining = rate_limit_info.get("credits_remaining")

        if daily_remaining_usd is not None and daily_remaining_usd < 0.02:
            return False, f"OpenAlex daily budget nearly exhausted: ${daily_remaining_usd:.4f} remaining"
        if credits_remaining is not None and credits_remaining < 30:
            return False, f"OpenAlex credits nearly exhausted: {credits_remaining} credits remaining"
    except Exception as e:
        logger.debug(f"OpenAlex budget check warning: {e}")

    # 2. GitHub rate limit check
    try:
        gh_status = gh.rest_get("/rate_limit", use_cache=False)
        resources = gh_status.get("resources", {})
        core_rem = resources.get("core", {}).get("remaining", 5000)
        graphql_rem = resources.get("graphql", {}).get("remaining", 5000)

        if core_rem < 30:
            return False, f"GitHub REST core rate limit low: {core_rem} points remaining"
        if graphql_rem < 30:
            return False, f"GitHub GraphQL rate limit low: {graphql_rem} points remaining"
    except Exception as e:
        logger.debug(f"GitHub rate limit check warning: {e}")

    return True, "Budgets healthy"


def fetch_cohort_works(
    oa: OpenAlexClient,
    field_filter: str,
    limit: int = 250,
) -> List[Dict[str, Any]]:
    """Fetch top-cited works from OpenAlex matching the filter up to limit."""
    logger.info(f"Fetching top {limit} works from OpenAlex (filter: {field_filter})...")
    works: List[Dict[str, Any]] = []
    per_page = min(100, limit)
    cursor = "*"

    while len(works) < limit:
        needed = limit - len(works)
        current_per_page = min(100, needed)

        params = {
            "filter": field_filter,
            "sort": "cited_by_count:desc",
            "per_page": current_per_page,
            "cursor": cursor,
        }
        res = oa._request("GET", "/works", params=params)
        results = res.get("results") or []
        if not results:
            break

        works.extend(results)
        logger.info(f"Fetched {len(works)}/{limit} works...")

        cursor = res.get("meta", {}).get("next_cursor")
        if not cursor:
            break

    return works[:limit]


def get_already_processed_works(conn) -> set:
    """Return set of work IDs that have already been scored in the impact table."""
    cur = conn.execute(
        """
        SELECT w.openalex_id, w.doi
        FROM works w
        JOIN impact i ON w.id = i.work_id;
        """
    )
    processed = set()
    for row in cur.fetchall():
        if row["openalex_id"]:
            processed.add(row["openalex_id"])
        if row["doi"]:
            processed.add(clean_doi(row["doi"]))
    return processed


def run_ingest(
    field_name: str,
    limit: int = 250,
    resume: bool = True,
) -> None:
    """Main ingestion runner."""
    init_db()
    conn = get_connection()

    field_key = field_name.strip().lower()
    if field_key not in FIELD_DEFINITIONS:
        logger.error(f"Unknown field '{field_name}'. Supported: bioinformatics, climate_science")
        sys.exit(1)

    field_def = FIELD_DEFINITIONS[field_key]
    print_field_lookup()

    oa = OpenAlexClient()
    gh = GitHubClient()

    # Pre-flight budget check
    ok, reason = check_api_budgets(oa, gh)
    if not ok:
        logger.error(f"Cannot start ingestion: {reason}")
        sys.exit(1)

    # 1. Fetch works cohort
    works = fetch_cohort_works(oa, field_def["filter"], limit=limit)
    if not works:
        logger.warning("No works returned for filter.")
        return

    logger.info(f"Loaded {len(works)} works for {field_def['display_name']} cohort.")

    # 2. Compute momentum percentiles within the cohort
    cohort_counts_by_year = [w.get("counts_by_year") for w in works]
    cohort_momentum_pcts = calculate_cohort_momentum_percentiles(cohort_counts_by_year)

    # Checkpoint set
    processed_set = get_already_processed_works(conn) if resume else set()
    logger.info(f"Resume active: {len(processed_set)} works already scored in database.")

    linked_count = 0
    scored_count = 0
    skipped_count = 0

    for idx, (work, momentum_pct) in enumerate(zip(works, cohort_momentum_pcts), 1):
        openalex_id = work.get("id")
        doi = clean_doi(work.get("doi") or "")

        if resume and (openalex_id in processed_set or doi in processed_set):
            skipped_count += 1
            continue

        # Check budgets every 5 items
        if idx % 5 == 0:
            ok, reason = check_api_budgets(oa, gh)
            if not ok:
                logger.warning(f"Stopping ingestion gracefully: {reason}")
                break

        title = (work.get("title") or "Untitled")[:50]
        safe_title = title.encode("ascii", errors="replace").decode("ascii")
        logger.info(f"[{idx}/{len(works)}] Processing: {safe_title} (DOI: {doi})")

        try:
            # 3. Run linker
            links = link_work(work, openalex_client=oa, github_client=gh, db=conn, persist=True)
            top_link = best_link(links, work=work)

            # Get work_id from DB
            cur = conn.execute("SELECT id FROM works WHERE openalex_id = ? OR doi = ?", (openalex_id, doi))
            work_row = cur.fetchone()
            if not work_row:
                logger.warning(f"Work row not found in DB after persist for {openalex_id}")
                continue
            work_id = work_row["id"]

            from app.routes.api import extract_citation_percentile
            norm_pct_val = extract_citation_percentile(work)

            if top_link and top_link.is_linked:
                linked_count += 1
                repo_full_name = top_link.repo
                owner, repo_name = repo_full_name.split("/", 1)
                logger.info(f"  -> Linked to {repo_full_name} ({top_link.confidence_tier_label}, {top_link.confidence:.2f})")

                # 4. Fetch repo details via GraphQL
                repo_details = gh.fetch_repo_details(owner, repo_name)
                scored_repo = score_and_persist_repo(
                    conn=conn,
                    repo_details=repo_details,
                    link_confidence=top_link.confidence,
                )

                v_score = scored_repo["V"]
                lang_bytes = repo_details.get("language_bytes", 0)
                has_tests = repo_details.get("has_tests", False)
                has_ci = repo_details.get("has_ci", False)

                # 5. Score impact and neglect gap
                score_and_persist_impact(
                    conn=conn,
                    work_id=work_id,
                    citation_normalized_percentile=norm_pct_val,
                    momentum_percentile=momentum_pct,
                    vitality_score=v_score,
                    link_confidence=top_link.confidence,
                    language_bytes=lang_bytes,
                    has_tests=has_tests,
                    has_ci=has_ci,
                )
                scored_count += 1
                logger.info(f"  -> Vitality: {v_score:.1f} ({scored_repo['badge']}) | Gap: scored")
            else:
                # Unlinked or low confidence
                score_and_persist_impact(
                    conn=conn,
                    work_id=work_id,
                    citation_normalized_percentile=norm_pct_val,
                    momentum_percentile=momentum_pct,
                    vitality_score=0.0,
                    link_confidence=0.0,
                    language_bytes=0,
                    has_tests=False,
                    has_ci=False,
                )
                logger.info("  -> Unlinked / low confidence match")

            conn.commit()

        except Exception as e:
            logger.error(f"Error processing work {openalex_id}: {e}", exc_info=True)
            conn.rollback()

    conn.close()
    logger.info("=" * 60)
    logger.info(f"Cohort ingestion completed.")
    logger.info(f"Total evaluated: {len(works)}")
    logger.info(f"Skipped (cached/resumed): {skipped_count}")
    logger.info(f"Successfully linked & scored: {scored_count}")
    logger.info("=" * 60)


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest research paper cohort and score linked repos.")
    parser.add_argument("--field", type=str, default="bioinformatics", help="Field name (bioinformatics or climate_science)")
    parser.add_argument("--limit", type=int, default=250, help="Max number of top-cited works to ingest (default: 250)")
    parser.add_argument("--resume", action="store_true", default=True, help="Resume from previous checkpoint")
    parser.add_argument("--no-resume", dest="resume", action="store_false", help="Do not resume; re-process all")
    parser.add_argument("--lookup-only", action="store_true", help="Print verified topic and subfield IDs and exit")

    args = parser.parse_args()

    if args.lookup_only:
        print_field_lookup()
        return

    run_ingest(
        field_name=args.field,
        limit=args.limit,
        resume=args.resume,
    )


if __name__ == "__main__":
    main()
