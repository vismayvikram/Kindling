"""OpenAlex API client with caching, rate limit tracking, and secret redaction."""

import logging
import time
from typing import Any, Dict, List, Optional
import httpx

from app.cache import CacheManager, default_cache, normalize_cache_key, OfflineCacheMissError
from app.clients.base import ClientError, RateLimitError
from app.config import get_settings

logger = logging.getLogger("kindling.clients.openalex")


def reconstruct_abstract(abstract_inverted_index: Optional[Dict[str, List[int]]]) -> Optional[str]:
    """Pure function to reconstruct text abstract from OpenAlex inverted index.
    
    OpenAlex stores abstracts as an inverted index mapping words to token positions.
    Example: {"The": [0], "study": [1]} -> "The study"
    """
    if not abstract_inverted_index:
        return None

    pos_word_pairs: List[tuple[int, str]] = []
    for word, positions in abstract_inverted_index.items():
        if positions:
            for pos in positions:
                pos_word_pairs.append((pos, word))

    if not pos_word_pairs:
        return None

    # Sort tokens by ascending position
    pos_word_pairs.sort(key=lambda item: item[0])
    return " ".join(word for _, word in pos_word_pairs)


def clean_doi(doi: str) -> str:
    """Normalize DOI string by stripping URL prefixes."""
    cleaned = doi.strip()
    for prefix in ("https://doi.org/", "http://doi.org/", "doi.org/", "doi:"):
        if cleaned.lower().startswith(prefix):
            cleaned = cleaned[len(prefix):]
    return cleaned.strip()


class OpenAlexClient:
    """Client for OpenAlex API with local caching and rate-limit guardrails."""

    BASE_URL = "https://api.openalex.org"

    def __init__(
        self,
        cache: Optional[CacheManager] = None,
        http_client: Optional[httpx.Client] = None,
    ) -> None:
        self.cache = cache or default_cache
        self.http_client = http_client or httpx.Client(timeout=30.0)
        self.last_request_cached: bool = False

    def _sanitize(self, text: str) -> str:
        """Redact API key from text."""
        return get_settings().redact(text)

    def _request(
        self,
        method: str,
        path: str,
        params: Optional[Dict[str, Any]] = None,
        ttl_seconds: Optional[int] = None,
        use_cache: bool = True,
        max_retries: int = 2,
    ) -> Dict[str, Any]:
        """Execute an OpenAlex request with caching, redaction, and backoff."""
        settings = get_settings()
        url = f"{self.BASE_URL}{path}"
        effective_ttl = ttl_seconds if ttl_seconds is not None else settings.openalex_cache_ttl_seconds
        self.last_request_cached = False

        request_params: Dict[str, Any] = dict(params or {})
        if settings.OPENALEX_API_KEY:
            request_params["api_key"] = settings.OPENALEX_API_KEY

        cache_key = normalize_cache_key(method, url, request_params)

        if use_cache:
            try:
                cached = self.cache.get(cache_key)
                if cached is not None:
                    self.last_request_cached = True
                    return cached.data
            except OfflineCacheMissError:
                raise
            except Exception as e:
                logger.warning(self._sanitize(f"Cache get error for {cache_key}: {e}"))

        if settings.OFFLINE:
            raise OfflineCacheMissError(f"OFFLINE mode active and no cached entry for {self._sanitize(url)}")

        headers = {
            "Accept": "application/json",
            "User-Agent": "KindlingResearchApp/1.0 (https://kindling.local; mailto:contact@example.com)",
        }

        retries = 0
        backoff_sec = 2.0

        while True:
            try:
                response = self.http_client.request(
                    method=method,
                    url=url,
                    params=request_params,
                    headers=headers,
                )

                # Check rate limits (429 / 403)
                if response.status_code in (429, 403):
                    retry_after_hdr = response.headers.get("retry-after")
                    wait_time = float(retry_after_hdr) if retry_after_hdr else backoff_sec

                    if retries < max_retries:
                        retries += 1
                        time.sleep(wait_time)
                        backoff_sec *= 2
                        continue

                    raise RateLimitError(
                        f"OpenAlex rate limit exceeded ({response.status_code}) on {path}",
                        retry_after=wait_time,
                    )

                if response.status_code >= 400:
                    sanitized_msg = self._sanitize(response.text)
                    raise ClientError(f"OpenAlex HTTP {response.status_code}: {sanitized_msg}")

                data = response.json()

                if use_cache:
                    try:
                        self.cache.set(
                            cache_key,
                            data,
                            ttl_seconds=effective_ttl,
                            status_code=response.status_code,
                            headers=dict(response.headers),
                        )
                    except Exception as e:
                        logger.warning(self._sanitize(f"Failed to cache OpenAlex response: {e}"))

                return data

            except httpx.RequestError as exc:
                if retries < max_retries:
                    retries += 1
                    time.sleep(backoff_sec)
                    backoff_sec *= 2
                    continue
                sanitized_exc = self._sanitize(str(exc))
                raise ClientError(f"OpenAlex network error: {sanitized_exc}") from None

    def get_work_by_doi(self, doi: str) -> Dict[str, Any]:
        """Fetch a single work by DOI.
        
        Free and uncapped in OpenAlex.
        """
        cleaned = clean_doi(doi)
        path = f"/works/https://doi.org/{cleaned}"
        return self._request("GET", path)

    def search_works(
        self,
        query: str,
        filters: Optional[Dict[str, str]] = None,
        per_page: int = 25,
        cursor: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Search works by text query with optional filters and cursor."""
        params: Dict[str, Any] = {
            "search": query,
            "per_page": per_page,
        }
        if cursor:
            params["cursor"] = cursor
        if filters:
            # filters formatted as filter=key1:val1,key2:val2
            filter_str = ",".join(f"{k}:{v}" for k, v in filters.items())
            params["filter"] = filter_str

        return self._request("GET", "/works", params=params)

    def list_works(
        self,
        filter: str,
        per_page: int = 100,
        cursor: Optional[str] = "*",
    ) -> Dict[str, Any]:
        """List works with filter and cursor pagination."""
        params: Dict[str, Any] = {
            "filter": filter,
            "per_page": per_page,
        }
        if cursor:
            params["cursor"] = cursor

        return self._request("GET", "/works", params=params)

    def batch_by_dois(self, dois: List[str]) -> List[Dict[str, Any]]:
        """Batch lookup works by DOIs (up to 100 per call using pipe-separated filter)."""
        if not dois:
            return []
        if len(dois) > 100:
            raise ValueError(f"batch_by_dois accepts at most 100 DOIs, got {len(dois)}")

        cleaned_dois = [clean_doi(d) for d in dois if d]
        # OpenAlex expects doi:10.1038/...|10.1038/... (or https://doi.org/ prefix)
        pipe_filter = f"doi:{'|'.join(cleaned_dois)}"
        result = self.list_works(filter=pipe_filter, per_page=len(cleaned_dois))
        return result.get("results", [])

    def rate_limit_status(self) -> Dict[str, Any]:
        """Check OpenAlex rate limit status from the /rate-limit endpoint.
        
        Does not use the long-term cache so callers get the current remaining budget.
        """
        data = self._request("GET", "/rate-limit", use_cache=False)
        if isinstance(data, dict) and "api_key" in data:
            data = dict(data)
            data["api_key"] = "[REDACTED]"
        return data
