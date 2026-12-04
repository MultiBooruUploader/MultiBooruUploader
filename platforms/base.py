"""Shared types and helpers for destination adapters.

Nothing in this module knows about a specific site.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

import requests

APP_NAME = "MultiBooruUploader"
APP_VERSION = "1.0.0"
# Where the sites' staff can read about the app; part of the User-Agent.
PROJECT_URL = "https://github.com/MultiBooruUploader/MultiBooruUploader"

# (connect, read) seconds. Uploads of up to ~100 MB can take a while to be acknowledged.
TIMEOUT = (10, 180)

# Longest piece of remote text shown to the user.
MAX_MESSAGE_LEN = 300
# The same wording on every site for the same situation.
ALREADY_ON_SITE = "This image is already on this site."
RATE_LIMITED = "The site is limiting requests right now. Wait a few minutes, then try again."


@dataclass(frozen=True)
class UploadFile:
    data: bytes
    filename: str
    content_type: str | None


@dataclass(frozen=True)
class KindRule:
    """A tag kind a site's rules ask for (Destination.required_kinds). Checked on the page,
    which knows the kinds (prefixes, and what suggestions and Auto-Tag said); only a note,
    since a plain tag may already be of that kind on the site."""
    kind: str  # the kind that satisfies it ("artist": artist:, creator:, a learned artist)
    label: str  # the tag counter's "missing <label> tag"; sites with the same label share it
    text: str  # the note in Check before posting and the confirmation, after "<site>: "
    tags: tuple = ()  # plain tags that satisfy it too ("creator needed")
    # Only a tag written with one of the box's kind prefixes counts (creator:, artist:): on
    # sites where the kind is part of the tag's name, a plain gridanon is a general tag even
    # when the page has learned it's an artist elsewhere.
    prefixed: bool = False
    # For a kind not every image has (Pawbooru's characters): the counter only warns, and Check
    # before posting only names tags, when another selected box has a tag of that kind that
    # this box lacks (a clue: oc:luna in the BeastForge & Tantabus box). Without a clue, only
    # the gentle text, in Check before posting and the confirmation.
    clues: bool = False


@dataclass(frozen=True)
class Destination:
    id: str  # used in form field names, e.g. "blep_api_key"
    name: str  # shown to the user, e.g. "blep.art"
    base_url: str  # e.g. "https://blep.art" (no trailing slash)
    family: str  # "e621ng", "philomena", "shimmie" or "danbooru": the form group and adapter
    needs_username: bool  # True when the API needs a username to authenticate
    # Hooks: upload(dest, file, metadata, extras) -> result dict;
    # preview(dest, file, metadata, extras) -> preview dict, which sends nothing;
    # check_login(dest, extras) -> result dict, which makes one read-only request.
    upload: Callable[[Destination, UploadFile, dict, dict], dict]
    preview: Callable[[Destination, UploadFile, dict, dict], dict]
    check_login: Callable[[Destination, dict], dict]
    # --- site profile (display and per-site hints only; never changes the request format)
    description: str = ""  # short line shown under the site name
    icon: str | None = None  # file name in static/icons/
    api_key_help: str = ""  # where to find the API key
    # True for sites without API keys, where the card asks for the account password.
    uses_password: bool = False
    api_key_url: str | None = None  # link to the page that shows the API key
    tag_help: str = ""  # site-specific tagging advice shown under the shared tag box
    # The site's own help pages, linked under its tag box ("Site guides"); the same page for
    # both when one page explains tags and ratings.
    tag_guide_url: str = ""
    rating_guide_url: str = ""
    # Tag groups this site's rules require, as (label, tags). A missing group only
    # produces a warning, because the site may not enforce it on upload.
    tag_warnings: tuple = ()
    # Tag kinds this site's rules ask for, as KindRules.
    required_kinds: tuple = ()
    # File extensions the site accepts (lower case, no dot); used for a warning before posting.
    file_types: frozenset = field(default_factory=frozenset)
    # Size limits, also only for warnings before posting: GIF size in MB, longest side in px.
    max_gif_mb: int | None = None
    max_side_px: int | None = None
    supports_parent: bool = False  # show a Parent Post ID field
    supports_anonymous: bool = False  # show a "Post anonymously" checkbox
    markdown_sections: bool = False  # Philomena Markdown: the site has [section] boxes (markup.py)

    @property
    def secret_label(self) -> str:
        """The secret's name on the card: "API key" or "Password"."""
        return "Password" if self.uses_password else "API key"

    @property
    def secret_name(self) -> str:
        """The secret's name inside a sentence: "API key" or "password"."""
        return "password" if self.uses_password else "API key"


# ---------------------------------------------------------------------------- tags
def normalize_space_tags(text: str) -> str:
    """Space-separated tags (e621ng, Shimmie, Danbooru): commas become spaces, whitespace collapses."""
    return " ".join((text or "").replace(",", " ").split())


def space_tag_count(text: str) -> int:
    """Number of different tags, ignoring case."""
    return len(set(normalize_space_tags(text).lower().split()))


# Rating choices for the space-separated tag boxes, as (value, label, css class, shared scale).
# The shared scale (safe / suggestive / questionable / explicit) is what "Copy these tags"
# converts through.
SQE_RATINGS = (("s", "Safe", "rating-s", "safe"),
               ("q", "Questionable", "rating-q", "questionable"),
               ("e", "Explicit", "rating-e", "explicit"))


def make_result(dest: Destination, status: str, message: str,
                url: str | None = None, warnings=(), on_site: bool | None = None) -> dict:
    """Normalized per-destination result returned to the browser.

    on_site is True when the image is now on the site: either it was just uploaded or it
    was already there (duplicate). The page unticks those sites so pressing Post again
    can't create a duplicate.
    """
    return {
        "id": dest.id,
        "platform": dest.name,
        "status": status,  # "success" or "failure"
        "message": message,
        "url": url,
        "warnings": list(warnings),
        "on_site": (status == "success") if on_site is None else on_site,
    }


def login_failed(dest: Destination) -> str:
    """The message when a site refuses the login, e.g. "Login failed. Check the username and
    API key." Sites without usernames leave that part out."""
    what = f"username and {dest.secret_name}" if dest.needs_username else dest.secret_name
    return f"Login failed. Check the {what}."


# Cloudflare's "Just a moment..." check, which only a browser can pass. Cloudflare answers
# for the site, so the request never reached it: the login isn't at fault, and nothing was
# uploaded. The app doesn't try to get past it; that's the site's choice.
# The check's own words are "Verify you are human", which is what people know it by. A failed
# post links to the site's upload page (each family's UPLOAD_PAGE), to post there instead.
_CHECK = ('The site is showing a "Verify you are human" check (Cloudflare) right now, which '
          "the app can't pass")
_NOT_LOGIN = " This isn't a problem with your login."
BROWSER_CHECK = _CHECK + "." + _NOT_LOGIN
BROWSER_CHECK_LOGIN = BROWSER_CHECK + " You can still use the site in your browser as usual."
BROWSER_CHECK_UPLOAD = (_CHECK + ", so nothing was uploaded." + _NOT_LOGIN + " You can post on "
                        "the site in your browser as usual (its upload page is linked below), "
                        "or try again later.")
_CHALLENGE_PAGE = "/cdn-cgi/challenge-platform/"


def browser_check(response, read_body: bool = True) -> bool:
    """True if Cloudflare answered with its browser check instead of the site.

    Cloudflare marks every check with "cf-mitigated: challenge". Without that header, a
    403 or 503 carrying the check's script counts too (read_body=False skips that, for
    answers that are still streaming). A normal page may carry the script as well, so only
    those two codes count.
    """
    headers = getattr(response, "headers", None)
    if isinstance(headers, Mapping):
        value = headers.get("cf-mitigated")
        if isinstance(value, str) and value.strip().lower() == "challenge":
            return True
    if not read_body or getattr(response, "status_code", None) not in (403, 503):
        return False
    text = getattr(response, "text", None)
    return isinstance(text, str) and _CHALLENGE_PAGE in text


# The User-Agent for requests that aren't for one site (Auto-Tag downloads, the update
# check). Requests to a site use build_user_agent(), which adds the site.
APP_USER_AGENT = f"{APP_NAME}/{APP_VERSION} (+{PROJECT_URL})"


def build_user_agent(dest: Destination, username: str | None) -> str:
    """Descriptive User-Agent, which the sites ask API clients to send.

    Example: "MultiBooruUploader/1.0.0 (+https://github.com/MultiBooruUploader/MultiBooruUploader;
    by alice on blep.art)", on one line.
    """
    base = APP_USER_AGENT[:-1] + ";"
    username = (username or "").strip()
    if username:
        return f"{base} by {username} on {dest.name})"
    return f"{base} for {dest.name})"


_KEY_PATTERN = re.compile(r"((?:api_)?key=)[^&\s\"']+", re.IGNORECASE)
_BASIC_AUTH_URL = re.compile(r"(https?://)[^/\s:@]+:[^/\s@]+@")


def redact(text: Any, *secrets: str | None) -> str:
    """Remove secrets from text that may be shown to the user or logged.

    Strips each literal secret value, any "key=..." / "api_key=..." query fragment
    and any "user:pass@" URL credentials. Caps the length.
    """
    text = "" if text is None else str(text)
    for secret in secrets:
        if secret:
            text = text.replace(secret, "[redacted]")
    text = _KEY_PATTERN.sub(r"\1[redacted]", text)
    text = _BASIC_AUTH_URL.sub(r"\1[redacted]@", text)
    text = " ".join(text.split())  # collapse newlines/whitespace from HTML error pages
    if len(text) > MAX_MESSAGE_LEN:
        text = text[:MAX_MESSAGE_LEN] + "…"
    return text


def parse_json(response) -> Any:
    """Return the response's JSON body, or None if it is not valid JSON."""
    try:
        return json.loads(response.text)
    except (ValueError, TypeError):
        return None


def flatten_errors(value, prefix: str = "") -> list[str]:
    """Turn {"errors": {"tag_input": ["must contain ..."]}} and similar shapes into lines."""
    if isinstance(value, dict):
        out = []
        for key, sub in value.items():
            if key in ("success", "backtrace"):
                continue
            name = key if key not in ("errors", "message", "error") else ""
            out += flatten_errors(sub, f"{prefix}{name}: " if name else prefix)
        return out
    if isinstance(value, list):
        out = []
        for item in value:
            out += flatten_errors(item, prefix)
        return out
    if value is None or value is False or value is True:
        return []
    return [f"{prefix}{value}"]


def network_error_result(dest: Destination, exc: Exception, *secrets, warnings=(),
                         may_have_posted: bool = True) -> dict:
    """Readable, redacted failure for a requests exception."""
    if isinstance(exc, requests.ConnectTimeout):
        # No connection was made, so nothing was sent.
        msg = f"Couldn't connect to the site within {TIMEOUT[0]} seconds."
    elif isinstance(exc, requests.Timeout):
        msg = "No response from the site in time."
        if may_have_posted:
            msg += (" The upload may or may not have gone through; check the site before "
                    "trying again.")
    elif isinstance(exc, requests.ConnectionError):
        msg = "Could not connect: " + redact(exc, *secrets)
    else:
        msg = "Request failed: " + redact(exc, *secrets)
    return make_result(dest, "failure", msg, warnings=warnings)


# ---------------------------------------------------------------------------- previews
HIDDEN = "•••••• (hidden)"


def describe_file(field_name: str, file: UploadFile) -> dict:
    return {"field": field_name, "filename": file.filename,
            "content_type": file.content_type or "application/octet-stream",
            "size": len(file.data)}


def preview_request(method: str, url: str, fields: dict, auth: str,
                    file_part: dict | None = None, note: str = "") -> dict:
    """One request as it would be sent, for the Preview button. Never contains secrets."""
    return {"method": method, "url": url, "auth": auth, "fields": dict(fields),
            "file": file_part, "note": note}


def make_preview(dest: Destination, requests_: list, warnings=()) -> dict:
    return {"id": dest.id, "platform": dest.name, "requests": requests_,
            "warnings": list(warnings)}


def safe_https_url(base_url: str, path: Any) -> str | None:
    """Join a site-relative path onto base_url.

    Only https URLs on the destination's own site are returned; anything else gives None.
    """
    if not isinstance(path, str) or not path:
        return None
    if path.startswith(base_url + "/"):
        return path
    if path.startswith("/") and not path.startswith("//"):
        return base_url + path
    return None


# ---------------------------------------------------------------------------- tag suggestions
# Each adapter has suggest_url(dest, text), SUGGEST_ACCEPT and parse_suggestions(answer); the
# lookups themselves are made by suggest.py. Every name a site sends back goes through
# suggestion(), so the page only ever gets short, plain, one-line text.
CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")  # also used by app.py
_MAX_NAME = 200


def _clean_name(value) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip()
    if not value or len(value) > _MAX_NAME or CONTROL_CHARS.search(value):
        return None
    return value


# Why a tag matched what was typed, when its name doesn't simply start with it (the page
# shows a short note): "alias" (alias = the other name typed), "other_name" (Danbooru's other
# names, alias = that name), "abbreviation" (Danbooru, alias = the abbreviation) and
# "spelling" (Danbooru's close-spelling match, no alias).
SUGGESTION_REASONS = frozenset({"alias", "other_name", "abbreviation", "spelling"})
# Tag kinds when copying tags to another box (static/app.js). Each adapter's KIND_READ says
# which prefixes in its box name a kind for certain ({"creator": "artist"}), KIND_WRITE which
# prefix its box puts on a kind ({"artist": "creator"}); only artist, character, species and
# copyright. Stricter than the adapters' _PREFIXES (the suggestion colours): only prefixes
# that always mean that kind.

# The kinds of tag the page can colour (static/style.css, .cat-*); general tags have none.
# Each adapter maps its site's own categories or name prefixes to these.
SUGGESTION_CATEGORIES = frozenset({"artist", "character", "species", "copyright", "meta", "lore",
                                   "model"})


def number_category(number, categories: dict[int, str]) -> str | None:
    """The category a site's category number stands for, or None (also for a bool or text)."""
    return categories.get(number) if isinstance(number, int) and not isinstance(number, bool) else None


def prefix_category(name: str, prefixes: dict[str, str]) -> str | None:
    """The category a name's prefix stands for ("species:fox" -> "species"), or None."""
    head, sep, _ = name.partition(":")
    return prefixes.get(head.strip().lower()) if sep else None


def suggestion(name, count=None, alias=None, why=None, category=None) -> dict | None:
    """{"name", "count", "alias", "why", "category"} from a site's answer, or None if the name
    isn't usable. A count that isn't a whole number is left out; so is an alias equal to the
    name, and a category the page doesn't know. An alias with no other reason is an alias."""
    name = _clean_name(name)
    if name is None:
        return None
    if not isinstance(count, int) or isinstance(count, bool) or count < 0:
        count = None
    alias = _clean_name(alias)
    if alias is not None and alias.lower() == name.lower():
        alias = None
    if why not in SUGGESTION_REASONS or (why != "spelling" and alias is None):
        why = "alias" if alias is not None else None
    if category not in SUGGESTION_CATEGORIES:
        category = None
    return {"name": name, "count": count, "alias": alias, "why": why, "category": category}


def suggestions(items) -> list[dict]:
    """The usable suggestions, in the site's order, without repeated names."""
    out, seen = [], set()
    for item in items:
        if item and item["name"].lower() not in seen:
            seen.add(item["name"].lower())
            out.append(item)
    return out
