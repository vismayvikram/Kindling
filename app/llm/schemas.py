"""Pydantic schemas for LLM outputs in Kindling (Phase 6)."""

from typing import Any, Dict, List, Literal, Optional, Union
from pydantic import BaseModel, Field, field_validator


# ==========================================
# 1. Digest Schemas
# ==========================================

class DigestIssue(BaseModel):
    """Representative issue summary."""
    number: int
    summary: str


class CategoryDigest(BaseModel):
    """Category breakdown containing total count and up to 3 representative issues."""
    count: int = 0
    issues: List[DigestIssue] = Field(default_factory=list)


class RepoDigest(BaseModel):
    """Known Problems Digest schema (Module D)."""
    model_config = {"extra": "forbid"}

    reproduction_or_bug: CategoryDigest = Field(default_factory=CategoryDigest)
    install_or_dependency: CategoryDigest = Field(default_factory=CategoryDigest)
    feature_request: CategoryDigest = Field(default_factory=CategoryDigest)
    usage_question: CategoryDigest = Field(default_factory=CategoryDigest)
    other: CategoryDigest = Field(default_factory=CategoryDigest)
    total_issues_analyzed: int = 0

    @property
    def category_counts(self) -> Dict[str, int]:
        return {
            "reproduction_or_bug": self.reproduction_or_bug.count,
            "install_or_dependency": self.install_or_dependency.count,
            "feature_request": self.feature_request.count,
            "usage_question": self.usage_question.count,
            "other": self.other.count,
        }


# ==========================================
# 2. Adjudication Schemas
# ==========================================

class AdjudicationResult(BaseModel):
    """Result of paper-to-repo tie candidate adjudication."""
    candidate_id: Optional[str] = None  # candidate repo full_name, or None
    reason: str


# ==========================================
# 3. Adoption Brief Schemas
# ==========================================

class ProblemItem(BaseModel):
    """Top problem identified in repository."""
    summary: str
    issue_number: Optional[int] = None
    issue_url: Optional[str] = None


class FirstTask(BaseModel):
    """Recommended first task for an adopting contributor."""
    title: str
    why: str
    area: str
    difficulty: Literal["easy", "medium", "hard"]
    issue_number: Optional[int] = None
    issue_url: Optional[str] = None


class AdoptionBrief(BaseModel):
    """Adoption Brief schema (Module D)."""
    model_config = {"extra": "forbid"}

    what_it_does: str
    current_condition: str
    top_problems: List[ProblemItem] = Field(default_factory=list)
    first_tasks: List[FirstTask] = Field(default_factory=list)
    step_zero: str
    first_week_plan: List[str] = Field(default_factory=list)

    @field_validator("first_week_plan", mode="before")
    @classmethod
    def parse_plan(cls, v: Any) -> List[str]:
        if isinstance(v, str):
            lines = [line.strip("- *0123456789. ") for line in v.strip().split("\n") if line.strip()]
            return lines if lines else [v.strip()]
        if isinstance(v, list):
            return [str(item).strip() for item in v if str(item).strip()]
        return []
