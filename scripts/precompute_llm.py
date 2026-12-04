#!/usr/bin/env python3
"""Precompute LLM digests and adoption briefs for top Orphan Board entries (Phase 6).

Usage:
    python scripts/precompute_llm.py --limit 10
    python scripts/precompute_llm.py --limit 20 --force
"""

import argparse
import logging
import sqlite3
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import get_settings
from app.db import get_connection
from app.llm.digest import digest
from app.llm.brief import brief

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("kindling.precompute_llm")


def precompute_top_board(limit: int = 10, force: bool = False, db_path: str = None) -> None:
    """Precompute digests and briefs for the top N Orphan Board repositories."""
    settings = get_settings()
    target_db = Path(db_path) if db_path else settings.DB_PATH

    logger.info(f"Starting LLM precomputation for top {limit} Orphan Board entries using {target_db}...")
    conn = get_connection(target_db)

    try:
        # Query top orphan repos matching board criteria (Dormant badge, confidence >= 0.65)
        cur = conn.execute(
            """
            SELECT DISTINCT r.id as repo_id, r.full_name, s.badge, s.V, i.gap, i.I,
                   (
                       COALESCE(i.gap, 0.0) * (
                           1.0 + 0.1 * (
                               LN(1.0 + (SELECT COUNT(*) FROM depends dep WHERE dep.work_id = l.work_id)) / LN(2.0)
                           )
                       )
                   ) as board_rank
            FROM repos r
            JOIN repo_scores s ON r.id = s.repo_id
            JOIN links l ON r.id = l.repo_id AND l.confidence >= 0.65
            LEFT JOIN impact i ON l.work_id = i.work_id
            WHERE s.badge = 'Dormant'
            ORDER BY board_rank DESC, r.id ASC
            LIMIT ?;
            """,
            (limit,),
        )
        orphan_rows = cur.fetchall()

        if not orphan_rows:
            logger.info("No Dormant orphan entries found via impact join; falling back to all dormant repos...")
            cur = conn.execute(
                """
                SELECT r.id as repo_id, r.full_name, s.badge, s.V, 0.0 as gap, 0.0 as I
                FROM repos r
                JOIN repo_scores s ON r.id = s.repo_id
                WHERE s.badge = 'Dormant'
                ORDER BY r.id ASC
                LIMIT ?;
                """,
                (limit,),
            )
            orphan_rows = cur.fetchall()

        if not orphan_rows:
            logger.warning("No repositories found in database to precompute.")
            return

        logger.info(f"Found {len(orphan_rows)} repositories for LLM precomputation.")

        digests_generated = 0
        briefs_generated = 0

        for idx, row in enumerate(orphan_rows, 1):
            full_name = row["full_name"]
            logger.info(f"[{idx}/{len(orphan_rows)}] Processing {full_name} (Vitality: {row['V']:.1f}, Badge: {row['badge']})...")

            if "/" not in full_name:
                logger.warning(f"Skipping malformed repository name: {full_name}")
                continue

            owner, name = full_name.split("/", 1)

            # 1. Generate / retrieve Digest
            try:
                d_res = digest(full_name, conn=conn, force_refresh=force)
                is_cached = d_res.get("cached", False)
                analyzed = d_res.get("total_issues_analyzed", 0)
                status_str = "CACHED" if is_cached else "GENERATED"
                logger.info(f"  -> Digest: {status_str} ({analyzed} issues analyzed, available={d_res.get('available')})")
                if d_res.get("available"):
                    digests_generated += 1
            except Exception as e:
                logger.error(f"  -> Digest failed for {full_name}: {e}")

            # 2. Generate / retrieve Adoption Brief
            try:
                b_res = brief(owner, name, conn=conn, force_refresh=force)
                is_cached = b_res.get("cached", False)
                tasks_cnt = len(b_res.get("first_tasks", []))
                status_str = "CACHED" if is_cached else "GENERATED"
                logger.info(f"  -> Brief: {status_str} ({tasks_cnt} tasks, available={b_res.get('available')})")
                if b_res.get("available"):
                    briefs_generated += 1
            except Exception as e:
                logger.error(f"  -> Brief failed for {full_name}: {e}")

        logger.info(f"LLM Precomputation complete! Processed {len(orphan_rows)} repos: {digests_generated} digests, {briefs_generated} briefs ready.")

    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Precompute LLM digests and adoption briefs for top Orphan Board entries.")
    parser.add_argument("--limit", type=int, default=10, help="Number of top orphan entries to process (default 10)")
    parser.add_argument("--force", action="store_true", help="Force recomputation even if cached in SQLite")
    parser.add_argument("--db", type=str, default=None, help="Path to SQLite database file")
    args = parser.parse_args()

    precompute_top_board(limit=args.limit, force=args.force, db_path=args.db)


if __name__ == "__main__":
    main()

