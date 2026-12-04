"""Kindling LLM module (Phase 6).

Provides provider-agnostic completion, known problems digest,
candidate match adjudication, and adoption briefs with strict
guardrails and schema validation.
"""

from app.llm.provider import (
    BaseLLMProvider,
    GeminiProvider,
    LLMError,
    MockProvider,
    OpenAIProvider,
    SchemaValidationError,
    complete_json,
    get_provider,
    set_provider,
)
from app.llm.schemas import (
    AdjudicationResult,
    AdoptionBrief,
    CategoryDigest,
    DigestIssue,
    FirstTask,
    ProblemItem,
    RepoDigest,
)
from app.llm.digest import digest
from app.llm.adjudicate import adjudicate_candidates, adjudicate_candidates as adjudicate
from app.llm.brief import brief

__all__ = [
    "BaseLLMProvider",
    "MockProvider",
    "GeminiProvider",
    "OpenAIProvider",
    "LLMError",
    "SchemaValidationError",
    "complete_json",
    "get_provider",
    "set_provider",
    "RepoDigest",
    "CategoryDigest",
    "DigestIssue",
    "AdjudicationResult",
    "AdoptionBrief",
    "FirstTask",
    "ProblemItem",
    "digest",
    "adjudicate",
    "adjudicate_candidates",
    "brief",
]
