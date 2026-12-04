"""Adoption Brief generator for reviving dormant research software (Phase 6)."""

import json
import logging
import sqlite3
from typing import Any, Dict, List, Optional, Set
from app.clients.github import GitHubClient
from app.config import get_settings
from app.db import get_connection
from app.llm.provider import BaseLLMProvider, complete_json, get_provider
from app.llm.schemas import AdoptionBrief
from app.llm.security import (
    SYSTEM_SECURITY_INSTRUCTION,
    build_unavailable_brief,
    validate_brief_issues,
    wrap_untrusted_data,
)

logger = logging.getLogger("kindling.llm.brief")


def brief(
    owner: str,
    name: str,
    repo_details: Optional[Dict[str, Any]] = None,
    issues: Optional[List[Dict[str, Any]]] = None,
    conn: Optional[sqlite3.Connection] = None,
    force_refresh: bool = False,
    provider: Optional[BaseLLMProvider] = None,
) -> Dict[str, Any]:
    """Generate or retrieve a one-page contributor onboarding Adoption Brief.
    
    Includes:
    - what_it_does
    - current_condition
    - top_problems (with valid GitHub issue links)
    - three first_tasks (title, why, area, difficulty, issue link)
    - step_zero (license confirmation or author contact when unlicensed)
    - first_week_plan
    
    All facts and scores are injected from the database and must not be restated by the model.
    Issue citations are programmatically checked to eliminate hallucinations.
    Validated briefs are cached in the SQLite `briefs` table.
    """
    settings = get_settings()
    full_name = f"{owner}/{name}"
    close_conn = False
    if conn is None:
        conn = get_connection()
        close_conn = True

    try:
        # 1. Fetch repo record and scores from DB
        cur = conn.execute(
            """
            SELECT r.id as repo_id, r.full_name, r.default_branch, r.license, r.archived,
                   r.language_bytes, r.last_commit_at,
                   s.R, s.S, s.B, s.H, s.V, s.bus_factor, s.badge, s.raw_inputs
            FROM repos r
            LEFT JOIN repo_scores s ON r.id = s.repo_id
            WHERE LOWER(r.full_name) = LOWER(?)
            LIMIT 1;
            """,
            (full_name,),
        )
        row = cur.fetchone()
        repo_id = row["repo_id"] if row else None

        # 2. Check DB cache
        if repo_id and not force_refresh:
            b_cur = conn.execute(
                """
                SELECT content, model, generated_at
                FROM briefs
                WHERE repo_id = ? AND validated = 1
                ORDER BY id DESC
                LIMIT 1;
                """,
                (repo_id,),
            )
            b_row = b_cur.fetchone()
            if b_row:
                try:
                    cached_data = json.loads(b_row["content"])
                    return {
                        "available": True,
                        "cached": True,
                        "model": b_row["model"],
                        "generated_at": b_row["generated_at"],
                        **cached_data,
                    }
                except Exception as e:
                    logger.warning(f"Error reading cached brief for {full_name}: {e}")

        # 3. Gather factual context from DB and clients
        license_str = (row["license"] if row else None) or "None"
        vitality_v = row["V"] if (row and row["V"] is not None) else 50.0
        badge = row["badge"] if (row and row["badge"]) else "Dormant"
        last_commit = row["last_commit_at"] if (row and row["last_commit_at"]) else "Unknown"

        # Check linked paper context
        linked_paper_info = "No linked scientific paper recorded."
        if repo_id:
            p_cur = conn.execute(
                """
                SELECT w.title, w.year, w.abstract
                FROM links l
                JOIN works w ON l.work_id = w.id
                WHERE l.repo_id = ?
                ORDER BY w.cited_by DESC
                LIMIT 1;
                """,
                (repo_id,),
            )
            p_row = p_cur.fetchone()
            if p_row:
                linked_paper_info = f"Title: {p_row['title']} ({p_row['year']})\nAbstract: {(p_row['abstract'] or '')[:600]}"

        # Issues and README
        gh = GitHubClient()
        if issues is None:
            try:
                issues = gh.fetch_repo_issues_for_digest(owner, name, count=30)
            except Exception as e:
                logger.warning(f"Failed to fetch issues for brief of {full_name}: {e}")
                issues = []

        allowed_numbers: Set[int] = {
            int(i["number"]) for i in issues if i.get("number") is not None
        }

        readme_text = ""
        if repo_details and "readme_text" in repo_details:
            readme_text = repo_details.get("readme_text") or ""
        else:
            try:
                details = gh.fetch_repo_details(owner, name)
                readme_text = details.get("readme_text") or ""
            except Exception as e:
                logger.warning(f"Failed to fetch README for brief of {full_name}: {e}")

        # 4. Construct injected facts block (model must NOT hallucinate or alter these)
        license_notice = (
            f"License: {license_str}. (Permissive OSI license detected)."
            if license_str and license_str not in ("None", "NOASSERTION", "")
            else "License: NONE DETECTED (License-blocked). Contributor MUST contact original author to clarify reuse license before adoption."
        )

        injected_facts = (
            f"Repository: {full_name}\n"
            f"Health Verdict: {badge} (Vitality Score: {vitality_v:.1f}/100)\n"
            f"Last Commit Date: {last_commit}\n"
            f"{license_notice}\n"
            f"Known Issue Count: {len(issues)}"
        )

        # 5. Format prompt with untrusted data delimiters
        issues_summary = []
        for iss in issues[:25]:
            issues_summary.append(f"Issue #{iss.get('number')}: {iss.get('title', '')} - {(iss.get('body') or '')[:150]}")
        issues_text = "\n".join(issues_summary) if issues_summary else "No recent issues available."

        user_prompt = (
            f"Generate an Adoption Brief for contributors seeking to revive and maintain '{full_name}'.\n\n"
            "INJECTED VERIFIED FACTS (Ground truth from database - DO NOT dispute or invent alternative facts):\n"
            f"{injected_facts}\n\n"
            "LINKED RESEARCH PAPER:\n"
            f"{wrap_untrusted_data('linked_paper', linked_paper_info)}\n\n"
            "REPOSITORY README EXCERPT:\n"
            f"{wrap_untrusted_data('readme_excerpt', readme_text[:2000])}\n\n"
            "RECENT REPOSITORY ISSUES:\n"
            f"{wrap_untrusted_data('recent_issues', issues_text)}\n\n"
            "TASK INSTRUCTIONS:\n"
            "- what_it_does: 1-2 sentence plain-language description of scientific purpose.\n"
            "- current_condition: 1-2 sentence assessment of repository dormancy/hygiene.\n"
            "- top_problems: 2-4 critical problems facing the software (use real issue numbers where relevant).\n"
            "- first_tasks: EXACTLY THREE actionable tasks for a new adopter. Each must include title, why, area, difficulty ('easy', 'medium', 'hard'), and issue_number if tied to a real issue (otherwise null).\n"
            "- step_zero: Specific instruction regarding licensing/reuse rights. If unlicensed, explicitly specify contacting the author.\n"
            "- first_week_plan: 4-6 day-by-day milestone bullet points for week 1.\n"
            "- DO NOT cite any issue number that does not appear in the recent issues list above."
        )

        # 6. Call LLM
        try:
            brief_obj: AdoptionBrief = complete_json(
                system=SYSTEM_SECURITY_INSTRUCTION,
                user=user_prompt,
                schema=AdoptionBrief,
                provider=provider,
            )
        except Exception as e:
            logger.warning(f"LLM completion error during brief for {full_name}: {e}")
            return build_unavailable_brief(f"Adoption Brief unavailable ({type(e).__name__})")

        # 7. Validate issue citations programmatically
        validate_brief_issues(brief_obj, allowed_numbers, owner, name)

        # 8. Cache in DB
        result_dict = brief_obj.model_dump()
        content_json = json.dumps(result_dict)
        if repo_id:
            conn.execute(
                """
                INSERT INTO briefs (repo_id, model, content, validated)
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

