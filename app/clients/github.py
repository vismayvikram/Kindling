"""GitHub API client with GraphQL, REST ETag support, rate-limit tracking, and backoff."""

import logging
import time
from typing import Any, Dict, List, Optional
import httpx

from app.cache import CacheManager, default_cache, normalize_cache_key, OfflineCacheMissError
from app.clients.base import ClientError, RateLimitError, ResourceBudgetLimiter
from app.config import get_settings

logger = logging.getLogger("kindling.clients.github")


class GitHubClient:
    """GitHub client handling GraphQL and REST with ETag conditional requests and rate limiting."""

    GRAPHQL_URL = "https://api.github.com/graphql"
    REST_BASE_URL = "https://api.github.com"

    def __init__(
        self,
        cache: Optional[CacheManager] = None,
        limiter: Optional[ResourceBudgetLimiter] = None,
        http_client: Optional[httpx.Client] = None,
    ) -> None:
        self.cache = cache or default_cache
        self.limiter = limiter or ResourceBudgetLimiter()
        self.http_client = http_client or httpx.Client(timeout=30.0)
        self.last_request_cached: bool = False

    def _sanitize(self, text: str) -> str:
        """Redact GitHub token from any string."""
        return get_settings().redact(text)

    def _get_headers(self, etag: Optional[str] = None) -> Dict[str, str]:
        settings = get_settings()
        headers = {
            "Accept": "application/vnd.github.v3+json",
            "User-Agent": "KindlingResearchApp/1.0",
        }
        if settings.GITHUB_TOKEN:
            headers["Authorization"] = f"Bearer {settings.GITHUB_TOKEN}"
        if etag:
            headers["If-None-Match"] = etag
        return headers

    def _extract_rate_limits(self, headers: httpx.Headers, default_resource: str = "core") -> None:
        """Extract and update rate-limit info from response headers."""
        resource = headers.get("x-ratelimit-resource", default_resource).lower()
        limit_str = headers.get("x-ratelimit-limit")
        remaining_str = headers.get("x-ratelimit-remaining")
        reset_str = headers.get("x-ratelimit-reset")

        limit = int(limit_str) if limit_str and limit_str.isdigit() else None
        remaining = int(remaining_str) if remaining_str and remaining_str.isdigit() else None
        reset = int(reset_str) if reset_str and reset_str.isdigit() else None

        self.limiter.update_server_limits(
            resource=resource,
            limit=limit,
            remaining=remaining,
            reset_epoch=reset,
        )

    def _handle_rate_limit(self, response: httpx.Response, resource: str) -> None:
        """Parse rate limit headers and compute backoff duration."""
        self._extract_rate_limits(response.headers, resource)
        retry_after = response.headers.get("retry-after")
        reset_epoch = response.headers.get("x-ratelimit-reset")

        wait_seconds = 60.0
        if retry_after and retry_after.isdigit():
            wait_seconds = float(retry_after)
        elif reset_epoch and reset_epoch.isdigit():
            wait_seconds = max(1.0, float(reset_epoch) - time.time() + 1.0)

        raise RateLimitError(
            f"GitHub rate limit hit for resource '{resource}'. Backing off for {wait_seconds:.1f}s",
            retry_after=wait_seconds,
            reset_at=float(reset_epoch) if reset_epoch and reset_epoch.isdigit() else None,
            resource=resource,
        )

    def rest_get(
        self,
        path: str,
        params: Optional[Dict[str, Any]] = None,
        resource: Optional[str] = None,
        ttl_seconds: Optional[int] = None,
        use_cache: bool = True,
        max_retries: int = 1,
    ) -> Any:
        """Execute a GET request with ETag conditional caching and budget enforcement."""
        settings = get_settings()
        clean_path = path if path.startswith("/") else f"/{path}"
        url = f"{self.REST_BASE_URL}{clean_path}"
        effective_ttl = ttl_seconds if ttl_seconds is not None else settings.github_cache_ttl_seconds
        self.last_request_cached = False

        # Determine resource budget
        if resource is None:
            if clean_path.startswith("/search/code"):
                res_type = "code_search"
            elif clean_path.startswith("/search/"):
                res_type = "search"
            else:
                res_type = "core"
        else:
            res_type = resource

        cache_key = normalize_cache_key("GET", url, params)
        cached_entry = None

        if use_cache:
            try:
                cached_entry = self.cache.get(cache_key, include_expired=True)
                if cached_entry is not None and not cached_entry.is_expired:
                    # Fresh cache hit
                    self.last_request_cached = True
                    return cached_entry.data
            except OfflineCacheMissError:
                raise
            except Exception as e:
                logger.warning(self._sanitize(f"Cache get error for {cache_key}: {e}"))

        if settings.OFFLINE:
            if cached_entry is not None:
                return cached_entry.data
            raise OfflineCacheMissError(f"OFFLINE mode active and no cached entry for {clean_path}")

        # Check rate limiter budget before making the call
        self.limiter.check_and_record(res_type, wait_if_needed=True)

        # Conditional ETag check
        etag = None
        if cached_entry is not None and cached_entry.headers:
            etag = cached_entry.headers.get("etag") or cached_entry.headers.get("ETag")

        headers = self._get_headers(etag=etag)
        retries = 0

        while True:
            try:
                response = self.http_client.get(url, params=params, headers=headers)
                self._extract_rate_limits(response.headers, res_type)

                # 304 Not Modified: Cache refresh
                if response.status_code == 304 and cached_entry is not None:
                    # Revalidate and extend cache TTL
                    self.cache.set(
                        cache_key,
                        cached_entry.data,
                        ttl_seconds=effective_ttl,
                        status_code=200,
                        headers=cached_entry.headers,
                    )
                    self.last_request_cached = True
                    return cached_entry.data

                # Rate limited
                if response.status_code in (403, 429):
                    # Check if actually rate limited or another 403
                    remaining = response.headers.get("x-ratelimit-remaining")
                    if remaining == "0" or "rate limit" in response.text.lower() or response.status_code == 429:
                        self._handle_rate_limit(response, res_type)

                if response.status_code >= 400:
                    sanitized_msg = self._sanitize(response.text)
                    raise ClientError(f"GitHub REST HTTP {response.status_code}: {sanitized_msg}")

                data = response.json()

                if use_cache:
                    saved_headers = {}
                    if "etag" in response.headers:
                        saved_headers["etag"] = response.headers["etag"]
                    elif "ETag" in response.headers:
                        saved_headers["etag"] = response.headers["ETag"]

                    self.cache.set(
                        cache_key,
                        data,
                        ttl_seconds=effective_ttl,
                        status_code=response.status_code,
                        headers=saved_headers,
                    )

                return data

            except RateLimitError:
                raise
            except httpx.RequestError as exc:
                if retries < max_retries:
                    retries += 1
                    time.sleep(1.0)
                    continue
                raise ClientError(self._sanitize(f"GitHub request error: {exc}")) from None

    def graphql(
        self,
        query: str,
        variables: Optional[Dict[str, Any]] = None,
        ttl_seconds: Optional[int] = None,
        use_cache: bool = True,
    ) -> Dict[str, Any]:
        """Execute a GitHub GraphQL query with caching and rate limit tracking."""
        settings = get_settings()
        effective_ttl = ttl_seconds if ttl_seconds is not None else settings.github_cache_ttl_seconds
        payload = {"query": query, "variables": variables or {}}
        self.last_request_cached = False

        cache_key = normalize_cache_key("POST", self.GRAPHQL_URL, body=payload)

        if use_cache:
            try:
                cached = self.cache.get(cache_key)
                if cached is not None and not cached.is_expired:
                    self.last_request_cached = True
                    return cached.data
            except OfflineCacheMissError:
                raise
            except Exception as e:
                logger.warning(self._sanitize(f"Cache get error for GraphQL: {e}"))

        if settings.OFFLINE:
            if cached is not None:
                return cached.data
            raise OfflineCacheMissError("OFFLINE mode active and no cached GraphQL query result")

        self.limiter.check_and_record("core", wait_if_needed=True)

        headers = self._get_headers()
        headers["Content-Type"] = "application/json"

        try:
            response = self.http_client.post(
                self.GRAPHQL_URL,
                json=payload,
                headers=headers,
            )
            self._extract_rate_limits(response.headers, "core")

            if response.status_code in (403, 429):
                self._handle_rate_limit(response, "core")

            if response.status_code >= 400:
                raise ClientError(self._sanitize(f"GitHub GraphQL HTTP {response.status_code}: {response.text}"))

            result = response.json()

            # Check if GraphQL returned errors (such as RATE_LIMITED)
            if "errors" in result:
                for err in result["errors"]:
                    err_type = err.get("type")
                    msg = err.get("message", "")
                    if err_type == "RATE_LIMITED" or "rate limit" in msg.lower():
                        raise RateLimitError(f"GitHub GraphQL rate limit error: {msg}", resource="core")

            if use_cache:
                self.cache.set(
                    cache_key,
                    result,
                    ttl_seconds=effective_ttl,
                    status_code=response.status_code,
                    headers=dict(response.headers),
                )

            return result

        except RateLimitError:
            raise
        except httpx.RequestError as exc:
            raise ClientError(self._sanitize(f"GitHub GraphQL network error: {exc}")) from None

    def detect_active_fork(
        self,
        owner: str,
        name: str,
        upstream_default_branch: Optional[str],
        upstream_last_commit: Optional[str],
        forks_nodes: List[Dict[str, Any]],
        now: Optional[float] = None,
    ) -> bool:
        """Check top 5 forks by recent push and return True if one has commits in the last 6 months ahead of upstream."""
        from datetime import datetime, timezone

        if not forks_nodes:
            return False

        current_time = datetime.fromtimestamp(now, tz=timezone.utc) if now is not None else datetime.now(timezone.utc)
        six_months_sec = 180.0 * 86400.0

        for fork in forks_nodes:
            pushed_at_str = fork.get("pushedAt")
            fork_branch_ref = fork.get("defaultBranchRef") or {}
            fork_branch_name = fork_branch_ref.get("name") or "main"
            fork_commit_date_str = (fork_branch_ref.get("target") or {}).get("committedDate")
            fork_full_name = fork.get("nameWithOwner")

            if not fork_full_name or "/" not in fork_full_name:
                continue

            # Check if pushed or committed within last 6 months
            date_to_check = fork_commit_date_str or pushed_at_str
            if not date_to_check:
                continue

            try:
                dt = datetime.fromisoformat(date_to_check.replace("Z", "+00:00"))
                age_seconds = (current_time - dt).total_seconds()
                if age_seconds > six_months_sec:
                    continue
            except Exception:
                continue

            # Fork has activity in last 6 months; verify if ahead of upstream
            fork_owner = fork_full_name.split("/")[0]
            if upstream_default_branch:
                try:
                    compare_path = f"/repos/{owner}/{name}/compare/{upstream_default_branch}...{fork_owner}:{fork_branch_name}"
                    compare_res = self.rest_get(compare_path, use_cache=True)
                    if isinstance(compare_res, dict):
                        status = compare_res.get("status")
                        ahead_by = compare_res.get("ahead_by", 0)
                        if (status in ("ahead", "diverged") and ahead_by > 0) or ahead_by > 0:
                            return True
                except Exception as e:
                    logger.debug(f"Fork compare check failed for {fork_full_name}: {e}")

            # Fallback date-based check: is fork commit strictly newer than upstream commit?
            if upstream_last_commit and fork_commit_date_str:
                try:
                    upstream_dt = datetime.fromisoformat(upstream_last_commit.replace("Z", "+00:00"))
                    if dt > upstream_dt:
                        return True
                except Exception:
                    pass

        return False

    def fetch_repo_details(self, owner: str, name: str) -> Dict[str, Any]:
        """Execute a comprehensive GraphQL query for a repository returning all Phase 3 metrics.
        
        Handles missing, renamed, empty, and 404 repos without crashing.
        """
        query = """
        query RepoDetailsQuery($owner: String!, $name: String!) {
          repository(owner: $owner, name: $name) {
            nameWithOwner
            isArchived
            isEmpty
            isFork
            pushedAt
            licenseInfo {
              spdxId
              key
              name
            }
            defaultBranchRef {
              name
              target {
                ... on Commit {
                  committedDate
                  history(first: 100) {
                    totalCount
                    nodes {
                      committedDate
                      author {
                        name
                        email
                        user {
                          login
                        }
                      }
                    }
                  }
                }
              }
            }
            readme: object(expression: "HEAD:README.md") {
              ... on Blob {
                text
              }
            }
            readmeUpper: object(expression: "HEAD:README") {
              ... on Blob {
                text
              }
            }
            citationCff: object(expression: "HEAD:CITATION.cff") {
              ... on Blob {
                id
              }
            }
            citationCffLower: object(expression: "HEAD:citation.cff") {
              ... on Blob {
                id
              }
            }
            workflowsDir: object(expression: "HEAD:.github/workflows") {
              ... on Tree {
                entries {
                  name
                }
              }
            }
            testsDir: object(expression: "HEAD:tests") {
              ... on Tree {
                id
              }
            }
            testDir: object(expression: "HEAD:test") {
              ... on Tree {
                id
              }
            }
            reqTxt: object(expression: "HEAD:requirements.txt") { ... on Blob { id } }
            reqIn: object(expression: "HEAD:requirements.in") { ... on Blob { id } }
            envYml: object(expression: "HEAD:environment.yml") { ... on Blob { id } }
            envYaml: object(expression: "HEAD:environment.yaml") { ... on Blob { id } }
            pyproject: object(expression: "HEAD:pyproject.toml") { ... on Blob { id } }
            poetryLock: object(expression: "HEAD:poetry.lock") { ... on Blob { id } }
            pkgLock: object(expression: "HEAD:package-lock.json") { ... on Blob { id } }
            renvLock: object(expression: "HEAD:renv.lock") { ... on Blob { id } }
            pipfileLock: object(expression: "HEAD:Pipfile.lock") { ... on Blob { id } }
            pipfile: object(expression: "HEAD:Pipfile") { ... on Blob { id } }
            setupPy: object(expression: "HEAD:setup.py") { ... on Blob { id } }
            setupCfg: object(expression: "HEAD:setup.cfg") { ... on Blob { id } }
            releases(first: 5, orderBy: {field: CREATED_AT, direction: DESC}) {
              nodes {
                createdAt
                publishedAt
                tagName
              }
            }
            refs(refPrefix: "refs/tags/", first: 5, orderBy: {field: TAG_COMMIT_DATE, direction: DESC}) {
              nodes {
                name
                target {
                  ... on Tag {
                    target {
                      ... on Commit {
                        committedDate
                      }
                    }
                  }
                  ... on Commit {
                    committedDate
                  }
                }
              }
            }
            languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
              totalSize
              edges {
                size
                node {
                  name
                }
              }
            }
            issues(first: 30, states: [OPEN, CLOSED], orderBy: {field: CREATED_AT, direction: DESC}) {
              totalCount
              nodes {
                number
                createdAt
                closedAt
                comments(first: 1) {
                  totalCount
                  nodes {
                    createdAt
                  }
                }
              }
            }
            forks(first: 5, orderBy: {field: PUSHED_AT, direction: DESC}) {
              nodes {
                nameWithOwner
                pushedAt
                defaultBranchRef {
                  name
                  target {
                    ... on Commit {
                      committedDate
                    }
                  }
                }
              }
            }
          }
        }
        """
        try:
            res = self.graphql(query, {"owner": owner, "name": name})
        except Exception as e:
            logger.warning(f"GraphQL error fetching {owner}/{name}: {e}")
            return {
                "available": False,
                "reason": "graphql_error",
                "error": str(e),
                "full_name": f"{owner}/{name}",
            }

        data = res.get("data") or {}
        repo = data.get("repository")

        if not repo:
            return {
                "available": False,
                "reason": "not_found",
                "full_name": f"{owner}/{name}",
            }

        full_name = repo.get("nameWithOwner") or f"{owner}/{name}"
        is_empty = repo.get("isEmpty", False)
        default_branch_ref = repo.get("defaultBranchRef")

        if is_empty or not default_branch_ref:
            return {
                "available": False,
                "reason": "empty",
                "full_name": full_name,
                "is_archived": repo.get("isArchived", False),
            }

        default_branch = default_branch_ref.get("name") or "main"
        target_commit = default_branch_ref.get("target") or {}
        last_commit_at = target_commit.get("committedDate")
        history = target_commit.get("history") or {}
        commits = history.get("nodes") or []
        total_commits_count = history.get("totalCount", len(commits))

        # Truncate README text
        readme_blob = repo.get("readme") or repo.get("readmeUpper") or {}
        readme_text = readme_blob.get("text")
        if readme_text and len(readme_text) > 10000:
            readme_text = readme_text[:10000]

        has_citation_cff = bool(repo.get("citationCff") or repo.get("citationCffLower"))
        workflows_dir = repo.get("workflowsDir")
        has_ci = bool(workflows_dir and workflows_dir.get("entries"))
        has_tests = bool(repo.get("testsDir") or repo.get("testDir"))

        # Dependency pinning files
        has_dep_files = bool(
            repo.get("reqTxt")
            or repo.get("reqIn")
            or repo.get("envYml")
            or repo.get("envYaml")
            or repo.get("pyproject")
            or repo.get("poetryLock")
            or repo.get("pkgLock")
            or repo.get("renvLock")
            or repo.get("pipfileLock")
            or repo.get("pipfile")
            or repo.get("setupPy")
            or repo.get("setupCfg")
        )

        # License
        license_info = repo.get("licenseInfo") or {}
        license_spdx = license_info.get("spdxId")

        # Releases and tags dates
        release_nodes = (repo.get("releases") or {}).get("nodes") or []
        tag_nodes = (repo.get("refs") or {}).get("nodes") or []
        recent_release_or_tag_dates: List[str] = []

        for r in release_nodes:
            d = r.get("publishedAt") or r.get("createdAt")
            if d:
                recent_release_or_tag_dates.append(d)

        for t in tag_nodes:
            target = t.get("target") or {}
            d = target.get("committedDate")
            if not d and target.get("target"):
                d = target["target"].get("committedDate")
            if d:
                recent_release_or_tag_dates.append(d)

        # Languages
        languages_data = repo.get("languages") or {}
        language_bytes = languages_data.get("totalSize", 0)
        languages_breakdown = {
            edge["node"]["name"]: edge["size"]
            for edge in (languages_data.get("edges") or [])
            if edge.get("node") and "name" in edge["node"]
        }

        # Issues
        issues_data = repo.get("issues") or {}
        issue_count = issues_data.get("totalCount", 0)
        issue_nodes = issues_data.get("nodes") or []
        parsed_issues: List[Dict[str, Any]] = []

        for iss in issue_nodes:
            comments = (iss.get("comments") or {}).get("nodes") or []
            first_comment_at = comments[0].get("createdAt") if comments else None
            parsed_issues.append({
                "number": iss.get("number"),
                "createdAt": iss.get("createdAt"),
                "closedAt": iss.get("closedAt"),
                "first_comment_at": first_comment_at,
            })

        # Forks & active fork detection
        forks_nodes = (repo.get("forks") or {}).get("nodes") or []
        is_revived = self.detect_active_fork(
            owner=owner,
            name=name,
            upstream_default_branch=default_branch,
            upstream_last_commit=last_commit_at,
            forks_nodes=forks_nodes,
        )

        return {
            "available": True,
            "full_name": full_name,
            "default_branch": default_branch,
            "last_commit_at": last_commit_at,
            "pushed_at": repo.get("pushedAt"),
            "archived": bool(repo.get("isArchived", False)),
            "license": license_spdx,
            "license_info": license_info,
            "readme_text": readme_text,
            "has_citation_cff": has_citation_cff,
            "has_ci": has_ci,
            "has_tests": has_tests,
            "has_dep_pinning": has_dep_files,
            "language_bytes": language_bytes,
            "languages_breakdown": languages_breakdown,
            "commits": commits,
            "total_commits_count": total_commits_count,
            "issue_count": issue_count,
            "recent_issues": parsed_issues,
            "recent_release_or_tag_dates": recent_release_or_tag_dates,
            "forks_nodes": forks_nodes,
            "is_revived": is_revived,
        }

    def fetch_repo_issues_for_digest(self, owner: str, name: str, count: int = 50) -> List[Dict[str, Any]]:
        """Fetch up to 50 recent issues with title and body text for digest generation."""
        query = """
        query ($owner: String!, $name: String!, $first: Int!) {
          repository(owner: $owner, name: $name) {
            issues(first: $first, states: [OPEN, CLOSED], orderBy: {field: CREATED_AT, direction: DESC}) {
              nodes {
                number
                title
                body
                url
                state
              }
            }
          }
        }
        """
        try:
            data = self.graphql(query, variables={"owner": owner, "name": name, "first": count})
            repo_data = (data.get("data") or {}).get("repository") or {}
            nodes = (repo_data.get("issues") or {}).get("nodes") or []
            results = []
            for item in nodes:
                results.append({
                    "number": item.get("number"),
                    "title": item.get("title") or "",
                    "body": (item.get("body") or "")[:300],
                    "url": item.get("url") or f"https://github.com/{owner}/{name}/issues/{item.get('number')}",
                    "state": item.get("state") or "OPEN",
                })
            return results
        except Exception as e:
            logger.warning(self._sanitize(f"GraphQL issues fetch failed for {owner}/{name}: {e}, falling back to REST"))
            try:
                rest_res = self.rest_get(
                    f"/repos/{owner}/{name}/issues",
                    params={"state": "all", "per_page": min(count, 50), "sort": "created", "direction": "desc"},
                )
                items = rest_res if isinstance(rest_res, list) else []
                results = []
                for item in items:
                    # Exclude pull requests if any returned by REST
                    if "pull_request" in item:
                        continue
                    results.append({
                        "number": item.get("number"),
                        "title": item.get("title") or "",
                        "body": (item.get("body") or "")[:300],
                        "url": item.get("html_url") or f"https://github.com/{owner}/{name}/issues/{item.get('number')}",
                        "state": (item.get("state") or "open").upper(),
                    })
                return results[:count]
            except Exception as e2:
                logger.warning(self._sanitize(f"REST issues fetch failed for {owner}/{name}: {e2}"))
                return []


