"""Tag suggestions while typing: the lookups to the sites, and combining their answers.

The page asks /tags/suggest for one tag box (its selected sites and the word being typed);
this module asks each of those sites' own tag-box lookup (the suggest_url / SUGGEST_ACCEPT /
parse_suggestions of its adapter) and combines the answers. Rules:

- At most one request per second to each site. A lookup that arrives sooner waits its turn;
  if a newer lookup for the same site arrives meanwhile, the older one is dropped unsent
  (the newest typing wins).
- Answers are kept for 10 minutes, by site and lower-cased text (Danbooru and Shimmie keep
  theirs as long on their own servers); failures aren't kept.
- An answer must arrive within 10 seconds in all (DEADLINE), however slowly it trickles in.
- Sent: the text, the app's usual User-Agent without any username, and nothing else (no
  login, no cookies). Redirects aren't followed; an answer over 256 KB is ignored.
- Any failure gives no suggestions from that site. Only the site and the kind of failure are
  logged, never the text.
- A site answering with Cloudflare's browser check (which the app can't pass) isn't asked
  again for 10 minutes (PAUSE), instead of once a second while you type.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from itertools import zip_longest

import requests

from platforms import FAMILY_MODULES
from platforms.base import browser_check, build_user_agent

INTERVAL = 1.0  # seconds between two requests to the same site
REMEMBER = 10 * 60  # seconds an answer is kept
MAX_REMEMBERED = 2000
TIMEOUT = 5  # seconds for connecting, and for each read
DEADLINE = 10  # seconds for a whole answer: a site sending a trickle doesn't hold its turn
MAX_ANSWER = 256 * 1024
PAUSE = 10 * 60  # seconds a site isn't asked after a browser check
MAX_SHOWN = 10  # the default; [suggestions] max_shown in settings.toml, 1 to 20
# Each site's first 10 at most. Most lookups are asked for 10; e621ng's takes no limit and
# sends its own number, so the cap is here, which keeps taking turns fair.
PER_SITE = 10
STALE = object()

log = logging.getLogger("mbu.suggest")


class _Site:
    """One site's turn, connection and newest-lookup number."""

    def __init__(self) -> None:
        self.cond = threading.Condition()
        self.newest = 0
        self.busy = False
        self.last_sent = float("-inf")
        self.paused_until = float("-inf")  # after a browser check (PAUSE)
        self.session = requests.Session()
        self.session.trust_env = False  # no proxy credentials or .netrc logins from the system


class Suggester:
    def __init__(self, clock=time.monotonic, interval: float = INTERVAL) -> None:
        self._clock = clock
        self._interval = interval
        self._sites: dict[str, _Site] = {}
        self._sites_lock = threading.Lock()
        self._memory: OrderedDict = OrderedDict()
        self._memory_lock = threading.Lock()
        self._pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="suggest")

    def _site(self, dest_id: str) -> _Site:
        with self._sites_lock:
            return self._sites.setdefault(dest_id, _Site())

    # -- memory
    def _remembered(self, key):
        with self._memory_lock:
            hit = self._memory.get(key)
            if hit and self._clock() - hit[0] < REMEMBER:
                return hit[1]
            self._memory.pop(key, None)
            return None

    def _remember(self, key, tags) -> None:
        with self._memory_lock:
            self._memory[key] = (self._clock(), tags)
            self._memory.move_to_end(key)
            while len(self._memory) > MAX_REMEMBERED:
                self._memory.popitem(last=False)

    # -- one site
    def site_suggestions(self, dest, text: str):
        """The site's suggestions (a list, possibly empty), None if the lookup failed, or
        STALE if a newer lookup for this site replaced it before it was sent."""
        site = self._site(dest.id)
        with site.cond:
            site.newest += 1
            ticket = site.newest
        key = (dest.id, text.lower())
        hit = self._remembered(key)
        if hit is not None:
            return hit
        with site.cond:
            if self._clock() < site.paused_until:
                return None
            while True:
                if ticket != site.newest:
                    return STALE
                wait = site.last_sent + self._interval - self._clock()
                if not site.busy and wait <= 0:
                    break
                site.cond.wait(timeout=self._interval if site.busy else max(wait, 0.01))
            site.busy = True
            site.last_sent = self._clock()
        try:
            tags = self._ask(site, dest, text)
        finally:
            with site.cond:
                site.busy = False
                site.cond.notify_all()
        if tags is not None:
            self._remember(key, tags)
        return tags

    def _ask(self, site: _Site, dest, text: str) -> list[dict] | None:
        module = FAMILY_MODULES[dest.family]
        started = self._clock()
        try:
            with site.session.get(module.suggest_url(dest, text), timeout=TIMEOUT, stream=True,
                             allow_redirects=False,
                             headers={"User-Agent": build_user_agent(dest, None),
                                      "Accept": module.SUGGEST_ACCEPT}) as response:
                if browser_check(response, read_body=False):
                    with site.cond:
                        site.paused_until = self._clock() + PAUSE
                    log.info("Tag suggestions from %s: browser check (Cloudflare); not asked "
                             "again for %d minutes", dest.name, PAUSE // 60)
                    return None
                if response.status_code != 200:
                    log.info("Tag suggestions from %s: HTTP %s", dest.name, response.status_code)
                    return None
                body = b""
                for chunk in response.iter_content(16384):
                    body += chunk
                    if len(body) > MAX_ANSWER:
                        log.info("Tag suggestions from %s: answer too large", dest.name)
                        return None
                    if self._clock() - started > DEADLINE:
                        log.info("Tag suggestions from %s: answer too slow", dest.name)
                        return None
            return module.parse_suggestions(json.loads(body.decode("utf-8")))
        except requests.RequestException as exc:
            log.info("Tag suggestions from %s: %s", dest.name, type(exc).__name__)
        except (ValueError, UnicodeDecodeError):
            log.info("Tag suggestions from %s: unexpected answer", dest.name)
        return None

    # -- one tag box
    def box_suggestions(self, dests, text: str, shown: int = MAX_SHOWN) -> dict:
        """{"tags": [{"name", "count", "alias", "why"}]} for one tag box, or {"stale": True}.
        With two sites, the sites take turns (each one's first, then each one's second, …),
        so both get a share of the places even when one returns many more tags; a tag both
        return is listed once, as the first site gave it. Counts aren't compared: one site can
        be far bigger. Which site returned a tag isn't shown: popular tags are the same on
        both, and the sites' aliases handle most of the rest."""
        answers = list(self._pool.map(lambda d: self.site_suggestions(d, text), dests))
        if any(a is STALE for a in answers):
            return {"stale": True}
        merged: dict[str, dict] = {}
        for turn in zip_longest(*((a or [])[:PER_SITE] for a in answers)):
            for tag in turn:
                if tag is not None:
                    merged.setdefault(tag["name"].lower(), tag)
        return {"tags": list(merged.values())[:shown]}
