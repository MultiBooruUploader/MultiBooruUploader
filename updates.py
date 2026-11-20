"""The update notice: is a newer version of the app on GitHub?

When the page asks (/update/status), the app server asks GitHub for the project's newest
release, at most once a day while the app runs (and once after each start). It sends the
app's usual User-Agent and nothing else: no information about the user, their images, their
logins or the sites. GitHub's "latest release" never includes drafts or pre-releases.

The answer is used only if its tag is a plain version ("v1.1.0") and its link is a release
page of this project, so the page can only ever link here. Anything else (offline, not found
while the repository is private, GitHub's limit for anonymous requests, unexpected data)
means no notice and no message. Set MBU_CHECK_UPDATES=0 to turn the check off (app.py).
"""

from __future__ import annotations

import re
import threading
import time

import requests

from platforms.base import APP_USER_AGENT, APP_VERSION, PROJECT_URL

# The project's own repository (PROJECT_URL), written out so the export check can see it.
API_URL = "https://api.github.com/repos/MultiBooruUploader/MultiBooruUploader/releases/latest"
RELEASES_PREFIX = PROJECT_URL + "/releases/"
USER_AGENT = APP_USER_AGENT
TIMEOUT = 5  # seconds; the page never waits for this
REMEMBER = 24 * 60 * 60  # an answer, or a failure, is kept this long

_TAG = re.compile(r"v?(\d{1,4})\.(\d{1,4})(?:\.(\d{1,4}))?")


def parse_version(text: str) -> tuple[int, int, int] | None:
    """"v1.2.3", "1.2.3" or "1.2" → (1, 2, 3) / (1, 2, 0); anything else → None."""
    m = _TAG.fullmatch((text or "").strip())
    if not m:
        return None
    return int(m[1]), int(m[2]), int(m[3] or 0)


def newer_release(answer, current: str = APP_VERSION) -> dict | None:
    """From GitHub's latest-release JSON: {"version", "url"} if it's newer than `current`."""
    if not isinstance(answer, dict):
        return None
    tag, url = answer.get("tag_name"), answer.get("html_url")
    if not isinstance(tag, str) or not isinstance(url, str):
        return None
    found, mine = parse_version(tag), parse_version(current)
    if found is None or mine is None or found <= mine:
        return None
    if not url.startswith(RELEASES_PREFIX) or any(c in url for c in "\"'<> \t\r\n"):
        return None
    return {"version": ".".join(map(str, found)), "url": url}


class Checker:
    """Remembers the last answer for REMEMBER seconds; only one request at a time."""

    def __init__(self, get=None, clock=time.monotonic) -> None:
        if get is None:
            session = requests.Session()
            # No proxy credentials or .netrc logins from the system: a saved GitHub login
            # would otherwise go with the request and say who is asking.
            session.trust_env = False
            get = session.get
        self._get = get
        self._clock = clock
        self._lock = threading.Lock()
        self._checked_at: float | None = None
        self._result: dict | None = None

    def status(self) -> dict | None:
        with self._lock:
            now = self._clock()
            if self._checked_at is None or now - self._checked_at >= REMEMBER:
                self._result = self._ask()
                self._checked_at = now
            return self._result

    def _ask(self) -> dict | None:
        try:
            response = self._get(API_URL, timeout=TIMEOUT, headers={
                "User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"})
            if response.status_code != 200:
                return None
            return newer_release(response.json())
        except (requests.RequestException, ValueError):
            return None
