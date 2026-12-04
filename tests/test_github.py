"""Tests for GitHub client with mocked HTTP transport."""

import time
import httpx
import pytest

from app.cache import CacheManager, OfflineCacheMissError, normalize_cache_key
from app.clients.base import RateLimitError, ResourceBudgetLimiter
from app.clients.github import GitHubClient
from app.config import reload_settings


def test_graphql_caching(temp_cache: CacheManager):
    call_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        assert "api.github.com/graphql" in str(request.url)
        return httpx.Response(
            200,
            json={"data": {"repository": {"name": "test-repo"}}},
            headers={"x-ratelimit-remaining": "4999", "x-ratelimit-resource": "core"},
        )

    client = GitHubClient(cache=temp_cache, http_client=httpx.Client(transport=httpx.MockTransport(handler)))

    res1 = client.graphql("query { repository { name } }")
    assert res1["data"]["repository"]["name"] == "test-repo"
    assert call_count == 1
    assert not client.last_request_cached

    # Second call should be served from cache
    res2 = client.graphql("query { repository { name } }")
    assert res2["data"]["repository"]["name"] == "test-repo"
    assert call_count == 1
    assert client.last_request_cached


def test_rest_etag_and_304_handling(temp_cache: CacheManager):
    request_headers = []

    def handler(request: httpx.Request) -> httpx.Response:
        request_headers.append(dict(request.headers))
        if request.headers.get("if-none-match") == '"etag-1234"':
            return httpx.Response(304, headers={"etag": '"etag-1234"'})
        return httpx.Response(
            200,
            json={"name": "cached-repo", "stargazers_count": 42},
            headers={"etag": '"etag-1234"', "x-ratelimit-remaining": "4950"},
        )

    client = GitHubClient(cache=temp_cache, http_client=httpx.Client(transport=httpx.MockTransport(handler)))

    # First request: 200 with ETag
    data1 = client.rest_get("/repos/owner/repo")
    assert data1["name"] == "cached-repo"
    assert len(request_headers) == 1
    assert "if-none-match" not in request_headers[0]

    # Expire cache entry manually to force conditional revalidation
    url = f"{client.REST_BASE_URL}/repos/owner/repo"
    cache_key = normalize_cache_key("GET", url)
    entry = temp_cache.get(cache_key)
    assert entry is not None
    # Overwrite with expired TTL
    temp_cache.set(cache_key, entry.data, ttl_seconds=-1, headers=entry.headers)

    # Next call should send If-None-Match: "etag-1234"
    data2 = client.rest_get("/repos/owner/repo")
    assert data2["name"] == "cached-repo"
    assert len(request_headers) == 2
    assert request_headers[1].get("if-none-match") == '"etag-1234"'
    assert client.last_request_cached


def test_github_backoff_on_rate_limit(temp_cache: CacheManager):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            403,
            headers={
                "x-ratelimit-remaining": "0",
                "x-ratelimit-reset": str(int(time.time()) + 15),
                "retry-after": "15",
            },
            text="API rate limit exceeded for user ID 123",
        )

    client = GitHubClient(cache=temp_cache, http_client=httpx.Client(transport=httpx.MockTransport(handler)))

    with pytest.raises(RateLimitError) as exc_info:
        client.rest_get("/repos/test/rate-limited", use_cache=False)

    assert "rate limit" in str(exc_info.value).lower()
    assert exc_info.value.retry_after is not None


def test_resource_budget_limiter_separate_budgets():
    limiter = ResourceBudgetLimiter()

    # Artificially constrain budgets for fast testing
    limiter.budgets["search"] = {"limit": 2, "window": 1.0}
    limiter.budgets["code_search"] = {"limit": 1, "window": 1.0}

    # Code search allows 1
    limiter.check_and_record("code_search", wait_if_needed=False)

    # Second code search without wait should raise RateLimitError
    with pytest.raises(RateLimitError):
        limiter.check_and_record("code_search", wait_if_needed=False)

    # But search budget is unaffected (separate budget!)
    limiter.check_and_record("search", wait_if_needed=False)
    limiter.check_and_record("search", wait_if_needed=False)

    with pytest.raises(RateLimitError):
        limiter.check_and_record("search", wait_if_needed=False)


def test_github_offline_mode(temp_cache: CacheManager, monkeypatch):
    url = "https://api.github.com/repos/offline/test"
    key = normalize_cache_key("GET", url)
    temp_cache.set(key, {"full_name": "offline/test"}, ttl_seconds=1000)

    monkeypatch.setenv("OFFLINE", "true")
    reload_settings()

    def forbidden(request: httpx.Request) -> httpx.Response:
        raise AssertionError("Network transport called in OFFLINE mode!")

    client = GitHubClient(cache=temp_cache, http_client=httpx.Client(transport=httpx.MockTransport(forbidden)))

    res = client.rest_get("/repos/offline/test")
    assert res["full_name"] == "offline/test"
    assert client.last_request_cached

    with pytest.raises(OfflineCacheMissError):
        client.rest_get("/repos/not/cached")
