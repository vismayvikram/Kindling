"""Base classes, exceptions, and rate limiters for external API clients."""

import logging
import time
from typing import Dict, List, Optional
from app.config import get_settings

logger = logging.getLogger("kindling.clients")


class ClientError(Exception):
    """Base exception for client errors."""
    pass


class RateLimitError(ClientError):
    """Raised when an API rate limit is exceeded."""

    def __init__(
        self,
        message: str,
        retry_after: Optional[float] = None,
        reset_at: Optional[float] = None,
        resource: Optional[str] = None,
    ) -> None:
        self.retry_after = retry_after
        self.reset_at = reset_at
        self.resource = resource
        redacted_msg = get_settings().redact(message)
        super().__init__(redacted_msg)


class ResourceBudgetLimiter:
    """Token-bucket style rate limiter with separate budgets for different resources.
    
    Resources:
    - core: ~5000 requests / hour (approx 1.38/s)
    - search: ~30 requests / minute (approx 0.5/s)
    - code_search: ~10 requests / minute (approx 0.16/s)
    """

    def __init__(self) -> None:
        # Default windows (requests, time_window_seconds)
        self.budgets: Dict[str, Dict[str, float]] = {
            "core": {"limit": 5000, "window": 3600.0},
            "search": {"limit": 30, "window": 60.0},
            "code_search": {"limit": 10, "window": 60.0},
        }
        self.history: Dict[str, List[float]] = {
            "core": [],
            "search": [],
            "code_search": [],
        }
        # Track server-reported remaining headers
        self.server_limits: Dict[str, Dict[str, Optional[int]]] = {
            "core": {"limit": None, "remaining": None, "reset": None},
            "search": {"limit": None, "remaining": None, "reset": None},
            "code_search": {"limit": None, "remaining": None, "reset": None},
        }

    def update_server_limits(
        self,
        resource: str,
        limit: Optional[int],
        remaining: Optional[int],
        reset_epoch: Optional[int],
    ) -> None:
        """Update limiter tracking based on actual response headers."""
        if resource not in self.server_limits:
            self.server_limits[resource] = {}
        if limit is not None:
            self.server_limits[resource]["limit"] = limit
        if remaining is not None:
            self.server_limits[resource]["remaining"] = remaining
        if reset_epoch is not None:
            self.server_limits[resource]["reset"] = reset_epoch

    def check_and_record(self, resource: str, wait_if_needed: bool = True, max_wait: float = 60.0) -> float:
        """Check budget for the resource.
        
        If rate would be exceeded and wait_if_needed is True, sleep up to max_wait.
        Returns the number of seconds waited.
        """
        now = time.time()
        if resource not in self.history:
            self.history[resource] = []
            self.budgets[resource] = {"limit": 60, "window": 60.0}

        limit_info = self.budgets[resource]
        max_requests = limit_info["limit"]
        window = limit_info["window"]

        # Prune older than window
        cutoff = now - window
        self.history[resource] = [t for t in self.history[resource] if t > cutoff]

        # Check server remaining count
        srv = self.server_limits.get(resource, {})
        if srv.get("remaining") is not None and srv.get("remaining") == 0:
            reset_at = srv.get("reset")
            if reset_at and reset_at > now:
                wait_sec = reset_at - now + 0.5
                if wait_if_needed and wait_sec <= max_wait:
                    time.sleep(wait_sec)
                    now = time.time()
                    return wait_sec
                raise RateLimitError(
                    f"GitHub server rate limit exhausted for {resource}. Resets in {wait_sec:.1f}s",
                    retry_after=wait_sec,
                    reset_at=reset_at,
                    resource=resource,
                )

        # Check local window
        waited = 0.0
        if len(self.history[resource]) >= max_requests:
            oldest = self.history[resource][0]
            wait_time = max(0.0, (oldest + window) - now)
            if wait_if_needed and wait_time <= max_wait:
                time.sleep(wait_time)
                waited = wait_time
                now = time.time()
                # Re-prune
                cutoff = now - window
                self.history[resource] = [t for t in self.history[resource] if t > cutoff]
            else:
                raise RateLimitError(
                    f"Client-side budget exceeded for {resource}. Available in {wait_time:.1f}s",
                    retry_after=wait_time,
                    resource=resource,
                )

        self.history[resource].append(now)
        return waited
