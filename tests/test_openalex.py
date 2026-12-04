"""Tests for OpenAlex client using mocked HTTP transport."""

import json
import httpx
import pytest

from app.cache import CacheManager, OfflineCacheMissError
from app.clients.base import ClientError, RateLimitError
from app.clients.openalex import OpenAlexClient
from app.config import reload_settings


def test_get_work_by_doi_success_and_cache(temp_cache: CacheManager):
    call_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        assert "10.1038/test-doi" in str(request.url)
        return httpx.Response(
            200,
            json={"id": "W123", "doi": "https://doi.org/10.1038/test-doi", "title": "Test Paper"},
        )

    transport = httpx.MockTransport(handler)
    http_client = httpx.Client(transport=transport)
    client = OpenAlexClient(cache=temp_cache, http_client=http_client)

    # First call: hits transport
    res1 = client.get_work_by_doi("10.1038/test-doi")
    assert res1["title"] == "Test Paper"
    assert call_count == 1
    assert not client.last_request_cached

    # Second call: served from cache
    res2 = client.get_work_by_doi("https://doi.org/10.1038/test-doi")
    assert res2["title"] == "Test Paper"
    assert call_count == 1
    assert client.last_request_cached


def test_search_works_and_list_works(temp_cache: CacheManager):
    def handler(request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params)
        return httpx.Response(
            200,
            json={"results": [{"title": "Result 1"}], "meta": {"count": 1, "params": params}},
        )

    client = OpenAlexClient(cache=temp_cache, http_client=httpx.Client(transport=httpx.MockTransport(handler)))

    search_res = client.search_works("bioinformatics", filters={"is_oa": "true"}, per_page=10)
    assert search_res["meta"]["params"]["search"] == "bioinformatics"
    assert search_res["meta"]["params"]["filter"] == "is_oa:true"
    assert search_res["meta"]["params"]["per_page"] == "10"

    list_res = client.list_works(filter="open_access.is_oa:true", per_page=50, cursor="custom_cursor")
    assert list_res["meta"]["params"]["filter"] == "open_access.is_oa:true"
    assert list_res["meta"]["params"]["cursor"] == "custom_cursor"


def test_batch_by_dois_limit_and_filter(temp_cache: CacheManager):
    def handler(request: httpx.Request) -> httpx.Response:
        filter_val = request.url.params.get("filter")
        assert filter_val.startswith("doi:")
        return httpx.Response(
            200,
            json={"results": [{"doi": "10.1001/a"}, {"doi": "10.1002/b"}]},
        )

    client = OpenAlexClient(cache=temp_cache, http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    results = client.batch_by_dois(["10.1001/a", "10.1002/b"])
    assert len(results) == 2

    # Verify exception if > 100 DOIs passed
    over_limit_dois = [f"10.1000/{i}" for i in range(101)]
    with pytest.raises(ValueError, match="at most 100 DOIs"):
        client.batch_by_dois(over_limit_dois)


def test_rate_limit_status_redacts_api_key(temp_cache: CacheManager):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "api_key": "raw_secret_key_12345",
                "rate_limit": {"daily_budget_usd": 1, "daily_remaining_usd": 0.95},
            },
        )

    client = OpenAlexClient(cache=temp_cache, http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    status = client.rate_limit_status()
    assert status["api_key"] == "[REDACTED]"
    assert status["rate_limit"]["daily_remaining_usd"] == 0.95


def test_openalex_rate_limit_backoff(temp_cache: CacheManager):
    call_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        return httpx.Response(429, headers={"retry-after": "0.1"}, text="Rate limit exceeded")

    client = OpenAlexClient(cache=temp_cache, http_client=httpx.Client(transport=httpx.MockTransport(handler)))

    with pytest.raises(RateLimitError):
        client.get_work_by_doi("10.1000/rate-limited")

    # Verify client attempted retries with backoff before raising
    assert call_count > 1


def test_openalex_offline_mode(temp_cache: CacheManager, monkeypatch):
    # Prime cache with one item
    key = "GET:api.openalex.org/works/https://doi.org/10.1000/cached:0f9d9"
    # Set item with realistic cache key using normalize_cache_key
    from app.cache import normalize_cache_key
    real_key = normalize_cache_key("GET", "https://api.openalex.org/works/https://doi.org/10.1000/cached")
    temp_cache.set(real_key, {"id": "W_CACHED", "title": "Offline Work"}, ttl_seconds=1000)

    # Enable OFFLINE mode
    monkeypatch.setenv("OFFLINE", "true")
    reload_settings()

    def forbidden_handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("Network transport should NEVER be called in OFFLINE mode!")

    client = OpenAlexClient(cache=temp_cache, http_client=httpx.Client(transport=httpx.MockTransport(forbidden_handler)))

    # Cached DOI succeeds with zero network calls
    res = client.get_work_by_doi("10.1000/cached")
    assert res["title"] == "Offline Work"
    assert client.last_request_cached

    # Uncached DOI raises OfflineCacheMissError without calling network
    with pytest.raises(OfflineCacheMissError):
        client.get_work_by_doi("10.1000/not-in-cache")
