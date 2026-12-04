"""Paper-to-Repository Link Adjudication (Phase 6)."""

import logging
from typing import Any, Dict, List, Optional
from app.llm.provider import BaseLLMProvider, complete_json, get_provider
from app.llm.schemas import AdjudicationResult
from app.llm.security import SYSTEM_SECURITY_INSTRUCTION, wrap_untrusted_data

logger = logging.getLogger("kindling.llm.adjudicate")


def adjudicate_candidates(
    work: Dict[str, Any],
    candidates: List[Any],
    provider: Optional[BaseLLMProvider] = None,
) -> Optional[Any]:
    """Adjudicate between tied candidate repositories for an OpenAlex work.
    
    Accepts up to 5 candidates and uses LLM reasoning to determine if one candidate
    is the official repository authored or endorsed by the paper creators.
    
    If selected:
    - Sets candidate.adjudicated = True
    - Caps confidence at medium confidence (<= 0.75)
    - Returns the selected candidate Link
    If no match or failure, returns None.
    """
    if not candidates:
        return None

    # Limit to top 5 tied candidates
    candidate_pool = candidates[:5]

    # Format work details safely
    title = work.get("title") or "Untitled Paper"
    abstract = work.get("abstract") or ""
    if not abstract and "abstract_inverted_index" in work:
        from app.clients.openalex import reconstruct_abstract
        abstract = reconstruct_abstract(work["abstract_inverted_index"])

    authors_list = []
    for a in work.get("authorships") or []:
        author_name = (a.get("author") or {}).get("display_name")
        if author_name:
            authors_list.append(author_name)
    authors_str = ", ".join(authors_list[:8])

    work_text = (
        f"Title: {title}\n"
        f"Year: {work.get('year', 'N/A')}\n"
        f"Authors: {authors_str}\n"
        f"Abstract Excerpt: {abstract[:800]}"
    )

    # Format candidates safely
    candidate_blocks: List[str] = []
    candidate_repos = []
    for i, c in enumerate(candidate_pool):
        repo_name = getattr(c, "repo", None) or (c.get("repo") if isinstance(c, dict) else str(c))
        candidate_repos.append(repo_name)
        evidence = getattr(c, "evidence", {}) if hasattr(c, "evidence") else (c.get("evidence", {}) if isinstance(c, dict) else {})
        rule = evidence.get("rule", "unknown")
        snippet = evidence.get("snippet", "") or evidence.get("matched_text", "")
        block = f"Candidate {i+1}: {repo_name}\nMatching Rule: {rule}\nMatched Snippet: {snippet[:200]}"
        candidate_blocks.append(wrap_untrusted_data(f"candidate_{i+1}", block))

    user_prompt = (
        "We have multiple tied candidate code repositories on GitHub for a scientific paper.\n"
        "Your task is to adjudicate whether ONE of the candidate repositories is the genuine, official "
        "codebase created or maintained by the paper authors, or if none can be confirmed.\n\n"
        "PAPER CONTEXT:\n"
        f"{wrap_untrusted_data('paper_context', work_text)}\n\n"
        "CANDIDATE REPOSITORIES:\n"
        + "\n\n".join(candidate_blocks)
        + "\n\nRespond with a candidate_id exactly matching one of the candidate repo names (e.g. 'owner/repo'), "
        "or null if no candidate is convincingly the official code. Provide a concise one-sentence reason."
    )

    try:
        result: AdjudicationResult = complete_json(
            system=SYSTEM_SECURITY_INSTRUCTION,
            user=user_prompt,
            schema=AdjudicationResult,
            provider=provider,
        )
    except Exception as e:
        logger.warning(f"Adjudication LLM call failed: {e}")
        return None

    if not result.candidate_id:
        return None

    # Match selected candidate
    selected_candidate = None
    target_clean = result.candidate_id.strip().lower()

    for c in candidate_pool:
        repo_name = getattr(c, "repo", None) or (c.get("repo") if isinstance(c, dict) else str(c))
        if repo_name and repo_name.strip().lower() == target_clean:
            selected_candidate = c
            break

    if not selected_candidate:
        logger.info(f"Adjudication returned {result.candidate_id} which does not match candidate pool")
        return None

    # Apply adjudication rules:
    # 1. Set adjudicated = True
    # 2. Cap confidence at medium (0.75 max, at least 0.65)
    if hasattr(selected_candidate, "adjudicated"):
        selected_candidate.adjudicated = True
    elif isinstance(selected_candidate, dict):
        selected_candidate["adjudicated"] = True

    current_conf = getattr(selected_candidate, "confidence", 0.70) if hasattr(selected_candidate, "confidence") else selected_candidate.get("confidence", 0.70)
    capped_conf = min(float(current_conf), 0.75)
    if capped_conf < 0.65:
        capped_conf = 0.65  # Medium confidence lower bound

    if hasattr(selected_candidate, "confidence"):
        selected_candidate.confidence = capped_conf
    elif isinstance(selected_candidate, dict):
        selected_candidate["confidence"] = capped_conf

    if hasattr(selected_candidate, "evidence"):
        selected_candidate.evidence["adjudicated"] = True
        selected_candidate.evidence["adjudication_reason"] = result.reason
    elif isinstance(selected_candidate, dict):
        ev = selected_candidate.setdefault("evidence", {})
        ev["adjudicated"] = True
        ev["adjudication_reason"] = result.reason

    return selected_candidate

