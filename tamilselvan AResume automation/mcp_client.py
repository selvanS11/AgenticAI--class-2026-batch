"""
mcp_client.py — HTTP client wrapper for local MCP Playwright server.

app.py imports this module and calls helper functions like:
- is_server_running
- check_login
- login_google
- open_login_page
- search_jobs
- apply_job
"""

from __future__ import annotations

import json
from urllib import request, error


BASE_URL = "http://localhost:8765"


def _get(path: str, timeout: int = 8) -> dict:
    req = request.Request(f"{BASE_URL}{path}", method="GET")
    try:
        with request.urlopen(req, timeout=timeout) as resp:
            payload = resp.read().decode("utf-8")
            return json.loads(payload) if payload else {}
    except Exception as e:
        return {"error": str(e)}


def _post(path: str, payload: dict | None = None, timeout: int = 90) -> dict:
    body = json.dumps(payload or {}).encode("utf-8")
    req = request.Request(
        f"{BASE_URL}/{path.lstrip('/')}",
        data=body,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with request.urlopen(req, timeout=timeout) as resp:
            response_body = resp.read().decode("utf-8")
            return json.loads(response_body) if response_body else {}
    except error.HTTPError as e:
        try:
            response_body = e.read().decode("utf-8")
            parsed = json.loads(response_body) if response_body else {}
            if isinstance(parsed, dict):
                parsed.setdefault("status", e.code)
                return parsed
        except Exception:
            pass
        return {"error": f"HTTP {e.code}: {e.reason}"}
    except Exception as e:
        return {"error": str(e)}


def is_server_running() -> bool:
    health = _get("/health", timeout=3)
    return health.get("status") == "ok"


def check_login(channel: str = "chrome") -> dict:
    return _post("check_login", {"channel": channel}, timeout=90)


def login_google(google_email: str, channel: str = "chrome") -> dict:
    return _post(
        "login_google",
        {"google_email": google_email, "channel": channel},
        timeout=120,
    )


def open_login_page(channel: str = "chrome") -> dict:
    return _post("open_login_page", {"channel": channel}, timeout=90)


def search_jobs(query: str, location: str, channel: str = "chrome") -> dict:
    return _post(
        "search_jobs",
        {"query": query, "location": location, "channel": channel},
        timeout=120,
    )


def search_jobs_combined(query: str, location: str, platform: str = "both", channel: str = "chrome") -> dict:
    return _post(
        "search_jobs_combined",
        {"query": query, "location": location, "platform": platform, "channel": channel},
        timeout=120,
    )


def apply_job(job_link: str, user_data: dict, channel: str = "chrome") -> dict:
    return _post(
        "apply_job",
        {"job_link": job_link, "user_data": user_data, "channel": channel},
        timeout=120,
    )


def goto_url(url: str, channel: str = "chrome") -> dict:
    return _post("goto_url", {"url": url, "channel": channel}, timeout=90)


def close_browser() -> dict:
    return _post("close_browser", {}, timeout=30)
