"""Bounded, same-origin GitHub API transport for read-only requests."""
from __future__ import annotations

import json
import time
import ssl
from email.utils import parsedate_to_datetime
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener

API = "https://api.github.com"
RETRYABLE = {429, 500, 502, 503, 504}
ATTEMPTS = 3
MAX_WAIT = 20
TIMEOUT = 15


def trusted_url(url):
    parts = urlsplit(url)
    return (parts.scheme == "https" and parts.netloc == "api.github.com"
            and parts.path.startswith("/") and not parts.fragment)


class GitHubRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not trusted_url(newurl):
            raise ValueError("Rejected non-GitHub API redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def urlopen(request, timeout=TIMEOUT):
    if not trusted_url(request.full_url):
        raise ValueError("Refusing non-GitHub API request")
    return build_opener(GitHubRedirect()).open(request, timeout=timeout)


def retry_delay(error, attempt, now=None):
    """Respect short server-directed delays; defer longer rate limits to the next run."""
    if isinstance(error, HTTPError):
        headers = error.headers or {}
        limited = (error.code == 403 and
                   (headers.get("Retry-After") is not None or headers.get("X-RateLimit-Remaining") == "0"))
        if error.code not in RETRYABLE and not limited:
            return None
        raw = headers.get("Retry-After")
        try:
            if raw is not None:
                try:
                    delay = float(raw)
                except ValueError:
                    delay = parsedate_to_datetime(raw).timestamp() - (time.time() if now is None else now)
            elif headers.get("X-RateLimit-Remaining") == "0":
                delay = float(headers["X-RateLimit-Reset"]) - (time.time() if now is None else now)
            else:
                delay = 2 ** attempt
        except (ValueError, TypeError, KeyError, OverflowError):
            return None
        return max(1, delay) if 0 <= delay <= MAX_WAIT else None
    if isinstance(error, URLError) and isinstance(error.reason, ssl.SSLCertVerificationError):
        return None
    if isinstance(error, (URLError, TimeoutError, ConnectionError)):
        return 2 ** attempt
    return None


def read_json(request, opener=urlopen, *, sleep=time.sleep):
    if not trusted_url(request.full_url):
        raise ValueError("Refusing non-GitHub API request")
    for attempt in range(ATTEMPTS):
        try:
            with opener(request, timeout=TIMEOUT) as response:
                if getattr(response, "status", 200) != 200:
                    raise ValueError("Unexpected GitHub API status")
                return json.load(response)
        except (HTTPError, URLError, TimeoutError, ConnectionError) as exc:
            delay = retry_delay(exc, attempt)
            if attempt == ATTEMPTS - 1 or delay is None:
                raise
            if isinstance(exc, HTTPError):
                exc.close()
            sleep(delay)
    raise AssertionError("Unreachable bounded retry")
