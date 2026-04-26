"""
gitlab_client.py — Thin wrapper around the GitLab REST API v4.
Handles pagination automatically.
"""

from __future__ import annotations
import time
import requests
from src.logger import get_logger

logger = get_logger("gitlab")

_RETRY_CODES = {429, 500, 502, 503, 504}
_MAX_RETRIES = 3
_PAGE_SIZE   = 50


class GitLabClient:
    def __init__(self, url: str, token: str, timeout: int = 300):
        self.base  = url.rstrip("/") + "/api/v4"
        self.token = token
        self.timeout = timeout
        self._session = requests.Session()
        self._session.headers.update({
            "PRIVATE-TOKEN": token,
            "Content-Type":  "application/json",
        })

    # ── Internal helpers ──────────────────────────────────────────────

    def _request(self, method: str, path: str, **kwargs) -> requests.Response:
        url = f"{self.base}{path}"
        for attempt in range(1, _MAX_RETRIES + 1):
            try:
                resp = self._session.request(
                    method, url, timeout=self.timeout, **kwargs
                )
                if resp.status_code in _RETRY_CODES and attempt < _MAX_RETRIES:
                    wait = 2 ** attempt
                    logger.warning("HTTP %s — retrying in %ss …", resp.status_code, wait)
                    time.sleep(wait)
                    continue
                resp.raise_for_status()
                return resp
            except requests.exceptions.ConnectionError as exc:
                if attempt == _MAX_RETRIES:
                    raise
                logger.warning("Connection error (%s) — retry %s/%s", exc, attempt, _MAX_RETRIES)
                time.sleep(2 ** attempt)
        raise RuntimeError(f"All retries exhausted for {url}")

    def _get_paginated(self, path: str, params: dict | None = None) -> list[dict]:
        params = dict(params or {})
        params.setdefault("per_page", _PAGE_SIZE)
        params["page"] = 1
        results: list[dict] = []
        while True:
            resp = self._request("GET", path, params=params)
            data = resp.json()
            if not data:
                break
            results.extend(data)
            if len(data) < params["per_page"]:
                break
            params["page"] += 1
        return results

    # ── Auth ──────────────────────────────────────────────────────────

    def get_current_user(self) -> dict:
        return self._request("GET", "/user").json()

    # ── Projects ──────────────────────────────────────────────────────

    def get_projects(self, group: str | None = None) -> list[dict]:
        if group:
            import urllib.parse
            encoded = urllib.parse.quote(group, safe="")
            return self._get_paginated(
                f"/groups/{encoded}/projects",
                {"include_subgroups": "true", "with_shared": "false"},
            )
        return self._get_paginated(
            "/projects",
            {"membership": "true", "order_by": "last_activity_at"},
        )

    def get_project(self, project_id: int) -> dict:
        return self._request("GET", f"/projects/{project_id}").json()

    # ── Repository tree ───────────────────────────────────────────────

    def get_tree(self, project_id: int, ref: str = "HEAD",
                 path: str = "", recursive: bool = True) -> list[dict]:
        try:
            return self._get_paginated(
                f"/projects/{project_id}/repository/tree",
                {"ref": ref, "path": path, "recursive": str(recursive).lower()},
            )
        except Exception:
            return []

    def get_file_content(self, project_id: int, file_path: str,
                         ref: str = "HEAD") -> str | None:
        import urllib.parse
        encoded = urllib.parse.quote(file_path, safe="")
        try:
            resp = self._request(
                "GET",
                f"/projects/{project_id}/repository/files/{encoded}/raw",
                params={"ref": ref},
            )
            return resp.text
        except Exception:
            return None

    # ── Commits ───────────────────────────────────────────────────────

    def get_commits(self, project_id: int, ref: str = "HEAD",
                    limit: int = 30) -> list[dict]:
        try:
            return self._get_paginated(
                f"/projects/{project_id}/repository/commits",
                {"ref_name": ref, "per_page": min(limit, 100)},
            )[:limit]
        except Exception:
            return []

    # ── Merge requests ────────────────────────────────────────────────

    def get_merge_requests(self, project_id: int, state: str = "all",
                           limit: int = 20) -> list[dict]:
        try:
            mrs = self._get_paginated(
                f"/projects/{project_id}/merge_requests",
                {"state": state, "order_by": "updated_at", "sort": "desc"},
            )
            return mrs[:limit]
        except Exception:
            return []

    def get_mr_diff(self, project_id: int, mr_iid: int) -> list[dict]:
        try:
            return self._request(
                "GET",
                f"/projects/{project_id}/merge_requests/{mr_iid}/diffs",
            ).json()
        except Exception:
            return []

    def get_mr_notes(self, project_id: int, mr_iid: int) -> list[dict]:
        try:
            return self._get_paginated(
                f"/projects/{project_id}/merge_requests/{mr_iid}/notes"
            )
        except Exception:
            return []

    # ── Issues / Events ───────────────────────────────────────────────

    def get_issues(self, project_id: int, state: str = "opened",
                   limit: int = 20) -> list[dict]:
        try:
            return self._get_paginated(
                f"/projects/{project_id}/issues",
                {"state": state, "order_by": "updated_at", "sort": "desc"},
            )[:limit]
        except Exception:
            return []

    def get_events(self, project_id: int, limit: int = 50) -> list[dict]:
        try:
            return self._get_paginated(
                f"/projects/{project_id}/events",
                {"per_page": min(limit, 100)},
            )[:limit]
        except Exception:
            return []

    # ── Tags / Releases ───────────────────────────────────────────────

    def get_tags(self, project_id: int) -> list[dict]:
        try:
            return self._get_paginated(f"/projects/{project_id}/repository/tags")
        except Exception:
            return []

    def get_releases(self, project_id: int) -> list[dict]:
        try:
            return self._get_paginated(f"/projects/{project_id}/releases")
        except Exception:
            return []

    # ── Branches ─────────────────────────────────────────────────────

    def branch_exists(self, project_id: int, branch: str) -> bool:
        import urllib.parse
        encoded = urllib.parse.quote(branch, safe="")
        try:
            self._request("GET", f"/projects/{project_id}/repository/branches/{encoded}")
            return True
        except requests.exceptions.HTTPError as exc:
            if exc.response is not None and exc.response.status_code == 404:
                return False
            raise

    def get_default_branch(self, project_id: int) -> str:
        try:
            proj = self._request("GET", f"/projects/{project_id}").json()
            return proj.get("default_branch", "main")
        except Exception:
            return "main"

    def create_branch(self, project_id: int, branch: str, ref: str) -> dict:
        try:
            return self._request(
                "POST",
                f"/projects/{project_id}/repository/branches",
                json={"branch": branch, "ref": ref},
            ).json()
        except requests.exceptions.HTTPError as exc:
            # If branch already exists, that's okay
            if exc.response is not None and exc.response.status_code == 400:
                if "already exists" in exc.response.text.lower():
                    logger.warning("  ⚠️  Branch '%s' already exists (creating new commits on it)", branch)
                    return {"name": branch}
            raise

    # ── File operations ───────────────────────────────────────────────

    def create_or_update_file(
        self,
        project_id: int,
        file_path: str,
        content: str,
        branch: str,
        commit_message: str,
        author_name: str = "Analysis Agent",
        author_email: str = "analysis-agent@gitlab.local",
    ) -> dict:
        import base64
        import urllib.parse
        
        # URL-encode the path with slashes encoded
        encoded_path = urllib.parse.quote(file_path, safe="")
        b64_content  = base64.b64encode(content.encode()).decode()
        payload = {
            "branch":         branch,
            "content":        b64_content,
            "encoding":       "base64",
            "commit_message": commit_message,
            "author_name":    author_name,
            "author_email":   author_email,
        }
        
        # Check if file exists on that branch
        try:
            self._request(
                "GET",
                f"/projects/{project_id}/repository/files/{encoded_path}",
                params={"ref": branch},
            )
            method = "PUT"
        except requests.exceptions.HTTPError as exc:
            if exc.response is not None and exc.response.status_code == 404:
                method = "POST"
            else:
                raise
        
        try:
            resp = self._request(
                method,
                f"/projects/{project_id}/repository/files/{encoded_path}",
                json=payload,
            )
            return resp.json()
        except requests.exceptions.HTTPError as exc:
            # Log detailed error information for debugging
            error_msg = f"Failed to {method} file '{file_path}' on branch '{branch}': {exc}"
            if exc.response is not None:
                try:
                    error_body = exc.response.json()
                    error_msg += f" — Response: {error_body}"
                except Exception:
                    error_msg += f" — Status: {exc.response.status_code}, Body: {exc.response.text}"
            logger.error(error_msg)
            raise

    # ── Topics (tags) ─────────────────────────────────────────────────

    def set_project_topics(self, project_id: int, topics: list[str]) -> dict:
        return self._request(
            "PUT",
            f"/projects/{project_id}",
            json={"topics": topics},
        ).json()

    def get_project_languages(self, project_id: int) -> dict:
        try:
            return self._request(
                "GET", f"/projects/{project_id}/languages"
            ).json()
        except Exception:
            return {}
