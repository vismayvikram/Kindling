"""FastAPI router for Kindling API endpoints (Phase 4 & 5).

Endpoints:
- GET /api/search: Search papers via OpenAlex and enrich from DB cohort
- GET /api/paper/{doi:path}/status: Check background scoring status
- GET /api/paper/{doi:path}: Fetch paper details, code card, scores, or start lazy evaluation
- GET /api/repo/{owner}/{name}: Fetch repository details, scores, and linked papers
- GET /api/orphans: Orphan Board with filters and ranking (Phase 5)
- POST /api/depend: "I depend on this" vote endpoint (Phase 5)
- GET /api/institution/{openalex_id}/audit: Institution audit endpoint (Phase 5)
- GET /api/badge/{doi}.svg: SVG badge endpoint (Phase 5)
"""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import logging
import math
import uuid
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, BackgroundTasks, Cookie, HTTPException, Query, Request, Response
from pydantic import BaseModel

from app.clients.github import GitHubClient
from app.clients.openalex import OpenAlexClient, clean_doi, reconstruct_abstract
from app.config import get_settings
from app.db import get_connection
from app.linker.linker import best_link, link_work
from app.scoring.impact import calculate_board_ranking_key, calculate_momentum_percentile
from app.scoring.service import score_and_persist_impact, score_and_persist_repo

logger = logging.getLogger("kindling.routes.api")

router = APIRouter(prefix="/api", tags=["api"])
executor = ThreadPoolExecutor(max_workers=4)

# In-memory tracking of background paper evaluations: doi -> {status, error, updated_at}
EVALUATION_TASKS: Dict[str, Dict[str, Any]] = {}


def extract_citation_percentile(work: Dict[str, Any]) -> float:
    """Safely extract citation percentile from OpenAlex work, handling None values."""
    if not isinstance(work, dict):
        return 50.0

    cnp = work.get("citation_normalized_percentile")
    if isinstance(cnp, dict) and cnp.get("value") is not None:
        try:
            val = float(cnp["value"])
            return val * 100.0 if val <= 1.0 else val
        except (ValueError, TypeError):
            pass

    cbpy = work.get("cited_by_percentile_year")
    if isinstance(cbpy, dict) and cbpy.get("min") is not None:
        try:
            val = float(cbpy["min"])
            return val * 100.0 if val <= 1.0 else val
        except (ValueError, TypeError):
            pass

    return 50.0


def format_human_explanations(raw_inputs: Dict[str, Any]) -> Dict[str, str]:
    """Format raw scoring inputs into clear, plain-language statements."""
    explanations = {
        "recency": "No commit data available.",
        "responsiveness": "No issue activity recorded.",
        "contributor_spread": "No author data available.",
        "hygiene": "No hygiene checks evaluated.",
    }

    if not raw_inputs:
        return explanations

    # Recency explanation
    raw_r = raw_inputs.get("R") or {}
    if raw_r.get("is_archived"):
        explanations["recency"] = "Repository is archived (vitality recency = 0)."
    elif raw_r.get("months_since_last_commit") is not None:
        m = raw_r["months_since_last_commit"]
        if m < 1.0:
            m_str = "less than 1 month ago"
        elif m == 1.0:
            m_str = "1 month ago"
        else:
            m_str = f"{m:.0f} months ago"
        rel_str = " (recent release bonus +10 applied)" if raw_r.get("has_recent_release") else ""
        explanations["recency"] = f"Last commit: {m_str}{rel_str}."

    # Responsiveness explanation
    raw_s = raw_inputs.get("S") or {}
    if raw_s.get("insufficient_data"):
        count = raw_s.get("issue_count_24mo", 0)
        explanations["responsiveness"] = f"Fewer than 5 issues in the last 24 months ({count} found); scored at 50 without penalty."
    elif raw_s.get("median_days_to_response") is not None:
        d = raw_s["median_days_to_response"]
        cr = raw_s.get("close_rate", 0.0) * 100.0
        d_str = "same day" if d < 0.5 else f"{d:.1f} days"
        explanations["responsiveness"] = f"Median first response: {d_str} (close rate: {cr:.0f}%)."

    # Contributor spread explanation
    raw_b = raw_inputs.get("B") or {}
    if raw_b.get("commits_36mo", 0) > 0:
        top_share = raw_b.get("top_contributor_share", 1.0) * 100.0
        bus = raw_b.get("bus_factor", 1)
        distinct = raw_b.get("distinct_authors", 1)
        explanations["contributor_spread"] = (
            f"Top contributor authored {top_share:.0f}% of recent commits across {distinct} author(s) (bus factor: {bus})."
        )

    # Hygiene explanation
    raw_h = raw_inputs.get("H") or {}
    passed = []
    if raw_h.get("has_license"):
        passed.append("OSI license")
    if raw_h.get("has_install_or_run"):
        passed.append("README install/run steps")
    if raw_h.get("has_ci"):
        passed.append("CI workflows")
    if raw_h.get("has_citation_cff"):
        passed.append("CITATION.cff")
    if raw_h.get("has_dep_pinning"):
        passed.append("pinned dependencies")

    if passed:
        explanations["hygiene"] = f"Passed {len(passed)}/5 checks: " + ", ".join(passed) + "."
    else:
        explanations["hygiene"] = "Passed 0/5 hygiene checks (no license, CI, or dependency pinning detected)."

    return explanations


def _run_lazy_evaluation_sync(doi: str) -> None:
    """Synchronous worker to link and score a paper lazily in the background."""
    normalized = clean_doi(doi)
    EVALUATION_TASKS[normalized] = {
        "status": "processing",
        "step": "finding the repository",
        "started_at": datetime.now(timezone.utc).isoformat()
    }

    oa = OpenAlexClient()
    gh = GitHubClient()
    conn = get_connection()

    try:
        # 1. Fetch work details from OpenAlex
        work = oa.get_work_by_doi(normalized)
        if not work:
            EVALUATION_TASKS[normalized] = {"status": "failed", "error": "Paper DOI not found in OpenAlex"}
            return

        # 2. Run paper-to-repo linker pipeline
        EVALUATION_TASKS[normalized]["step"] = "linking"
        links = link_work(work, openalex_client=oa, github_client=gh, db=conn, persist=True)
        top = best_link(links, work=work)

        # 3. Retrieve work_id
        cur = conn.execute("SELECT id FROM works WHERE doi = ? OR openalex_id = ?", (normalized, work.get("id")))
        row = cur.fetchone()
        work_id = row["id"] if row else None
        conn.commit()  # Release lock before external GitHub calls

        if not work_id:
            EVALUATION_TASKS[normalized] = {"status": "failed", "error": "Failed to persist work to database"}
            return

        # Citation percentile (safe extraction handling None)
        norm_pct = extract_citation_percentile(work)

        # Momentum calculation relative to cohort in DB
        cohort_rows = conn.execute("SELECT counts_by_year FROM works WHERE counts_by_year IS NOT NULL").fetchall()
        cohort_counts = []
        for r in cohort_rows:
            try:
                cohort_counts.append(json.loads(r["counts_by_year"]))
            except Exception:
                pass

        target_counts = work.get("counts_by_year") or []
        mom_pct, _ = calculate_momentum_percentile(target_counts, cohort_counts)

        if top and top.is_linked:
            owner, repo_name = top.repo.split("/", 1)
            EVALUATION_TASKS[normalized]["step"] = "scoring"
            repo_details = gh.fetch_repo_details(owner, repo_name)
            scored = score_and_persist_repo(conn, repo_details, link_confidence=top.confidence)

            EVALUATION_TASKS[normalized]["step"] = "reading issues"
            score_and_persist_impact(
                conn=conn,
                work_id=work_id,
                citation_normalized_percentile=norm_pct,
                momentum_percentile=mom_pct,
                vitality_score=scored["V"],
                link_confidence=top.confidence,
                language_bytes=repo_details.get("language_bytes", 0),
                has_tests=repo_details.get("has_tests", False),
                has_ci=repo_details.get("has_ci", False),
            )
        else:
            # Unlinked match
            score_and_persist_impact(
                conn=conn,
                work_id=work_id,
                citation_normalized_percentile=norm_pct,
                momentum_percentile=mom_pct,
                vitality_score=0.0,
                link_confidence=0.0,
                language_bytes=0,
                has_tests=False,
                has_ci=False,
            )

        conn.commit()
        EVALUATION_TASKS[normalized] = {
            "status": "completed",
            "completed_at": datetime.now(timezone.utc).isoformat()
        }

    except Exception as exc:
        logger.error(f"Lazy evaluation failed for DOI {normalized}: {exc}", exc_info=True)
        EVALUATION_TASKS[normalized] = {"status": "failed", "error": str(exc)}
        conn.rollback()
    finally:
        conn.close()



@router.get("/search")
def search_papers(
    q: Optional[str] = Query(None, description="Search keywords, topic, or DOI"),
    field: Optional[str] = Query(None, description="Optional field name (bioinformatics, climate_science)"),
    limit: int = Query(25, ge=1, le=50, description="Max results to return"),
) -> Dict[str, Any]:
    """Search research papers via OpenAlex and enrich with Kindling code health verdicts."""
    oa = OpenAlexClient()
    conn = get_connection()

    clean_q = (q or "").strip()
    results_list: List[Dict[str, Any]] = []

    # Check if query is directly a DOI
    is_doi_query = clean_q.startswith("10.") or "doi.org/10." in clean_q

    try:
        if is_doi_query:
            c_doi = clean_doi(clean_q)
            work = oa.get_work_by_doi(c_doi)
            raw_works = [work] if work else []
        elif clean_q:
            filters = {}
            if field == "bioinformatics":
                filters["primary_topic.id"] = "T10887"
            elif field in ("climate", "climate_science"):
                filters["primary_topic.id"] = "T10029"

            res = oa.search_works(query=clean_q, filters=filters, per_page=limit)
            raw_works = res.get("results") or []
        elif field:
            if field == "bioinformatics":
                f_str = "primary_topic.id:T10887,has_doi:true"
            elif field in ("climate", "climate_science"):
                f_str = "primary_topic.id:T10029,has_doi:true"
            else:
                f_str = "has_doi:true"
            res = oa.list_works(filter=f_str, per_page=limit)
            raw_works = res.get("results") or []
        else:
            # Default to top bioinformatics works if no query provided
            res = oa.list_works(filter="primary_topic.id:T10887,has_doi:true", per_page=limit)
            raw_works = res.get("results") or []

        for w in raw_works:
            w_doi = clean_doi(w.get("doi") or "")
            w_id = w.get("id")

            # Check if this work exists and has scores in SQLite database
            db_row = None
            if w_doi or w_id:
                cur = conn.execute(
                    """
                    SELECT w.id as work_id, w.doi, w.title, w.year, w.cited_by,
                           l.tier, l.confidence, l.evidence,
                           r.full_name as repo_name,
                           s.V, s.badge,
                           i.I, i.gap, i.difficulty
                    FROM works w
                    LEFT JOIN links l ON w.id = l.work_id AND l.confidence >= 0.65
                    LEFT JOIN repos r ON l.repo_id = r.id
                    LEFT JOIN repo_scores s ON r.id = s.repo_id
                    LEFT JOIN impact i ON w.id = i.work_id
                    WHERE w.doi = ? OR w.openalex_id = ?
                    LIMIT 1;
                    """,
                    (w_doi, w_id),
                )
                db_row = cur.fetchone()

            # Authors list
            authorships = w.get("authorships") or []
            authors = []
            for a in authorships:
                name = (a.get("author") or {}).get("display_name")
                if name:
                    authors.append(name)

            # Open Access URL / PDF
            oa_obj = w.get("open_access") or {}
            pdf_url = oa_obj.get("oa_url") or (w.get("primary_location") or {}).get("pdf_url")
            is_oa = oa_obj.get("is_oa", False) or bool(pdf_url)

            # Trust verdict enrichment
            if db_row and db_row["badge"]:
                in_cohort = True
                badge = db_row["badge"]
                vitality = db_row["V"]
                repo_name = db_row["repo_name"]
                confidence = db_row["confidence"]
                gap = db_row["gap"]
            elif db_row and db_row["work_id"]:
                # Work recorded but not yet scored
                in_cohort = False
                badge = None
                vitality = None
                repo_name = None
                confidence = None
                gap = None
            else:
                in_cohort = False
                badge = None
                vitality = None
                repo_name = None
                confidence = None
                gap = None

            results_list.append({
                "openalex_id": w_id,
                "doi": w_doi,
                "title": w.get("title") or "Untitled",
                "authors": authors[:5],
                "author_count": len(authors),
                "year": w.get("publication_year"),
                "cited_by_count": w.get("cited_by_count", 0),
                "is_oa": is_oa,
                "pdf_url": pdf_url,
                "in_cohort": in_cohort,
                "badge": badge,
                "vitality": vitality,
                "repo_name": repo_name,
                "link_confidence": confidence,
                "gap": gap,
            })

    finally:
        conn.close()


    return {
        "query": clean_q,
        "field": field,
        "count": len(results_list),
        "results": results_list,
    }


@router.get("/paper/{doi:path}/status")
def get_paper_evaluation_status(doi: str) -> Dict[str, Any]:
    """Check background linking and scoring status for a DOI."""
    normalized = clean_doi(doi)

    # 1. First check if DB already has the completed verdict
    conn = get_connection()
    try:
        cur = conn.execute(
            """
            SELECT s.badge, i.I
            FROM works w
            LEFT JOIN links l ON w.id = l.work_id
            LEFT JOIN repos r ON l.repo_id = r.id
            LEFT JOIN repo_scores s ON r.id = s.repo_id
            LEFT JOIN impact i ON w.id = i.work_id
            WHERE w.doi = ?
            LIMIT 1;
            """,
            (normalized,),
        )
        row = cur.fetchone()
        if row and (row["badge"] is not None or row["I"] is not None):
            return {"doi": normalized, "status": "completed"}
    finally:
        conn.close()


    # 2. Check in-memory task registry
    task = EVALUATION_TASKS.get(normalized)
    if task:
        return {"doi": normalized, **task}

    return {"doi": normalized, "status": "idle"}


@router.get("/paper/{doi:path}")
def get_paper_details(
    doi: str,
    background_tasks: BackgroundTasks,
    request: Request = None,
) -> Dict[str, Any]:
    """Fetch complete research paper details, code health card, and vitality verdict.
    
    If the paper is outside the cohort, initiates lazy linking and scoring in a background task.
    """
    normalized = clean_doi(doi)
    conn = get_connection()

    try:
        cur = conn.execute(
            """
            SELECT w.id as work_id, w.openalex_id, w.doi, w.title, w.year, w.abstract, w.cited_by, w.counts_by_year, w.percentile, w.field, w.oa_url,
                   l.tier, l.confidence, l.evidence,
                   r.full_name as repo_name, r.default_branch, r.license, r.archived, r.language_bytes, r.last_commit_at,
                   s.R, s.S, s.B, s.H, s.V, s.bus_factor, s.badge, s.raw_inputs as repo_raw_inputs,
                   i.I, i.momentum, i.gap, i.difficulty,
                   (SELECT COUNT(*) FROM depends d WHERE d.work_id = w.id) AS depend_count
            FROM works w
            LEFT JOIN links l ON w.id = l.work_id AND l.confidence >= 0.65
            LEFT JOIN repos r ON l.repo_id = r.id
            LEFT JOIN repo_scores s ON r.id = s.repo_id
            LEFT JOIN impact i ON w.id = i.work_id
            WHERE w.doi = ?
            ORDER BY l.confidence DESC
            LIMIT 1;
            """,
            (normalized,),
        )
        row = cur.fetchone()

        # If already scored in DB, return ready payload
        if row and (row["V"] is not None or row["I"] is not None):
            evidence = json.loads(row["evidence"]) if row["evidence"] else {}
            raw_inputs = json.loads(row["repo_raw_inputs"]) if row["repo_raw_inputs"] else {}
            explanations = format_human_explanations(raw_inputs)

            tier = row["tier"] or "unlinked"
            confidence = row["confidence"] or 0.0
            if confidence >= 0.85:
                tier_label = "high"
            elif confidence >= 0.65:
                tier_label = "medium"
            elif row["repo_name"]:
                tier_label = "low"
            else:
                tier_label = "unlinked"

            # Check if current visitor has voted depend
            voted = False
            if request and row["work_id"]:
                identity = request.cookies.get(_COOKIE_NAME)
                if identity:
                    v_cur = conn.execute(
                        "SELECT 1 FROM depends WHERE work_id = ? AND identity = ? LIMIT 1",
                        (row["work_id"], identity),
                    )
                    voted = bool(v_cur.fetchone())

            # Phase 6: Load or generate digest if paper is linked
            repo_digest = None
            if row["repo_name"] and confidence >= 0.65:
                try:
                    from app.llm.digest import digest
                    repo_digest = digest(row["repo_name"], conn=conn)
                except Exception as e:
                    logger.warning(f"Error getting digest for {row['repo_name']}: {e}")
                    repo_digest = None

            return {
                "status": "ready",
                "doi": normalized,
                "work": {
                    "id": row["work_id"],
                    "openalex_id": row["openalex_id"],
                    "doi": row["doi"],
                    "title": row["title"],
                    "year": row["year"],
                    "abstract": row["abstract"],
                    "cited_by_count": row["cited_by"],
                    "oa_url": row["oa_url"],
                    "field": row["field"],
                },
                "link": {
                    "is_linked": bool(row["repo_name"] and confidence >= 0.65),
                    "repo": row["repo_name"],
                    "tier": tier,
                    "confidence": confidence,
                    "confidence_tier_label": tier_label,
                    "evidence": evidence,
                },
                "scores": {
                    "R": row["R"],
                    "S": row["S"],
                    "B": row["B"],
                    "H": row["H"],
                    "V": row["V"],
                    "bus_factor": row["bus_factor"],
                    "badge": row["badge"] or ("Unlinked" if not row["repo_name"] else "Fragile"),
                    "raw_inputs": raw_inputs,
                    "explanations": explanations,
                },
                "impact": {
                    "I": row["I"],
                    "momentum": row["momentum"],
                    "gap": row["gap"],
                    "difficulty": row["difficulty"],
                },
                "digest": repo_digest,
                "depend_count": row["depend_count"] or 0,
                "voted": voted,
            }

    finally:
        conn.close()


    # Outside cohort or not yet scored: fetch basic metadata from OpenAlex and queue background task
    oa = OpenAlexClient()
    try:
        work = oa.get_work_by_doi(normalized)
    except Exception as exc:
        raise HTTPException(status_code=404, detail=f"Paper with DOI '{normalized}' not found on OpenAlex: {exc}")

    if not work:
        raise HTTPException(status_code=404, detail=f"Paper with DOI '{normalized}' not found")

    # Trigger background evaluation if not already running
    current_status = EVALUATION_TASKS.get(normalized, {}).get("status")
    if current_status != "processing":
        EVALUATION_TASKS[normalized] = {"status": "processing", "started_at": datetime.now(timezone.utc).isoformat()}
        background_tasks.add_task(_run_lazy_evaluation_sync, normalized)

    # Return processing payload with metadata
    authorships = work.get("authorships") or []
    authors = [(a.get("author") or {}).get("display_name") for a in authorships if a.get("author")]
    oa_obj = work.get("open_access") or {}
    pdf_url = oa_obj.get("oa_url") or (work.get("primary_location") or {}).get("pdf_url")

    abstract = work.get("abstract") or reconstruct_abstract(work.get("abstract_inverted_index"))

    return {
        "status": "processing",
        "doi": normalized,
        "message": "Linking paper to code and computing vitality verdict in the background...",
        "work": {
            "openalex_id": work.get("id"),
            "doi": normalized,
            "title": work.get("title") or "Untitled",
            "authors": [a for a in authors if a][:5],
            "year": work.get("publication_year"),
            "abstract": abstract,
            "cited_by_count": work.get("cited_by_count", 0),
            "oa_url": pdf_url,
            "field": ((work.get("primary_topic") or {}).get("field") or {}).get("display_name"),
        },
    }


@router.get("/repo/{owner}/{name}")
def get_repo_details(owner: str, name: str) -> Dict[str, Any]:
    """Fetch repository health metrics, vitality scores, and linked research papers."""
    full_name = f"{owner}/{name}"
    conn = get_connection()
    gh = GitHubClient()

    try:
        cur = conn.execute(
            """
            SELECT r.id as repo_id, r.full_name, r.default_branch, r.license, r.archived, r.language_bytes, r.last_commit_at,
                   s.R, s.S, s.B, s.H, s.V, s.bus_factor, s.badge, s.raw_inputs
            FROM repos r
            LEFT JOIN repo_scores s ON r.id = s.repo_id
            WHERE LOWER(r.full_name) = LOWER(?)
            LIMIT 1;
            """,
            (full_name,),
        )
        row = cur.fetchone()

        # If not scored in DB, fetch via GraphQL and score now
        if not row or row["V"] is None:
            repo_details = gh.fetch_repo_details(owner, name)
            scored = score_and_persist_repo(conn, repo_details, link_confidence=1.0)
            conn.commit()

            cur = conn.execute(
                """
                SELECT r.id as repo_id, r.full_name, r.default_branch, r.license, r.archived, r.language_bytes, r.last_commit_at,
                       s.R, s.S, s.B, s.H, s.V, s.bus_factor, s.badge, s.raw_inputs
                FROM repos r
                LEFT JOIN repo_scores s ON r.id = s.repo_id
                WHERE LOWER(r.full_name) = LOWER(?)
                LIMIT 1;
                """,
                (full_name,),
            )
            row = cur.fetchone()

        if not row:
            raise HTTPException(status_code=404, detail=f"Repository '{full_name}' could not be loaded")

        repo_id = row["repo_id"]
        raw_inputs = json.loads(row["raw_inputs"]) if row["raw_inputs"] else {}
        explanations = format_human_explanations(raw_inputs)

        # Linked papers in DB
        papers_cur = conn.execute(
            """
            SELECT w.id, w.doi, w.title, w.year, w.cited_by,
                   l.confidence, l.tier,
                   i.I, i.gap, i.difficulty
            FROM links l
            JOIN works w ON l.work_id = w.id
            LEFT JOIN impact i ON w.id = i.work_id
            WHERE l.repo_id = ?
            ORDER BY w.cited_by DESC;
            """,
            (repo_id,),
        )
        linked_papers = []
        for p in papers_cur.fetchall():
            linked_papers.append({
                "work_id": p["id"],
                "doi": p["doi"],
                "title": p["title"],
                "year": p["year"],
                "cited_by_count": p["cited_by"],
                "confidence": p["confidence"],
                "tier": p["tier"],
                "impact": p["I"],
                "gap": p["gap"],
                "difficulty": p["difficulty"],
            })

        # Phase 6: Load or compute digest
        repo_digest = None
        try:
            from app.llm.digest import digest
            repo_digest = digest(row["full_name"], conn=conn)
        except Exception as e:
            logger.warning(f"Error computing digest for {row['full_name']}: {e}")
            repo_digest = None

        # Phase 6: Check for cached brief
        repo_brief = None
        try:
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
                repo_brief = {
                    "available": True,
                    "cached": True,
                    "model": b_row["model"],
                    "generated_at": b_row["generated_at"],
                    **json.loads(b_row["content"]),
                }
        except Exception as e:
            logger.warning(f"Error fetching cached brief for {row['full_name']}: {e}")
            repo_brief = None

        return {
            "full_name": row["full_name"],
            "default_branch": row["default_branch"],
            "license": row["license"],
            "archived": bool(row["archived"]),
            "language_bytes": row["language_bytes"],
            "last_commit_at": row["last_commit_at"],
            "scores": {
                "R": row["R"],
                "S": row["S"],
                "B": row["B"],
                "H": row["H"],
                "V": row["V"],
                "bus_factor": row["bus_factor"],
                "badge": row["badge"],
                "raw_inputs": raw_inputs,
                "explanations": explanations,
            },
            "linked_papers": linked_papers,
            "digest": repo_digest,
            "brief": repo_brief,
        }

    finally:
        conn.close()


@router.post("/brief/{owner}/{name}")
@router.get("/brief/{owner}/{name}")
def generate_or_get_brief(
    owner: str,
    name: str,
    force: bool = Query(False, description="Force regenerate brief without using cache"),
) -> Dict[str, Any]:
    """Generate or retrieve an Adoption Brief for a repository (Phase 6)."""
    from app.llm.brief import brief
    return brief(owner=owner, name=name, force_refresh=force)


# ---------------------------------------------------------------------------
# Phase 5 endpoints
# ---------------------------------------------------------------------------

# SVG badge color map
_BADGE_COLORS: Dict[str, str] = {
    "Healthy": "#4c1",
    "Dormant": "#e05d44",
    "Fragile": "#dfb317",
    "Unlinked": "#9f9f9f",
}

_COOKIE_NAME = "kindling_identity"
_COOKIE_MAX_AGE = 365 * 24 * 3600  # 1 year in seconds


def _get_or_create_identity(
    request: Request,
    response: Response,
    conn,
) -> str:
    """Read or create a cookie-based user identity and upsert into users table."""
    raw = request.cookies.get(_COOKIE_NAME)
    identity = raw if raw else str(uuid.uuid4())

    # Upsert into users table
    conn.execute(
        "INSERT OR IGNORE INTO users (identity) VALUES (?)",
        (identity,),
    )

    # Set cookie on response
    response.set_cookie(
        key=_COOKIE_NAME,
        value=identity,
        max_age=_COOKIE_MAX_AGE,
        httponly=True,
        samesite="lax",
    )
    return identity


# ---------------------------------------------------------------------------
# GET /api/orphans
# ---------------------------------------------------------------------------

@router.get("/orphans")
def list_orphans(
    field: Optional[str] = Query(None, description="Filter by research field"),
    language: Optional[str] = Query(None, description="Filter by primary language (best-effort from raw_inputs)"),
    difficulty: Optional[str] = Query(None, description="Filter by difficulty: easy/medium/hard"),
    min_conf: float = Query(0.65, ge=0.0, le=1.0, description="Minimum link confidence"),
    license_status: Optional[str] = Query(None, description="'licensed' or 'unlicensed'"),
    limit: int = Query(50, ge=1, le=200, description="Max results"),
) -> Dict[str, Any]:
    """Return the Orphan Board: Dormant repos linked to high-impact papers, ranked by board key."""
    conn = get_connection()
    try:
        # Orphan eligibility:
        #   badge = 'Dormant'
        #   link confidence >= min_conf (default 0.65)
        rows = conn.execute(
            """
            SELECT
                w.id AS work_id,
                w.doi,
                w.title,
                w.year,
                w.cited_by,
                w.field,
                l.confidence,
                l.tier,
                r.id AS repo_id,
                r.full_name AS repo_name,
                r.license,
                s.badge,
                s.V,
                s.raw_inputs,
                i.I,
                i.gap,
                i.difficulty,
                i.momentum,
                (SELECT COUNT(*) FROM depends d WHERE d.work_id = w.id) AS depend_count
            FROM works w
            JOIN links l ON l.work_id = w.id
            JOIN repos r ON r.id = l.repo_id
            JOIN repo_scores s ON s.repo_id = r.id
            JOIN impact i ON i.work_id = w.id
            WHERE s.badge = 'Dormant'
              AND l.confidence >= ?
            """,
            (min_conf,),
        ).fetchall()

        results = []
        for row in rows:
            raw_inputs = {}
            if row["raw_inputs"]:
                try:
                    raw_inputs = json.loads(row["raw_inputs"])
                except Exception:
                    pass

            # License flag
            has_license = bool(row["license"])
            license_flag = None if has_license else "License-blocked"

            # License status filter
            if license_status == "licensed" and not has_license:
                continue
            if license_status == "unlicensed" and has_license:
                continue

            # Difficulty filter
            if difficulty and row["difficulty"] != difficulty:
                continue

            # Field filter
            if field and row["field"] and field.lower() not in row["field"].lower():
                continue

            # Language filter (best-effort from raw_inputs JSON)
            if language:
                # Look for language info nested in raw_inputs (GitHub data stored under H or V keys)
                detected_lang = None
                for key in ("H", "V", "languages"):
                    sub = raw_inputs.get(key) or {}
                    detected_lang = sub.get("primary_language") or sub.get("language")
                    if detected_lang:
                        break
                if not detected_lang:
                    # Try top-level
                    detected_lang = raw_inputs.get("primary_language") or raw_inputs.get("language")
                if detected_lang and language.lower() not in detected_lang.lower():
                    continue
                # If no language detected, include the row (cannot filter what is unknown)

            gap = row["gap"] or 0.0
            depend_count = row["depend_count"] or 0
            board_key = calculate_board_ranking_key(gap, depend_count)

            results.append({
                "work_id": row["work_id"],
                "doi": row["doi"],
                "title": row["title"],
                "year": row["year"],
                "cited_by_count": row["cited_by"],
                "field": row["field"],
                "repo_name": row["repo_name"],
                "license": row["license"],
                "license_flag": license_flag,
                "badge": row["badge"],
                "vitality": row["V"],
                "link_confidence": row["confidence"],
                "impact": row["I"],
                "gap": gap,
                "difficulty": row["difficulty"],
                "depend_count": depend_count,
                "board_ranking_key": board_key,
            })

        # Sort by board ranking key descending
        results.sort(key=lambda x: x["board_ranking_key"], reverse=True)
        results = results[:limit]

        return {
            "count": len(results),
            "filters": {
                "field": field,
                "language": language,
                "difficulty": difficulty,
                "min_conf": min_conf,
                "license_status": license_status,
            },
            "results": results,
        }
    finally:
        conn.close()



# ---------------------------------------------------------------------------
# POST /api/depend
# ---------------------------------------------------------------------------

class DependRequest(BaseModel):
    doi: str


@router.post("/depend")
def vote_depend(
    body: DependRequest,
    request: Request,
    response: Response,
) -> Dict[str, Any]:
    """Record that the calling user depends on the paper identified by DOI.

    Uses a cookie identity. Unique constraint prevents duplicate votes.
    Returns the updated depend_count.
    """
    normalized = clean_doi(body.doi)
    conn = get_connection()
    try:
        identity = _get_or_create_identity(request, response, conn)

        # Look up work_id
        cur = conn.execute(
            "SELECT id FROM works WHERE doi = ? OR doi = ? LIMIT 1",
            (normalized, body.doi),
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Paper with DOI '{normalized}' not found in database")
        work_id = row["id"]

        # Insert vote (ignore if duplicate)
        already_voted = False
        try:
            conn.execute(
                "INSERT INTO depends (identity, work_id) VALUES (?, ?)",
                (identity, work_id),
            )
        except Exception as exc:
            if "UNIQUE constraint failed" in str(exc):
                already_voted = True
            else:
                raise

        conn.commit()

        # Return current depend_count
        count_row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM depends WHERE work_id = ?",
            (work_id,),
        ).fetchone()
        depend_count = count_row["cnt"] if count_row else 0

        return {
            "doi": normalized,
            "work_id": work_id,
            "depend_count": depend_count,
            "already_voted": already_voted,
        }
    finally:
        conn.close()



# ---------------------------------------------------------------------------
# GET /api/institution/{openalex_id}/audit
# ---------------------------------------------------------------------------

@router.get("/institution/{openalex_id}/audit")
def institution_audit(openalex_id: str) -> Dict[str, Any]:
    """Audit research software health for an institution.

    Fetches up to 100 recent works for the institution from OpenAlex,
    then checks which are scored in the local DB. Returns link coverage,
    badge distribution, and most-at-risk repos (by gap desc).
    """
    oa = OpenAlexClient()

    # Fetch up to 100 works via cached client
    filter_str = f"authorships.institutions.id:{openalex_id}"
    try:
        api_result = oa.list_works(filter=filter_str, per_page=100)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"OpenAlex API error: {exc}")

    api_works = api_result.get("results") or []
    total_from_api = api_result.get("meta", {}).get("count", len(api_works))
    capped = len(api_works) >= 100 and total_from_api > 100

    # Build DOI / openalex_id list
    doi_list = []
    oa_id_list = []
    for w in api_works:
        raw_doi = w.get("doi") or ""
        cleaned = clean_doi(raw_doi) if raw_doi else ""
        if cleaned:
            doi_list.append(cleaned)
        oa_id = w.get("id") or ""
        if oa_id:
            oa_id_list.append(oa_id)

    conn = get_connection()
    try:
        # Check which works exist in local DB with scores
        badge_distribution: Dict[str, int] = {"Healthy": 0, "Dormant": 0, "Fragile": 0, "Unlinked": 0}
        at_risk_repos: List[Dict[str, Any]] = []
        works_in_db = 0

        for w in api_works:
            raw_doi = w.get("doi") or ""
            cleaned_doi = clean_doi(raw_doi) if raw_doi else ""
            oa_id = w.get("id") or ""

            params: list = []
            clauses: list = []
            if cleaned_doi:
                clauses.append("w.doi = ?")
                params.append(cleaned_doi)
            if oa_id:
                clauses.append("w.openalex_id = ?")
                params.append(oa_id)
            if not clauses:
                continue

            where = " OR ".join(clauses)
            row = conn.execute(
                f"""
                SELECT w.id AS work_id, w.doi, w.title,
                       s.badge, s.V,
                       i.gap, i.I,
                       r.full_name AS repo_name,
                       l.confidence
                FROM works w
                LEFT JOIN links l ON l.work_id = w.id AND l.confidence >= 0.65
                LEFT JOIN repos r ON r.id = l.repo_id
                LEFT JOIN repo_scores s ON s.repo_id = r.id
                LEFT JOIN impact i ON i.work_id = w.id
                WHERE {where}
                ORDER BY l.confidence DESC
                LIMIT 1
                """,
                params,
            ).fetchone()

            if not row:
                continue

            works_in_db += 1
            badge = row["badge"] or "Unlinked"
            badge_distribution[badge] = badge_distribution.get(badge, 0) + 1

            gap = row["gap"]
            if gap is not None and gap > 0:
                at_risk_repos.append({
                    "doi": row["doi"],
                    "title": w.get("title") or "",
                    "repo_name": row["repo_name"],
                    "badge": badge,
                    "vitality": row["V"],
                    "impact": row["I"],
                    "gap": gap,
                    "link_confidence": row["confidence"],
                })

        # Sort at-risk repos by gap descending
        at_risk_repos.sort(key=lambda x: x["gap"] or 0.0, reverse=True)

        link_coverage_pct = round(works_in_db / len(api_works) * 100, 1) if api_works else 0.0

        return {
            "openalex_institution_id": openalex_id,
            "total_works_from_api": total_from_api,
            "capped_at": 100 if capped else None,
            "works_fetched": len(api_works),
            "works_in_db": works_in_db,
            "progress": f"{works_in_db}/{len(api_works)} scored",
            "link_coverage_pct": link_coverage_pct,
            "badge_distribution": badge_distribution,
            "most_at_risk": at_risk_repos[:20],
        }
    finally:
        conn.close()


@router.get("/methodology/example")
def get_methodology_worked_example() -> Dict[str, Any]:
    """Return a real worked arithmetic example of Kindling scoring from the database (SPEC 8.11)."""
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT w.title, w.doi, w.year, w.cited_by,
                   r.full_name AS repo_name,
                   s.R, s.S, s.B, s.H, s.V, s.badge, s.raw_inputs,
                   i.I, i.gap
            FROM works w
            JOIN links l ON l.work_id = w.id
            JOIN repos r ON r.id = l.repo_id
            JOIN repo_scores s ON s.repo_id = r.id
            JOIN impact i ON i.work_id = w.id
            WHERE w.doi = '10.1109/iccv48922.2021.00209'
               OR (s.badge = 'Dormant' AND i.gap > 30)
            ORDER BY (CASE WHEN w.doi = '10.1109/iccv48922.2021.00209' THEN 0 ELSE 1 END), i.gap DESC
            LIMIT 1;
            """
        ).fetchone()

        if not row:
            row = conn.execute(
                """
                SELECT w.title, w.doi, w.year, w.cited_by,
                       r.full_name AS repo_name,
                       s.R, s.S, s.B, s.H, s.V, s.badge, s.raw_inputs,
                       i.I, i.gap
                FROM works w
                JOIN links l ON l.work_id = w.id
                JOIN repos r ON r.id = l.repo_id
                JOIN repo_scores s ON s.repo_id = r.id
                JOIN impact i ON i.work_id = w.id
                LIMIT 1;
                """
            ).fetchone()

        if not row:
            raise HTTPException(status_code=404, detail="No scored records found for worked example")

        raw_inputs = json.loads(row["raw_inputs"]) if row["raw_inputs"] else {}
        R_val = float(row["R"] or 0.0)
        S_val = float(row["S"] or 0.0)
        B_val = float(row["B"] or 0.0)
        H_val = float(row["H"] or 0.0)
        V_val = float(row["V"] or 0.0)
        I_val = float(row["I"] or 0.0)
        gap_val = float(row["gap"] or 0.0)

        r_input = raw_inputs.get("R", {})
        months = r_input.get("months_since_last_commit", 48)

        s_input = raw_inputs.get("S", {})
        close_rate = s_input.get("close_rate", 0.4)
        median_days = s_input.get("median_days_to_response", 60.0)

        b_input = raw_inputs.get("B", {})
        bus_factor = b_input.get("bus_factor", 0)

        return {
            "paper_title": row["title"],
            "doi": row["doi"],
            "citations": row["cited_by"],
            "year": row["year"],
            "repo_name": row["repo_name"],
            "months_since_commit": round(months),
            "sub_scores": {
                "R": {
                    "name": "Recency",
                    "weight": 0.35,
                    "value": round(R_val, 1),
                    "weighted": round(0.35 * R_val, 1),
                    "reason": f"Last commit {round(months)} months ago (exponential decay)"
                },
                "S": {
                    "name": "Responsiveness",
                    "weight": 0.25,
                    "value": round(S_val, 1),
                    "weighted": round(0.25 * S_val, 1),
                    "reason": f"{round(close_rate * 100)}% 24-month close rate, {round(median_days)}d median response"
                },
                "B": {
                    "name": "Contributor spread",
                    "weight": 0.15,
                    "value": round(B_val, 1),
                    "weighted": round(0.15 * B_val, 1),
                    "reason": f"Bus factor {bus_factor}"
                },
                "H": {
                    "name": "Hygiene",
                    "weight": 0.25,
                    "value": round(H_val, 1),
                    "weighted": round(0.25 * H_val, 1),
                    "reason": "Five 20-point factors: license, install, CI, citation CFF, pin"
                }
            },
            "vitality": round(V_val, 1),
            "impact": round(I_val, 1),
            "neglect_gap": round(gap_val, 1),
            "badge": row["badge"]
        }
    finally:
        conn.close()



# ---------------------------------------------------------------------------
# GET /api/badge/{doi}.svg
# ---------------------------------------------------------------------------

def _build_svg(badge_label: str) -> str:
    """Build a self-contained shields.io-style SVG for the given badge label."""
    color = _BADGE_COLORS.get(badge_label, _BADGE_COLORS["Unlinked"])
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="120" height="20">'
        f'<rect width="120" height="20" rx="3" fill="#555"/>'
        f'<rect x="60" width="60" height="20" rx="3" fill="{color}"/>'
        f'<rect x="57" width="3" height="20" fill="{color}"/>'
        f'<text x="30" y="14" font-family="DejaVu Sans,Verdana,Geneva,sans-serif" font-size="11" fill="white" text-anchor="middle">kindling</text>'
        f'<text x="90" y="14" font-family="DejaVu Sans,Verdana,Geneva,sans-serif" font-size="11" fill="white" text-anchor="middle">{badge_label}</text>'
        f'</svg>'
    )
    return svg


@router.get("/badge/{doi:path}.svg")
def get_badge_svg(doi: str) -> Response:
    """Return an SVG badge showing the Kindling vitality verdict for a paper DOI.

    Path parameter: doi (without .svg extension - FastAPI strips it via the path route).
    Set Content-Type to image/svg+xml. No external assets.
    """
    # The route captures "10.1234/test" from "/badge/10.1234/test.svg"
    # FastAPI with {doi:path} captures everything including the trailing .svg,
    # so strip it ourselves.
    if doi.endswith(".svg"):
        doi = doi[:-4]

    normalized = clean_doi(doi)
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT s.badge
            FROM works w
            LEFT JOIN links l ON l.work_id = w.id AND l.confidence >= 0.65
            LEFT JOIN repos r ON r.id = l.repo_id
            LEFT JOIN repo_scores s ON s.repo_id = r.id
            WHERE w.doi = ?
            ORDER BY l.confidence DESC
            LIMIT 1
            """,
            (normalized,),
        ).fetchone()

        badge_label = "Unlinked"
        if row and row["badge"]:
            badge_label = row["badge"]

    finally:
        conn.close()


    svg_content = _build_svg(badge_label)
    return Response(
        content=svg_content,
        media_type="image/svg+xml",
        headers={"Cache-Control": "max-age=3600"},
    )
