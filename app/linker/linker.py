"""Main paper-to-repo linker pipeline, candidate evaluation, and link selector."""

import json
import logging
from typing import Any, Dict, List, Optional, Set
import sqlite3

from app.clients.github import GitHubClient
from app.clients.openalex import OpenAlexClient, reconstruct_abstract
from app.db import get_db
from app.linker.aggregator import is_aggregator_repo
from app.linker.citation_cff import parse_citation_cff
from app.linker.date_window import is_within_date_window
from app.linker.fuzzy import extract_author_surnames, score_fuzzy_candidate
from app.linker.models import Link
from app.linker.normalizer import (
    clean_doi,
    extract_distinctive_tokens,
    extract_doi_variants,
    extract_github_urls,
    normalize_github_url,
)

logger = logging.getLogger("kindling.linker")


def adjudicate(work: Dict[str, Any], candidates: List[Link]) -> Optional[Link]:
    """LLM adjudicator for tied candidates (Phase 6).
    
    Accepts up to 5 candidates, calls app.llm.adjudicate.adjudicate_candidates,
    sets candidate.adjudicated = True, and caps confidence at medium confidence (<= 0.75).
    """
    try:
        from app.llm.adjudicate import adjudicate_candidates
        return adjudicate_candidates(work, candidates)
    except Exception as e:
        logger.warning(f"Adjudication call failed in linker: {e}")
        return None


def best_link(links: List[Link], work: Optional[Dict[str, Any]] = None) -> Optional[Link]:
    """Select the single best link from a candidate list.
    
    Selection rules:
    - Prefer candidates with higher confidence (exact > doi_match CITATION.cff > doi_match readme > fuzzy).
    - If two or more candidates are within 0.10 of each other AND both have same tier:
      - Call adjudicate(work, candidates).
      - If adjudicate returns None, per spec leave tied candidates as low.
      - However: if top candidate is an exact or citation_cff match, preserve its confidence (don't demote)
        since it would be highly unlikely to be wrong.
    - Return highest-confidence linked candidate.
    """
    # All candidates including is_candidate (any confidence)
    all_candidates = [l for l in links if l.is_candidate]
    if not all_candidates:
        unlinked = [l for l in links if not l.is_candidate]
        return unlinked[0] if unlinked else None

    # Sort descending by confidence
    sorted_links = sorted(all_candidates, key=lambda l: l.confidence, reverse=True)

    top = sorted_links[0]

    if top.tie:
        if work:
            adjudicated = adjudicate(work, sorted_links)
            if adjudicated is not None:
                return adjudicated

        # For exact URL matches or CITATION.cff own DOI, the source URL is strong evidence;
        # do not demote to 0.49 — keep at original confidence so is_linked remains True.
        rule = top.evidence.get("rule", "")
        if rule in ("exact_url_in_work", "citation_cff_own_doi"):
            return top

        # For readme DOI matches, rank by fuzzy breakdown if available
        if rule == "readme_doi_match":
            # Try to pick the best from tied readme doi-match candidates
            # by comparing their fuzzy breakdown (author+title scores)
            def readme_rank(l: Link) -> float:
                bd = l.evidence.get("fuzzy_breakdown") or {}
                return (bd.get("author_match_score", 0) * 2 + bd.get("title_overlap_score", 0))

            sorted_by_quality = sorted(
                [l for l in sorted_links if l.tie and l.evidence.get("rule") == "readme_doi_match"],
                key=readme_rank, reverse=True,
            )
            if sorted_by_quality:
                best_readme = sorted_by_quality[0]
                # Only return if it has a meaningful quality lead
                if sorted_by_quality and (len(sorted_by_quality) < 2 or
                        readme_rank(sorted_by_quality[0]) > readme_rank(sorted_by_quality[1]) + 0.05):
                    return best_readme

        # Spec: leave tied candidates as low confidence
        demoted = top.model_copy(update={"confidence": min(top.confidence, 0.49)})
        return demoted

    return top


def _fetch_repo_graphql(github: GitHubClient, owner: str, name: str) -> Optional[Dict[str, Any]]:
    """Fetch repository metadata and files in a single GraphQL query."""
    query = """
    query($owner: String!, $name: String!) {
      repository(owner: $owner, name: $name) {
        nameWithOwner
        isFork
        isEmpty
        isArchived
        createdAt
        description
        parent {
          nameWithOwner
        }
        citationCff: object(expression: "HEAD:CITATION.cff") {
          ... on Blob {
            text
          }
        }
        citationCffLower: object(expression: "HEAD:citation.cff") {
          ... on Blob {
            text
          }
        }
        readme: object(expression: "HEAD:README.md") {
          ... on Blob {
            text
          }
        }
        readmeUpper: object(expression: "HEAD:README") {
          ... on Blob {
            text
          }
        }
      }
    }
    """
    try:
        res = github.graphql(query, {"owner": owner, "name": name})
        data = res.get("data", {})
        repo = data.get("repository")
        if not repo:
            return None

        # Consolidate citationCff text
        cff_text = None
        if repo.get("citationCff") and repo["citationCff"].get("text"):
            cff_text = repo["citationCff"]["text"]
        elif repo.get("citationCffLower") and repo["citationCffLower"].get("text"):
            cff_text = repo["citationCffLower"]["text"]

        # Consolidate readme text
        readme_text = None
        if repo.get("readme") and repo["readme"].get("text"):
            readme_text = repo["readme"]["text"]
        elif repo.get("readmeUpper") and repo["readmeUpper"].get("text"):
            readme_text = repo["readmeUpper"]["text"]

        return {
            "nameWithOwner": repo.get("nameWithOwner"),
            "full_name": repo.get("nameWithOwner"),
            "isFork": repo.get("isFork", False),
            "isEmpty": repo.get("isEmpty", False),
            "isArchived": repo.get("isArchived", False),
            "createdAt": repo.get("createdAt"),
            "description": repo.get("description"),
            "parent": repo.get("parent"),
            "citationCff": cff_text,
            "readme": readme_text,
        }
    except Exception as exc:
        logger.debug(f"GraphQL fetch failed for {owner}/{name}: {exc}")
        return None


def _load_cached_links_from_db(conn: sqlite3.Connection, doi: str, openalex_id: Optional[str]) -> Optional[List[Link]]:
    """Check if links for this work already exist in the SQLite database."""
    try:
        work_row = None
        if doi:
            cur = conn.execute("SELECT id FROM works WHERE doi = ?", (doi,))
            work_row = cur.fetchone()
        if not work_row and openalex_id:
            cur = conn.execute("SELECT id FROM works WHERE openalex_id = ?", (openalex_id,))
            work_row = cur.fetchone()

        if not work_row:
            return None

        work_id = work_row["id"]
        cur = conn.execute(
            """
            SELECT l.tier, l.confidence, l.evidence, r.full_name
            FROM links l
            JOIN repos r ON l.repo_id = r.id
            WHERE l.work_id = ?
            ORDER BY l.confidence DESC
            """,
            (work_id,),
        )
        rows = cur.fetchall()
        if not rows:
            return None

        links: List[Link] = []
        for r in rows:
            ev = json.loads(r["evidence"]) if r["evidence"] else {}
            links.append(
                Link(
                    repo=r["full_name"],
                    tier=r["tier"],
                    confidence=float(r["confidence"]),
                    evidence=ev,
                )
            )
        return links
    except Exception as exc:
        logger.debug(f"Error checking existing links in DB: {exc}")
        return None


def _persist_links_to_db(
    conn: sqlite3.Connection,
    work: Dict[str, Any],
    links: List[Link],
) -> None:
    """Persist work and links with evidence to SQLite."""
    try:
        doi = clean_doi(work.get("doi"))
        openalex_id = work.get("id")
        title = work.get("title")
        year = work.get("publication_year")
        abstract = work.get("abstract") or reconstruct_abstract(work.get("abstract_inverted_index"))
        cited_by = work.get("cited_by_count", 0)
        oa_url = (work.get("open_access") or {}).get("oa_url")
        percentile = work.get("citation_normalized_percentile", {}).get("value") if isinstance(work.get("citation_normalized_percentile"), dict) else None
        field = work.get("primary_topic", {}).get("field", {}).get("display_name") if isinstance(work.get("primary_topic"), dict) else None

        counts_by_year_json = json.dumps(work.get("counts_by_year")) if work.get("counts_by_year") else None

        # Insert or update work
        cur = conn.execute(
            """
            INSERT INTO works (openalex_id, doi, title, year, abstract, cited_by, counts_by_year, percentile, field, oa_url)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(openalex_id) DO UPDATE SET
                doi = excluded.doi,
                title = excluded.title,
                year = excluded.year,
                abstract = excluded.abstract,
                cited_by = excluded.cited_by,
                counts_by_year = excluded.counts_by_year,
                percentile = excluded.percentile,
                field = excluded.field,
                oa_url = excluded.oa_url
            RETURNING id;
            """,
            (openalex_id, doi, title, year, abstract, cited_by, counts_by_year_json, percentile, field, oa_url),
        )
        work_row = cur.fetchone()
        if not work_row:
            cur = conn.execute("SELECT id FROM works WHERE openalex_id = ? OR doi = ?", (openalex_id, doi))
            work_row = cur.fetchone()
        work_id = work_row["id"]

        for l in links:
            if not l.is_linked:
                continue

            # Insert or ignore repo
            cur = conn.execute(
                """
                INSERT INTO repos (full_name)
                VALUES (?)
                ON CONFLICT(full_name) DO UPDATE SET full_name = excluded.full_name
                RETURNING id;
                """,
                (l.repo,),
            )
            repo_row = cur.fetchone()
            if not repo_row:
                cur = conn.execute("SELECT id FROM repos WHERE full_name = ?", (l.repo,))
                repo_row = cur.fetchone()
            repo_id = repo_row["id"]

            ev_json = json.dumps(l.evidence)
            conn.execute(
                """
                INSERT INTO links (work_id, repo_id, tier, confidence, evidence, adjudicated)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(work_id, repo_id) DO UPDATE SET
                    tier = excluded.tier,
                    confidence = excluded.confidence,
                    evidence = excluded.evidence,
                    adjudicated = excluded.adjudicated;
                """,
                (work_id, repo_id, l.tier, l.confidence, ev_json, 1 if getattr(l, "adjudicated", False) else 0),
            )
    except Exception as exc:
        logger.warning(f"Error persisting links to DB: {exc}")


def link_work(
    work: Dict[str, Any],
    openalex_client: Optional[OpenAlexClient] = None,
    github_client: Optional[GitHubClient] = None,
    db: Optional[sqlite3.Connection] = None,
    persist: bool = True,
    resumable: bool = True,
) -> List[Link]:
    """Link an OpenAlex research work to candidate GitHub repositories.
    
    Follows confidence tiers:
    1. Exact: a github.com URL in the reassembled abstract or location/landing page fields.
    2. DOI match: GitHub code/repo search for DOI in README or CITATION.cff.
    3. Fuzzy: Repo search by distinctive title tokens & author names; scored 0.0 - 1.0.
    4. Tie detection: candidates within 0.1 of each other are flagged with tie=True.
    5. Fallback: Unlinked if no candidate passes thresholds.
    """
    doi = clean_doi(work.get("doi"))
    openalex_id = work.get("id")

    # Resumable check: if already in DB, return stored links
    if resumable:
        if db is not None:
            cached_links = _load_cached_links_from_db(db, doi, openalex_id)
            if cached_links:
                return cached_links
        else:
            try:
                with get_db() as conn:
                    cached_links = _load_cached_links_from_db(conn, doi, openalex_id)
                    if cached_links:
                        return cached_links
            except Exception:
                pass

    github = github_client or GitHubClient()
    candidates: List[Link] = []
    seen_repos: Set[str] = set()

    # ---------------------------------------------------------
    # Tier 1: Exact match
    # ---------------------------------------------------------
    abstract = work.get("abstract")
    if not abstract and work.get("abstract_inverted_index"):
        abstract = reconstruct_abstract(work["abstract_inverted_index"])

    text_sources = [abstract or ""]
    # Check location fields
    for loc_key in ("primary_location", "best_oa_location"):
        loc = work.get(loc_key)
        if isinstance(loc, dict):
            if loc.get("landing_page_url"):
                text_sources.append(loc["landing_page_url"])
            if loc.get("pdf_url"):
                text_sources.append(loc["pdf_url"])

    for loc in work.get("locations", []):
        if isinstance(loc, dict):
            if loc.get("landing_page_url"):
                text_sources.append(loc["landing_page_url"])

    for src in text_sources:
        extracted = extract_github_urls(src)
        for repo_name in extracted:
            repo_norm = normalize_github_url(repo_name)
            if not repo_norm:
                continue

            owner, name = repo_norm.split("/")
            repo_meta = _fetch_repo_graphql(github, owner, name)
            canonical_name = repo_norm
            if repo_meta:
                if repo_meta.get("isFork") and repo_meta.get("parent"):
                    canonical_name = repo_meta["parent"]["nameWithOwner"]
                else:
                    canonical_name = repo_meta["nameWithOwner"]

            if canonical_name.lower() not in seen_repos:
                seen_repos.add(canonical_name.lower())
                candidates.append(
                    Link(
                        repo=canonical_name,
                        tier="exact",
                        confidence=0.95,
                        evidence={
                            "rule": "exact_url_in_work",
                            "matched_url": repo_name,
                            "snippet": f"Found URL in work metadata: {repo_name}",
                        },
                    )
                )

    # If high-confidence exact match found, we still check DOI match for completeness
    # but exact match is already high confidence.

    # ---------------------------------------------------------
    # Tier 2: DOI match
    # ---------------------------------------------------------
    if doi:
        doi_variants = extract_doi_variants(doi)
        doi_candidate_names: List[str] = []

        # 1. Code search for DOI variants
        for d_var in doi_variants[:2]:
            try:
                code_res = github.rest_get(
                    "/search/code",
                    params={"q": f'"{d_var}"'},
                    use_cache=True,
                )
                for item in code_res.get("items", [])[:10]:
                    r = item.get("repository") or {}
                    fn = r.get("full_name")
                    if fn and fn.lower() not in [n.lower() for n in doi_candidate_names]:
                        doi_candidate_names.append(fn)
            except Exception as exc:
                logger.debug(f"Code search skipped or rate limited: {exc}")

        # 2. Repo search for primary DOI variant
        try:
            repo_res = github.rest_get(
                "/search/repositories",
                params={"q": f'"{doi_variants[0]}"'},
                use_cache=True,
            )
            for item in repo_res.get("items", [])[:5]:
                fn = item.get("full_name")
                if fn and fn.lower() not in [n.lower() for n in doi_candidate_names]:
                    doi_candidate_names.append(fn)
        except Exception as exc:
            logger.debug(f"Repo search for DOI skipped: {exc}")

        # Evaluate each DOI candidate repo
        for cand_name in doi_candidate_names:
            if "/" not in cand_name:
                continue
            owner, name = cand_name.split("/")
            repo_meta = _fetch_repo_graphql(github, owner, name)
            if not repo_meta:
                continue

            # Exclude forks -> use upstream
            target_meta = repo_meta
            target_name = repo_meta["nameWithOwner"]
            if repo_meta.get("isFork") and repo_meta.get("parent"):
                parent_fn = repo_meta["parent"]["nameWithOwner"]
                if "/" in parent_fn:
                    p_owner, p_name = parent_fn.split("/")
                    p_meta = _fetch_repo_graphql(github, p_owner, p_name)
                    if p_meta:
                        target_meta = p_meta
                        target_name = parent_fn

            if target_meta.get("isEmpty"):
                continue

            if target_name.lower() in seen_repos:
                continue

            # Check CITATION.cff
            cff_text = target_meta.get("citationCff")
            is_own_doi, is_ref_only, cff_snippet = parse_citation_cff(cff_text, doi)
            if not is_own_doi and len(doi_variants) > 1:
                # Also check secondary variant
                is_own_doi, is_ref_only, cff_snippet = parse_citation_cff(cff_text, doi_variants[1])

            if is_own_doi:
                seen_repos.add(target_name.lower())
                candidates.append(
                    Link(
                        repo=target_name,
                        tier="doi_match",
                        confidence=0.90,
                        evidence={
                            "rule": "citation_cff_own_doi",
                            "snippet": cff_snippet,
                        },
                    )
                )
                continue

            if is_ref_only:
                # Per spec: A DOI that appears only under references: = NOT a link
                continue

            # Check README mention
            readme_text = target_meta.get("readme") or ""
            doi_in_readme = any(d_var.lower() in readme_text.lower() for d_var in doi_variants)

            if doi_in_readme:
                # Check aggregator exclusion
                if is_aggregator_repo(target_name, target_meta.get("description")):
                    # Per spec: only in README of aggregator = NOT a link
                    continue

                # Check date window
                pub_date = work.get("publication_date") or work.get("publication_year")
                within_12m, diff_months = is_within_date_window(
                    target_meta.get("createdAt"),
                    pub_date,
                    window_months=12,
                )
                if within_12m:
                    # Score candidate's author & title overlap to distinguish primary from secondary repos
                    fuzzy_s, breakdown = score_fuzzy_candidate(target_meta, work)
                    author_score = breakdown.get("author_match_score", 0)
                    title_score = breakdown.get("title_overlap_score", 0)
                    repo_name_lower = target_name.split("/")[-1].lower()
                    title_tokens = extract_distinctive_tokens(work.get("title"))
                    repo_name_in_title = any(t in repo_name_lower for t in title_tokens)

                    # High confidence: strong author OR name-in-title match
                    if author_score >= 0.25 or repo_name_in_title:
                        conf = 0.90
                    # Medium-high: weak author match OR good title overlap
                    elif author_score > 0 or title_score >= 0.25:
                        conf = 0.75
                    else:
                        conf = 0.70

                    seen_repos.add(target_name.lower())
                    candidates.append(
                        Link(
                            repo=target_name,
                            tier="doi_match",
                            confidence=conf,
                            evidence={
                                "rule": "readme_doi_match",
                                "repo_created_at": target_meta.get("createdAt"),
                                "diff_months": round(diff_months, 1),
                                "snippet": f"DOI mentioned in README (created {diff_months:.1f}mo from paper)",
                                "fuzzy_breakdown": breakdown,
                            },
                        )
                    )

    # ---------------------------------------------------------
    # Tier 3: Fuzzy matching
    # ---------------------------------------------------------
    # Only search fuzzy if we do not already have high-confidence exact matches
    # ---------------------------------------------------------
    # Tier 3: Fuzzy matching
    # ---------------------------------------------------------
    # Only search fuzzy if we do not already have high-confidence exact matches
    has_high = any(c.confidence >= 0.85 for c in candidates)
    if not has_high:
        distinctive_tokens = extract_distinctive_tokens(work.get("title"))
        author_surnames = extract_author_surnames(work.get("authorships"))

        fuzzy_repo_names: List[str] = []

        # 1. Distinctive name searches (e.g., 'scipy in:name', 'whisper in:name')
        if distinctive_tokens:
            for tok in distinctive_tokens[:2]:
                if len(tok) >= 4:
                    try:
                        name_res = github.rest_get(
                            "/search/repositories",
                            params={"q": f"{tok} in:name"},
                            use_cache=True,
                        )
                        for item in name_res.get("items", [])[:5]:
                            fn = item.get("full_name")
                            if fn and fn.lower() not in seen_repos and fn.lower() not in [f.lower() for f in fuzzy_repo_names]:
                                fuzzy_repo_names.append(fn)
                    except Exception as exc:
                        logger.debug(f"Fuzzy name search error for {tok}: {exc}")

        # 2. Author user searches (e.g. 'user:BenLangmead', 'user:goodfeli')
        if author_surnames:
            for sname in author_surnames[:2]:
                if len(sname) >= 4:
                    try:
                        user_res = github.rest_get(
                            "/search/repositories",
                            params={"q": f"user:{sname}"},
                            use_cache=True,
                        )
                        for item in user_res.get("items", [])[:5]:
                            fn = item.get("full_name")
                            if fn and fn.lower() not in seen_repos and fn.lower() not in [f.lower() for f in fuzzy_repo_names]:
                                fuzzy_repo_names.append(fn)
                    except Exception as exc:
                        logger.debug(f"Fuzzy author user search error for {sname}: {exc}")

        # 3. Combined query parts
        if distinctive_tokens and len(fuzzy_repo_names) < 8:
            query_parts = distinctive_tokens[:3]
            if author_surnames:
                query_parts.append(author_surnames[0])

            search_query = " ".join(query_parts)
            try:
                search_res = github.rest_get(
                    "/search/repositories",
                    params={"q": search_query},
                    use_cache=True,
                )
                for item in search_res.get("items", [])[:6]:
                    fn = item.get("full_name")
                    if fn and fn.lower() not in seen_repos and fn.lower() not in [f.lower() for f in fuzzy_repo_names]:
                        fuzzy_repo_names.append(fn)
            except Exception as exc:
                logger.debug(f"Fuzzy repo search error: {exc}")

        # Score candidates
        for fn in fuzzy_repo_names:
            if "/" not in fn:
                continue
            owner, name = fn.split("/")
            repo_meta = _fetch_repo_graphql(github, owner, name)
            if not repo_meta:
                continue

            # Exclude forks -> use upstream
            target_meta = repo_meta
            target_name = repo_meta["nameWithOwner"]
            if repo_meta.get("isFork") and repo_meta.get("parent"):
                parent_fn = repo_meta["parent"]["nameWithOwner"]
                if "/" in parent_fn:
                    p_owner, p_name = parent_fn.split("/")
                    p_meta = _fetch_repo_graphql(github, p_owner, p_name)
                    if p_meta:
                        target_meta = p_meta
                        target_name = parent_fn

            if target_meta.get("isEmpty"):
                continue

            if is_aggregator_repo(target_name, target_meta.get("description")):
                continue

            if target_name.lower() in seen_repos:
                continue

            # Check if this repo mentions paper's DOI or arXiv ID in README
            readme_text = target_meta.get("readme") or ""
            doi_variants = extract_doi_variants(doi) if doi else []
            has_doi_in_readme = any(d_var.lower() in readme_text.lower() for d_var in doi_variants) if doi_variants else False

            score, breakdown = score_fuzzy_candidate(target_meta, work)

            pub_date = work.get("publication_date") or work.get("publication_year")
            within_12m, diff_months = is_within_date_window(
                target_meta.get("createdAt"),
                pub_date,
                window_months=12,
            )

            if has_doi_in_readme and within_12m:
                conf = 0.70
                if breakdown.get("author_match_score", 0) > 0 or target_name.split("/")[-1].lower() in [t.lower() for t in distinctive_tokens]:
                    conf = 0.85
                seen_repos.add(target_name.lower())
                candidates.append(
                    Link(
                        repo=target_name,
                        tier="doi_match",
                        confidence=conf,
                        evidence={
                            "rule": "readme_doi_match",
                            "repo_created_at": target_meta.get("createdAt"),
                            "diff_months": round(diff_months, 1),
                            "snippet": f"DOI mentioned in README (created {diff_months:.1f}mo from paper)",
                            "fuzzy_breakdown": breakdown,
                        },
                    )
                )
            elif score >= 0.45:
                # Discard repos without author match created > 24 months after publication
                seen_repos.add(target_name.lower())
                candidates.append(
                    Link(
                        repo=target_name,
                        tier="fuzzy",
                        confidence=score,
                        evidence={
                            "rule": "fuzzy_match",
                            "breakdown": breakdown,
                            "snippet": f"Fuzzy score {score:.2f} (title overlap {breakdown.get('title_overlap_score')}, author {breakdown.get('author_match_score')})",
                        },
                    )
                )

    # ---------------------------------------------------------
    # Tie Detection & Deduplication
    # ---------------------------------------------------------
    # Tier priority (higher = stronger)
    TIER_PRIORITY = {"exact": 4, "citation_cff": 3, "doi_match": 2, "fuzzy": 1, "unlinked": 0}

    # Deduplicate candidates by repo name (case-insensitive), preserving highest confidence
    deduped: Dict[str, Link] = {}
    for c in candidates:
        key = c.repo.lower()
        existing = deduped.get(key)
        if existing is None:
            deduped[key] = c
        else:
            # Prefer higher confidence; break ties by tier priority
            tp_c = TIER_PRIORITY.get(c.tier if c.evidence.get("rule") != "citation_cff_own_doi" else "citation_cff", 0)
            tp_e = TIER_PRIORITY.get(existing.tier if existing.evidence.get("rule") != "citation_cff_own_doi" else "citation_cff", 0)
            if c.confidence > existing.confidence or (c.confidence == existing.confidence and tp_c > tp_e):
                deduped[key] = c

    final_candidates = sorted(deduped.values(), key=lambda l: l.confidence, reverse=True)

    # Mark tie=True only within the top same-tier group if they are within 0.10 of each other
    if len(final_candidates) >= 2:
        top_conf = final_candidates[0].confidence
        top_tier = final_candidates[0].tier
        top_rule = final_candidates[0].evidence.get("rule", "")

        # Only tie if 2nd candidate is also within 0.10 AND same tier/rule type
        second = final_candidates[1]
        gap = top_conf - second.confidence
        same_tier = (second.tier == top_tier) or (
            second.tier == "doi_match" and top_tier == "doi_match"
        )
        if gap <= 0.10 and same_tier:
            for cand in final_candidates:
                cand_gap = top_conf - cand.confidence
                cand_tier = cand.tier
                if cand_gap <= 0.10 and (cand_tier == top_tier or cand_tier == "doi_match"):
                    cand.tie = True

    # No candidates passing thresholds -> Unlinked
    if not final_candidates:
        unlinked_link = Link(
            repo="NONE",
            tier="unlinked",
            confidence=0.0,
            evidence={"rule": "unlinked", "reason": "No candidate passed linking thresholds"},
        )
        final_candidates = [unlinked_link]

    # Persist to DB if requested
    if persist:
        if db is not None:
            _persist_links_to_db(db, work, final_candidates)
        else:
            try:
                with get_db() as conn:
                    _persist_links_to_db(conn, work, final_candidates)
            except Exception as exc:
                logger.warning(f"Could not persist links to database: {exc}")

    return final_candidates
