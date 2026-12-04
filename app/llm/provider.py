"""Provider-agnostic LLM interface for Kindling (Phase 6)."""

import abc
import json
import logging
import re
import time
from typing import Any, Callable, Dict, List, Optional, Type, TypeVar, Union
import httpx
from pydantic import BaseModel, ValidationError

from app.config import get_settings
from app.llm.schemas import (
    AdjudicationResult,
    AdoptionBrief,
    FirstTask,
    ProblemItem,
    RepoDigest,
    CategoryDigest,
    DigestIssue,
)

logger = logging.getLogger("kindling.llm")

T = TypeVar("T", bound=BaseModel)


class LLMError(Exception):
    """Base exception for LLM errors."""
    pass


class SchemaValidationError(LLMError):
    """Exception raised when LLM response does not match the expected schema."""
    pass


class BaseLLMProvider(abc.ABC):
    """Abstract base provider for LLM completion calls."""

    @abc.abstractmethod
    def complete(self, system: str, user: str, schema_dict: Optional[Dict[str, Any]] = None) -> str:
        """Execute completion and return raw JSON string."""
        pass


class MockProvider(BaseLLMProvider):
    """In-memory Mock LLM Provider for offline testing and deterministic unit tests."""

    def __init__(self) -> None:
        self.queue: List[Union[str, Dict[str, Any], Exception]] = []
        self.handler: Optional[Callable[[str, str, Optional[Dict[str, Any]]], str]] = None
        self.call_history: List[Dict[str, Any]] = []

    def queue_response(self, response: Union[str, Dict[str, Any], Exception]) -> None:
        """Queue a specific response or exception for the next completion call."""
        self.queue.append(response)

    def set_handler(self, handler: Optional[Callable[[str, str, Optional[Dict[str, Any]]], str]]) -> None:
        """Set a dynamic handler function."""
        self.handler = handler

    def clear(self) -> None:
        """Reset queue and history."""
        self.queue.clear()
        self.handler = None
        self.call_history.clear()

    def complete(self, system: str, user: str, schema_dict: Optional[Dict[str, Any]] = None) -> str:
        self.call_history.append({"system": system, "user": user, "schema": schema_dict})

        if self.queue:
            item = self.queue.pop(0)
            if isinstance(item, Exception):
                raise item
            if isinstance(item, dict):
                return json.dumps(item)
            return str(item)

        if self.handler:
            return self.handler(system, user, schema_dict)

        # Default fallback response based on schema
        if schema_dict:
            schema_title = schema_dict.get("title", "")
            if "RepoDigest" in schema_title:
                # Find any issue numbers present in the user text to make mock realistic
                nums = [int(m) for m in re.findall(r"(?:Issue #|#)(\d+)", user)][:6]
                return json.dumps({
                    "reproduction_or_bug": {
                        "count": 1 if nums else 0,
                        "issues": [{"number": nums[0], "summary": "Build failure on modern OS"}] if nums else [],
                    },
                    "install_or_dependency": {
                        "count": 1 if len(nums) > 1 else 0,
                        "issues": [{"number": nums[1], "summary": "Dependency conflict with newer libraries"}] if len(nums) > 1 else [],
                    },
                    "feature_request": {"count": 0, "issues": []},
                    "usage_question": {"count": 0, "issues": []},
                    "other": {"count": 0, "issues": []},
                    "total_issues_analyzed": len(nums),
                })
            elif "AdoptionBrief" in schema_title:
                nums = [int(m) for m in re.findall(r"(?:Issue #|#)(\d+)", user)][:3]
                first_task_issue = nums[0] if nums else None
                return json.dumps({
                    "what_it_does": "A research toolkit supporting computational modeling and analysis.",
                    "current_condition": "Codebase is dormant with unpinned dependencies and outdated build configuration.",
                    "top_problems": [
                        {
                            "summary": "Outdated dependencies cause install failures",
                            "issue_number": first_task_issue,
                        }
                    ],
                    "first_tasks": [
                        {
                            "title": "Establish reproducible build and test environment",
                            "why": "Verifies that core modules execute as described in the paper.",
                            "area": "Environment & CI",
                            "difficulty": "easy",
                            "issue_number": first_task_issue,
                        },
                        {
                            "title": "Pin dependency versions in lockfile",
                            "why": "Eliminates modern runtime breakages and library bitrot.",
                            "area": "Dependencies",
                            "difficulty": "medium",
                            "issue_number": None,
                        },
                        {
                            "title": "Add minimal end-to-end integration test",
                            "why": "Provides guardrails for upcoming refactoring and maintenance.",
                            "area": "Testing",
                            "difficulty": "medium",
                            "issue_number": None,
                        },
                    ],
                    "step_zero": "Verify software license and contact author if licensing requires clarification.",
                    "first_week_plan": [
                        "Day 1: Setup isolated Python environment and attempt reproduction.",
                        "Day 2-3: Fix broken dependency pins and resolve setup warnings.",
                        "Day 4-5: Run test suite and configure GitHub Actions workflow.",
                        "Day 6-7: Document reproduction findings in README.",
                    ],
                })
            elif "AdjudicationResult" in schema_title:
                # Find candidate repos mentioned in user text
                candidates = re.findall(r"Candidate \d+: ([\w\.-]+/[\w\.-]+)", user)
                if candidates:
                    return json.dumps({
                        "candidate_id": candidates[0],
                        "reason": "Matches the primary author name and paper title tokens perfectly.",
                    })
                return json.dumps({"candidate_id": None, "reason": "No candidate matches author or paper context."})

        return "{}"


class GeminiProvider(BaseLLMProvider):
    """Google Gemini Provider using plain HTTP via httpx."""

    def __init__(self, api_key: str, model: str = "gemini-1.5-flash", timeout: float = 30.0, temperature: float = 0.1) -> None:
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.temperature = temperature

    def complete(self, system: str, user: str, schema_dict: Optional[Dict[str, Any]] = None) -> str:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent?key={self.api_key}"
        payload: Dict[str, Any] = {
            "system_instruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {
                "temperature": self.temperature,
                "response_mime_type": "application/json",
            },
        }

        # Retries with exponential backoff
        max_retries = 3
        backoff = 1.0

        for attempt in range(max_retries):
            try:
                with httpx.Client(timeout=self.timeout) as client:
                    resp = client.post(url, json=payload)

                if resp.status_code == 200:
                    data = resp.json()
                    candidates = data.get("candidates") or []
                    if not candidates:
                        raise LLMError("Gemini returned empty candidates")
                    content_parts = (candidates[0].get("content") or {}).get("parts") or []
                    if not content_parts:
                        raise LLMError("Gemini returned no text content")
                    return content_parts[0].get("text", "{}")

                if resp.status_code in (429, 500, 502, 503, 504):
                    # Rate limit or server error - backoff and retry
                    time.sleep(backoff)
                    backoff *= 2.0
                    continue

                raise LLMError(f"Gemini API error {resp.status_code}: {resp.text}")

            except (httpx.TimeoutException, httpx.NetworkError) as e:
                if attempt == max_retries - 1:
                    raise LLMError(f"Gemini request network/timeout error: {e}")
                time.sleep(backoff)
                backoff *= 2.0

        raise LLMError("Gemini max retries exhausted")


class OpenAIProvider(BaseLLMProvider):
    """OpenAI / OpenAI-compatible Provider using plain HTTP via httpx."""

    def __init__(self, api_key: str, model: str = "gpt-4o-mini", timeout: float = 30.0, temperature: float = 0.1) -> None:
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.temperature = temperature

    def complete(self, system: str, user: str, schema_dict: Optional[Dict[str, Any]] = None) -> str:
        url = "https://api.openai.com/v1/chat/completions"
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": self.temperature,
            "response_format": {"type": "json_object"},
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        max_retries = 3
        backoff = 1.0

        for attempt in range(max_retries):
            try:
                with httpx.Client(timeout=self.timeout) as client:
                    resp = client.post(url, json=payload, headers=headers)

                if resp.status_code == 200:
                    data = resp.json()
                    choices = data.get("choices") or []
                    if not choices:
                        raise LLMError("OpenAI returned empty choices")
                    return choices[0].get("message", {}).get("content", "{}")

                if resp.status_code in (429, 500, 502, 503, 504):
                    time.sleep(backoff)
                    backoff *= 2.0
                    continue

                raise LLMError(f"OpenAI API error {resp.status_code}: {resp.text}")

            except (httpx.TimeoutException, httpx.NetworkError) as e:
                if attempt == max_retries - 1:
                    raise LLMError(f"OpenAI request network/timeout error: {e}")
                time.sleep(backoff)
                backoff *= 2.0

        raise LLMError("OpenAI max retries exhausted")


# Global active provider
_active_provider: Optional[BaseLLMProvider] = None


def get_provider() -> BaseLLMProvider:
    """Return the active provider or initialize from environment configuration."""
    global _active_provider
    if _active_provider is not None:
        return _active_provider

    settings = get_settings()

    # If offline or no API key, use MockProvider
    if settings.OFFLINE or not settings.LLM_API_KEY:
        _active_provider = MockProvider()
        return _active_provider

    provider_name = settings.LLM_PROVIDER
    if provider_name == "openai":
        _active_provider = OpenAIProvider(
            api_key=settings.LLM_API_KEY,
            model=settings.LLM_MODEL,
            timeout=settings.LLM_TIMEOUT,
            temperature=settings.LLM_TEMPERATURE,
        )
    elif provider_name == "gemini":
        _active_provider = GeminiProvider(
            api_key=settings.LLM_API_KEY,
            model=settings.LLM_MODEL,
            timeout=settings.LLM_TIMEOUT,
            temperature=settings.LLM_TEMPERATURE,
        )
    else:
        _active_provider = MockProvider()

    return _active_provider


def set_provider(provider: Optional[BaseLLMProvider]) -> None:
    """Override active provider (useful in tests)."""
    global _active_provider
    _active_provider = provider


def apply_token_cap(text: str, max_tokens: int) -> str:
    """Cap text by token estimate (~4 chars per token).
    
    If text exceeds max_tokens, truncates the end with an explicit note.
    """
    max_chars = max_tokens * 4
    if len(text) <= max_chars:
        return text
    truncated = text[:max_chars - 60]
    return truncated + "\n[...content truncated to fit token cap...]\n"


def complete_json(
    system: str,
    user: str,
    schema: Union[Type[T], Dict[str, Any]],
    provider: Optional[BaseLLMProvider] = None,
) -> Any:
    """Provider-agnostic interface complete_json(system, user, schema).
    
    Applies token cap, low temperature, timeouts, retries, and schema validation.
    """
    settings = get_settings()
    llm = provider or get_provider()

    # Schema JSON extraction
    schema_dict: Optional[Dict[str, Any]] = None
    is_pydantic = isinstance(schema, type) and issubclass(schema, BaseModel)
    if is_pydantic:
        schema_dict = schema.model_json_schema()
    elif isinstance(schema, dict):
        schema_dict = schema

    # Inject schema instruction if not already present
    schema_instruction = ""
    if schema_dict:
        schema_instruction = f"\nYou MUST respond with valid JSON adhering strictly to this JSON schema:\n{json.dumps(schema_dict, indent=2)}\n"

    # Enforce input token cap
    max_tokens = settings.LLM_MAX_INPUT_TOKENS
    capped_user = apply_token_cap(user, max_tokens)
    full_system = system + schema_instruction

    # Call provider
    raw_response = llm.complete(system=full_system, user=capped_user, schema_dict=schema_dict)

    # Clean markdown backticks if present
    cleaned = raw_response.strip()
    if cleaned.startswith("```json"):
        cleaned = cleaned[7:]
    elif cleaned.startswith("```"):
        cleaned = cleaned[3:]
    if cleaned.endswith("```"):
        cleaned = cleaned[:-3]
    cleaned = cleaned.strip()

    try:
        parsed_json = json.loads(cleaned)
    except json.JSONDecodeError as e:
        raise SchemaValidationError(f"LLM returned invalid JSON: {e}\nRaw output: {raw_response[:200]}")

    if is_pydantic:
        try:
            return schema.model_validate(parsed_json)
        except ValidationError as e:
            raise SchemaValidationError(f"Schema validation failed: {e}")

    return parsed_json

