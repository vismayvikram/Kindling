"""Link data models for paper-to-repo connections."""

from typing import Any, Dict, Optional
from pydantic import BaseModel, Field


class Link(BaseModel):
    """Represents an established or candidate link between an OpenAlex work and a GitHub repository."""

    repo: str  # GitHub full name: "owner/repo" or "NONE"
    tier: str  # "exact", "doi_match", "fuzzy", "unlinked"
    confidence: float = Field(..., ge=0.0, le=1.0)
    evidence: Dict[str, Any] = Field(default_factory=dict)
    tie: bool = False
    adjudicated: bool = False

    @property
    def is_linked(self) -> bool:
        """True if this link points to a valid repository with at least medium confidence (>= 0.65)."""
        return self.tier != "unlinked" and self.repo != "NONE" and self.confidence >= 0.65

    @property
    def is_candidate(self) -> bool:
        """True if this is any candidate link (including low confidence possible matches)."""
        return self.tier != "unlinked" and self.repo != "NONE"

    @property
    def confidence_tier_label(self) -> str:
        """Returns coarse human-readable label: high, medium, low, or unlinked."""
        if not self.is_candidate:
            return "unlinked"
        if self.confidence >= 0.85:
            return "high"
        elif self.confidence >= 0.65:
            return "medium"
        else:
            return "low"
