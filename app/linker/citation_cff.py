"""CITATION.cff parser for DOI matching against paper DOIs."""

import logging
from typing import Any, Dict, Optional, Tuple
import yaml
from app.linker.normalizer import clean_doi

logger = logging.getLogger("kindling.linker.citation_cff")


def _extract_doi_from_preferred_citation(pref: Any, target_doi_clean: str) -> Optional[str]:
    """Check if preferred-citation dictionary contains the target DOI."""
    if not isinstance(pref, dict):
        return None

    # Check direct doi field
    direct_doi = pref.get("doi")
    if direct_doi and clean_doi(str(direct_doi)).lower() == target_doi_clean:
        return f"preferred-citation.doi: {direct_doi}"

    # Check identifiers array
    identifiers = pref.get("identifiers")
    if isinstance(identifiers, list):
        for item in identifiers:
            if isinstance(item, dict) and item.get("type", "").lower() == "doi":
                val = item.get("value")
                if val and clean_doi(str(val)).lower() == target_doi_clean:
                    return f"preferred-citation.identifiers: {val}"

    return None


def _check_references_for_doi(refs: Any, target_doi_clean: str) -> bool:
    """Check if target DOI appears inside references list."""
    if not isinstance(refs, list):
        return False

    for ref in refs:
        if isinstance(ref, dict):
            ref_doi = ref.get("doi")
            if ref_doi and clean_doi(str(ref_doi)).lower() == target_doi_clean:
                return True
            identifiers = ref.get("identifiers")
            if isinstance(identifiers, list):
                for item in identifiers:
                    if isinstance(item, dict) and item.get("type", "").lower() == "doi":
                        val = item.get("value")
                        if val and clean_doi(str(val)).lower() == target_doi_clean:
                            return True
    return False


def parse_citation_cff(cff_content: Optional[str], target_doi: str) -> Tuple[bool, bool, Optional[str]]:
    """Parse CITATION.cff YAML content and evaluate match status against target DOI.
    
    Returns:
        (is_own_doi, is_reference_only, snippet)
        
        - is_own_doi: True if target DOI is the repo's OWN top-level doi or preferred-citation doi.
        - is_reference_only: True if target DOI appears ONLY under references.
        - snippet: String snippet describing match location or None.
    """
    if not cff_content or not target_doi:
        return False, False, None

    clean_target = clean_doi(target_doi).lower()
    if not clean_target:
        return False, False, None

    try:
        data = yaml.safe_load(cff_content)
    except Exception as exc:
        logger.debug(f"Failed to parse CITATION.cff YAML: {exc}")
        return False, False, None

    if not isinstance(data, dict):
        return False, False, None

    # 1. Check top-level doi
    top_doi = data.get("doi")
    if top_doi and clean_doi(str(top_doi)).lower() == clean_target:
        return True, False, f"doi: {top_doi}"

    # Check top-level identifiers
    top_identifiers = data.get("identifiers")
    if isinstance(top_identifiers, list):
        for item in top_identifiers:
            if isinstance(item, dict) and item.get("type", "").lower() == "doi":
                val = item.get("value")
                if val and clean_doi(str(val)).lower() == clean_target:
                    return True, False, f"identifiers.doi: {val}"

    # 2. Check preferred-citation
    pref_match = _extract_doi_from_preferred_citation(data.get("preferred-citation"), clean_target)
    if pref_match:
        return True, False, pref_match

    # 3. Check references
    in_references = _check_references_for_doi(data.get("references"), clean_target)
    if in_references:
        return False, True, "DOI found only under references:"

    return False, False, None
