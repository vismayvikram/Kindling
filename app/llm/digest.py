"""Known Problems Digest implementation (Phase 6)."""

import json
import logging
import sqlite3
from typing import Any, Dict, List, Optional, Set
from app.clients.github import GitHubClient
from app.config import get_settings
from app.db import get_connection
from app.llm.provider import BaseLLMProvider, SchemaValidationError, complete_json, get_provider
from app.llm.schemas import RepoDigest
from app.llm.security import (
    SYSTEM_SECURITY_INSTRUCTION,
    build_unavailable_digest,
    validate_digest_issues,
    wrap_untrusted_data,
)

logger = logging.getLogger("kindling.llm.digest")


def digest(
    repo_full_name: str,
    issues: Optional[List[Dict[str, Any]]] = None,
    conn: Optional[sqlite3.Connection] = None,
    force_refresh: bool = False,
    provider: Optional[BaseLLMProvider] = None,
) -> Dict[str, Any]:
    """Analyze up to 50 recent issues for a repository and generate a categorized problem digest.
    
    Validates all issue numbers against the input set, enforces the Pydantic schema,
    caches valid results in the SQLite `digests` table, and returns a graceful unavailable state on failure.
    """
    settings = get_settings()
    close_conn = False
    if conn is None:
        conn = get_connection()
        close_conn = True

    try:
        # 1. Resolve repo_id from full_name
        repo_id: Optional[int] = None
        cur = conn.execute("SELECT id FROM repos WHERE LOWER(full_name) = LOWER(?) LIMIT 1;", (repo_full_name,))
        row = cur.fetchone()
        if row:
            repo_id = row["id"]

        # 2. Check DB cache if not forcing refresh
        if repo_id and not force_refresh:
            d_cur = conn.execute(
                """
                SELECT content, model, generated_at
                FROM digests
                WHERE repo_id = ? AND validated = 1
                ORDER BY id DESC
                LIMIT 1;
                """,
                (repo_id,),
            )
            d_row = d_cur.fetchone()
            if d_row:
                try:
                    cached_data = json.loads(d_row["content"])
                    return {
                        "available": True,
                        "cached": True,
                        "model": d_row["model"],
                        "generated_at": d_row["generated_at"],
                        **cached_data,
                    }
                except Exception as e:
                    logger.warning(f"Failed to parse cached digest for {repo_full_name}: {e}")

        # 3. Retrieve issues if not provided
        if issues is None:
            if "/" not in repo_full_name:
                return build_unavailable_digest(f"Invalid repository full name: {repo_full_name}")
            owner, name = repo_full_name.split("/", 1)
            try:
                gh = GitHubClient()
                issues = gh.fetch_repo_issues_for_digest(owner, name, count=50)
            except Exception as e:
                logger.warning(f"Failed to fetch GitHub issues for {repo_full_name}: {e}")
                issues = []

        allowed_numbers: Set[int] = {
            int(i["number"]) for i in issues if i.get("number") is not None
        }

        # If repo has no issues, return clean empty digest
        if not issues:
            empty_digest = RepoDigest(total_issues_analyzed=0)
            content_json = empty_digest.model_dump_json()
            if repo_id:
                conn.execute(
                    """
                    INSERT INTO digests (repo_id, model, content, validated)
                    VALUES (?, ?, ?, 1);
                    """,
                    (repo_id, settings.LLM_MODEL, content_json),
                )
                conn.commit()
            return {
                "available": True,
                "cached": False,
                "model": settings.LLM_MODEL,
                **empty_digest.model_dump(),
            }

        # 4. Format prompt with untrusted delimiters
        issue_blocks: List[str] = []
        for iss in issues[:50]:
            num = iss.get("number")
            title = iss.get("title", "")
            body_snippet = (iss.get("body") or "")[:300]
            block = f"Issue #{num}: {title}\nDetails: {body_snippet}"
            issue_blocks.append(wrap_untrusted_data(f"issue_{num}", block))

        user_prompt = (
            f"Analyze the following {len(issue_blocks)} issues from repository '{repo_full_name}'.\n"
            "Classify each issue into one of these categories:\n"
            "- reproduction_or_bug: Bugs, test failures, execution errors, or paper reproducibility issues\n"
            "- install_or_dependency: Installation problems, environment setup, dependency bitrot\n"
            "- feature_request: Requests for new features, extensions, algorithms, or API additions\n"
            "- usage_question: Clarification on inputs, flags, parameters, datasets, or how-tos\n"
            "- other: Chores, administrative issues, spam, or miscellaneous\n\n"
            "Provide category counts and up to 3 representative issue numbers per category with a one-line summary each.\n"
            "DO NOT invent issue numbers. Only use numbers from the provided issues.\n\n"
            + "\n\n".join(issue_blocks)
        )

        # 5. Call LLM with schema validation
        try:
            digest_obj: RepoDigest = complete_json(
                system=SYSTEM_SECURITY_INSTRUCTION,
                user=user_prompt,
                schema=RepoDigest,
                provider=provider,
            )
        except Exception as e:
            logger.warning(f"LLM completion error during digest for {repo_full_name}: {e}")
            return build_unavailable_digest(f"Digest unavailable ({type(e).__name__})")

        # 6. Safety validation: drop any fabricated issue numbers
        digest_obj.total_issues_analyzed = len(issues[:50])
        validate_digest_issues(digest_obj, allowed_numbers)

        # 7. Cache validated result in DB
        result_dict = digest_obj.model_dump()
        content_json = json.dumps(result_dict)
        if repo_id:
            conn.execute(
                """
                INSERT INTO digests (repo_id, model, content, validated)
                VALUES (?, ?, ?, 1);
                """,
                (repo_id, settings.LLM_MODEL, content_json),
            )
            conn.commit()

        return {
            "available": True,
            "cached": False,
            "model": settings.LLM_MODEL,
            **result_dict,
        }

    finally:
        if close_conn:
            conn.close()

