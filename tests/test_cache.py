"""Tests for SQLite-backed cache module."""

import os
import time
import pytest
from app.cache import CacheManager, OfflineCacheMissError, normalize_cache_key
from app.config import reload_settings


def test_cache_set_and_get(temp_cache: CacheManager):
    key = normalize_cache_key("GET", "https://api.example.com/data", {"q": "search"})
    temp_cache.set(key, {"hello": "world"}, ttl_seconds=60)

    cached = temp_cache.get(key)
    assert cached is not None
    assert cached.data == {"hello": "world"}
    assert cached.status_code == 200
    assert not cached.is_expired


def test_cache_expiration(temp_cache: CacheManager):
    key = "TEST:EXPIRE:1"
    # Set with 1 second TTL
    temp_cache.set(key, {"expired": False}, ttl_seconds=1)
    
    cached = temp_cache.get(key)
    assert cached is not None

    time.sleep(1.1)
    expired_cached = temp_cache.get(key)
    assert expired_cached is None


def test_cache_overwrite(temp_cache: CacheManager):
    key = "TEST:OVERWRITE"
    temp_cache.set(key, {"v": 1}, ttl_seconds=60)
    temp_cache.set(key, {"v": 2}, ttl_seconds=60)

    cached = temp_cache.get(key)
    assert cached is not None
    assert cached.data == {"v": 2}


def test_cache_delete_and_clear_expired(temp_cache: CacheManager):
    temp_cache.set("K1", {"data": 1}, ttl_seconds=1)
    temp_cache.set("K2", {"data": 2}, ttl_seconds=100)

    time.sleep(1.1)
    removed_count = temp_cache.clear_expired()
    assert removed_count == 1

    assert temp_cache.get("K1") is None
    assert temp_cache.get("K2") is not None

    assert temp_cache.delete("K2") is True
    assert temp_cache.get("K2") is None


def test_offline_mode_returns_cached_even_if_expired(temp_cache: CacheManager, monkeypatch):
    key = "TEST:OFFLINE:EXPIRED"
    temp_cache.set(key, {"important": "offline_data"}, ttl_seconds=1)
    time.sleep(1.1)

    # In online mode, expired returns None
    assert temp_cache.get(key) is None

    # Enable OFFLINE mode
    monkeypatch.setenv("OFFLINE", "true")
    reload_settings()

    cached = temp_cache.get(key)
    assert cached is not None
    assert cached.data == {"important": "offline_data"}


def test_offline_mode_raises_on_cache_miss(temp_cache: CacheManager, monkeypatch):
    monkeypatch.setenv("OFFLINE", "true")
    reload_settings()

    with pytest.raises(OfflineCacheMissError):
        temp_cache.get("NON_EXISTENT_KEY")


def test_normalize_cache_key_strips_api_keys():
    k1 = normalize_cache_key("GET", "https://api.example.com", {"api_key": "secret123", "q": "test"})
    k2 = normalize_cache_key("GET", "https://api.example.com", {"api_key": "different_secret", "q": "test"})
    k3 = normalize_cache_key("GET", "https://api.example.com", {"q": "test"})

    assert k1 == k2 == k3
    assert "secret123" not in k1
