"""Cache module backed by SQLite api_cache table."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, Optional, Union
import sqlite3

from app.config import get_settings
from app.db import get_db


class CacheError(Exception):
    """Base cache exception."""
    pass


class OfflineCacheMissError(CacheError):
    """Raised when OFFLINE mode is enabled and a cache entry is missing."""
    pass


@dataclass
class CachedResponse:
    key: str
    data: Any
    status_code: int
    headers: Dict[str, str]
    created_at: str
    expires_at: str
    is_expired: bool


def normalize_cache_key(
    method: str,
    url: str,
    params: Optional[Dict[str, Any]] = None,
    body: Optional[Any] = None,
) -> str:
    """Generate a deterministic, canonical cache key.
    
    Any API keys or tokens are stripped from params before key generation.
    """
    method_norm = method.strip().upper()
    url_norm = url.strip()

    # Normalize params, removing any secrets
    param_str = ""
    if params:
        sanitized_params = {}
        for k, v in sorted(params.items()):
            if k.lower() in ("api_key", "token", "access_token", "secret", "authorization"):
                continue
            sanitized_params[k] = v
        if sanitized_params:
            param_str = json.dumps(sanitized_params, sort_keys=True)

    # Normalize body (dict, string, etc.)
    body_str = ""
    if body is not None:
        if isinstance(body, (dict, list)):
            body_str = json.dumps(body, sort_keys=True)
        else:
            body_str = str(body)

    raw = f"{method_norm}:{url_norm}:{param_str}:{body_str}"
    # Use sha256 to produce fixed-length clean key while maintaining human-readable prefix
    key_hash = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    # Format: method_norm:short_url:hash
    clean_url = url_norm.split("?")[0].replace("https://", "").replace("http://", "")
    return f"{method_norm}:{clean_url}:{key_hash}"


class CacheManager:
    """Manages reading and writing to SQLite api_cache."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.db_path = db_path

    def get(
        self,
        key: str,
        include_expired: bool = False,
        allow_expired_in_offline: bool = True,
    ) -> Optional[CachedResponse]:
        """Retrieve a response from cache if available.
        
        If include_expired is True, returns CachedResponse with is_expired=True instead of None.
        """
        settings = get_settings()
        now_iso = datetime.now(timezone.utc).isoformat()

        with get_db(self.db_path) as conn:
            cursor = conn.execute(
                "SELECT key, response, status_code, headers, created_at, expires_at FROM api_cache WHERE key = ?",
                (key,),
            )
            row = cursor.fetchone()

        if not row:
            if settings.OFFLINE:
                raise OfflineCacheMissError(f"OFFLINE mode active and no cached response found for key: {key}")
            return None

        key_val, response_json, status_code, headers_json, created_at, expires_at = row
        is_expired = expires_at < now_iso

        if is_expired:
            if settings.OFFLINE and allow_expired_in_offline:
                # In offline mode, serve cached data even if technically expired
                pass
            elif include_expired:
                # Return expired entry for conditional revalidation (ETag)
                pass
            else:
                return None

        try:
            data = json.loads(response_json)
        except json.JSONDecodeError:
            data = response_json

        headers = {}
        if headers_json:
            try:
                headers = json.loads(headers_json)
            except json.JSONDecodeError:
                pass

        return CachedResponse(
            key=key_val,
            data=data,
            status_code=status_code or 200,
            headers=headers,
            created_at=created_at or "",
            expires_at=expires_at,
            is_expired=is_expired,
        )

    def set(
        self,
        key: str,
        data: Any,
        ttl_seconds: int,
        status_code: int = 200,
        headers: Optional[Dict[str, str]] = None,
    ) -> None:
        """Store response data in the cache with a specified TTL."""
        now = datetime.now(timezone.utc)
        expires_at = (now + timedelta(seconds=ttl_seconds)).isoformat()
        created_at = now.isoformat()

        response_json = json.dumps(data) if not isinstance(data, str) else data
        headers_json = json.dumps(headers or {})

        with get_db(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO api_cache (key, response, status_code, headers, created_at, expires_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    response = excluded.response,
                    status_code = excluded.status_code,
                    headers = excluded.headers,
                    created_at = excluded.created_at,
                    expires_at = excluded.expires_at;
                """,
                (key, response_json, status_code, headers_json, created_at, expires_at),
            )

    def delete(self, key: str) -> bool:
        """Delete an entry from the cache."""
        with get_db(self.db_path) as conn:
            cursor = conn.execute("DELETE FROM api_cache WHERE key = ?", (key,))
            return cursor.rowcount > 0

    def clear_expired(self) -> int:
        """Remove all expired entries from cache."""
        now_iso = datetime.now(timezone.utc).isoformat()
        with get_db(self.db_path) as conn:
            cursor = conn.execute("DELETE FROM api_cache WHERE expires_at < ?", (now_iso,))
            return cursor.rowcount


default_cache = CacheManager()
