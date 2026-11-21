"""Adapter for Shimmie 2 sites (Pawbooru).

Sources: Pawbooru's public extension list
(/api/internal/extensions) and Shimmie v2.12.2's source:
- No API keys: Pawbooru has the "User API Keys" extension turned off. Requests are logged in
  with a session (`Authorization: Bearer <user>:<session>`, core/Util/util.php). A session
  depends on the password and the user's network address, so it is fetched fresh for every
  check and post with the GraphQL `login(username, password)` mutation (ext/user), and never
  stored.
- Upload: POST /graphql_upload (ext/graphql) with the file in `data0` and the fields `tags`,
  `source`, `rating`, `description` and `parent`, which the rating, post_source,
  post_description and relationships extensions apply. The answer is
  {"results": [{"image_ids": [N]}]} or an error. A file already on the site gives
  ">>N already has hash …" (or, on sites set to merge duplicates, post N itself).
- Before uploading, the file's MD5 is looked up (GET /post/index.json?tags=md5:…, Ouroboros) so
  a duplicate is reported without touching the existing post. Nothing is read back after
  uploading, to keep the number of requests down.
- Logging in posts nothing, so it waits less (LOGIN_TIMEOUT) and is retried once after a
  timeout or connection error. Uploads are never retried.
- Anonymous users may not upload on Pawbooru, so a failed login can't become an anonymous post.

Field rules:
- Tags: space-separated with underscores, like e621ng; category prefixes such as species:fox
  are part of the tag. Commas become spaces and whitespace collapses.
- Rating: s, q or e.
- Description: DText converted to BBCode (markup.py).
- Sources: Shimmie keeps one source, so only the first is sent, with a warning when there are more.
"""

from __future__ import annotations

import hashlib
import logging
import re
from urllib.parse import quote

import requests

from .base import (ALREADY_ON_SITE, BROWSER_CHECK_LOGIN, BROWSER_CHECK_UPLOAD, HIDDEN,
                   RATE_LIMITED, SQE_RATINGS, TIMEOUT, Destination, UploadFile, browser_check,
                   build_user_agent, describe_file, login_failed, make_preview, make_result,
                   network_error_result, normalize_space_tags, parse_json, prefix_category,
                   preview_request, redact, space_tag_count, suggestion, suggestions)
from .markup import dtext_to_bbcode

ENGINE = "Shimmie"
MIN_TAGS = 1  # Shimmie needs one tag; Pawbooru's posts typically have many more
RECOMMENDED_GENERAL_TAGS = 10
# The tag box on the page (templates/index.html, space_tag_box).
TAG_FORMAT = "space"
# The kind of tags these sites use (Pawbooru). Tags are copied only between tag boxes
# of the same style (static/app.js), and Auto-Tag uses the tagger for that style.
TAG_STYLE = "furry"
AUTOTAG_KIND = TAG_STYLE  # which Auto-Tag model suits these sites
TAG_PLACEHOLDER = "artist:name species:fox anthro solo standing orange_fur smile"
TAG_HELP = "Separate tags with spaces and use underscores inside multi-word tags (orange_fur)."
RATING_CHOICES = SQE_RATINGS
RATING_HELP = ("Required. Safe: no nudity or sexual content. Questionable: nudity or sexual "
               "themes without explicit sex. Explicit: sex, visible genitals and similar.")
RATINGS = {choice[0] for choice in RATING_CHOICES}
# Tag kinds when copying tags to another box: KIND_READ and KIND_WRITE (see base.py).
# Pawbooru's categories are part of the tag (artist:name, species:fox). meta: and lore: are
# left out until it's confirmed that e621's meta tags belong there.
KIND_READ = {"artist": "artist", "character": "character", "species": "species",
             "copyright": "copyright"}
KIND_WRITE = {"artist": "artist", "character": "character", "species": "species",
              "copyright": "copyright"}
# Pawbooru's enabled handlers: handle_image (jpg, png, gif, webp) and handle_video (mp4, webm).
FILE_TYPES = frozenset({"jpg", "jpeg", "png", "gif", "webp", "mp4", "webm"})

LOGIN_QUERY = ("mutation Login($username: String!, $password: String!) { "
               "login(username: $username, password: $password) "
               "{ user { name } session error } }")
_DUPLICATE = re.compile(r">>(\d+) already has hash")
# Logging in should take seconds; a stuck login fails in half a minute instead of three.
LOGIN_TIMEOUT = (TIMEOUT[0], 30)
LOGIN_ATTEMPTS = 2  # one retry after a timeout or connection error

log = logging.getLogger("mbu.shimmie")


class _Failure(Exception):
    """Carries a finished failure result out of a helper."""

    def __init__(self, result: dict):
        super().__init__(result.get("message"))
        self.result = result


# ---------------------------------------------------------------------------- form
normalize_tags = normalize_space_tags
tag_count = space_tag_count


def validate_tags(text: str) -> list[str]:
    if tag_count(text) < MIN_TAGS:
        return ["Pawbooru tags: enter at least one tag."]
    return []


def parse_metadata(form, label: str) -> tuple[dict, list[str]]:
    """This engine's part of the form: the Shimmie tag box and rating."""
    tags = form.get("shimmie_tags", "")
    rating = form.get("shimmie_rating", "")
    errors = [] if rating in RATINGS else [
        f"Choose a rating (Safe, Questionable or Explicit) for {label}."]
    return {"tags": tags, "rating": rating}, errors + validate_tags(tags)


def build_upload_form(metadata: dict, extras: dict) -> dict:
    sm = metadata["shimmie"]
    sources = metadata.get("sources") or []
    data = {"tags": normalize_tags(sm["tags"]), "rating": sm["rating"]}
    if sources:
        data["source"] = sources[0]
    if metadata.get("description"):
        data["description"] = dtext_to_bbcode(metadata["description"])
    if extras.get("parent_id") is not None:
        data["parent"] = str(extras["parent_id"])
    return data


def _warnings(metadata: dict) -> list[str]:
    sources = metadata.get("sources") or []
    if len(sources) > 1:
        return [(f"Pawbooru keeps one source; only the first was sent ({len(sources) - 1} "
                 "not sent).")]
    return []


# ---------------------------------------------------------------------------- requests
def _headers(dest: Destination, username: str) -> dict:
    return {"User-Agent": build_user_agent(dest, username), "Accept": "application/json"}


# The site's own upload form, linked when the app can't post (Cloudflare's check).
UPLOAD_PAGE = "/upload"


def _login(dest: Destination, username: str, password: str, headers: dict,
           for_upload: bool = False) -> tuple[str, str]:
    """(account name, session) from GraphQL login; raises _Failure otherwise.

    A timeout or connection error is retried once (logging in posts nothing); a wrong
    password isn't. Logged: the step and the error type only, never credentials.
    """
    secrets = (password, username)
    for attempt in range(1, LOGIN_ATTEMPTS + 1):
        try:
            response = requests.post(
                dest.base_url + "/graphql",
                json={"query": LOGIN_QUERY,
                      "variables": {"username": username, "password": password}},
                headers=headers, timeout=LOGIN_TIMEOUT, allow_redirects=False)
            break
        except requests.RequestException as exc:
            retry = attempt < LOGIN_ATTEMPTS and isinstance(
                exc, (requests.Timeout, requests.ConnectionError))
            log.warning("%s login: %s%s", dest.name, type(exc).__name__,
                        "; retrying" if retry else "")
            if retry:
                continue
            result = network_error_result(dest, exc, *secrets, may_have_posted=False)
            message = result["message"]
            result["message"] = ("Login: " + message[:1].lower() + message[1:]
                                 + (" Nothing was uploaded." if for_upload else ""))
            raise _Failure(result) from None
    if response.status_code == 429:
        raise _Failure(make_result(dest, "failure", "Login: " + RATE_LIMITED[:1].lower()
                                   + RATE_LIMITED[1:]))
    if browser_check(response):
        if for_upload:
            raise _Failure(make_result(dest, "failure", BROWSER_CHECK_UPLOAD,
                                       dest.base_url + UPLOAD_PAGE))
        raise _Failure(make_result(dest, "failure", BROWSER_CHECK_LOGIN, on_site=False))
    body = parse_json(response)
    login = None
    if isinstance(body, dict) and isinstance(body.get("data"), dict):
        login = body["data"].get("login")
    if response.status_code != 200 or not isinstance(login, dict):
        raise _Failure(make_result(
            dest, "failure", f"Login: unexpected response (HTTP {response.status_code})."))
    user = login.get("user") if isinstance(login.get("user"), dict) else {}
    name, session = user.get("name"), login.get("session")
    if not (isinstance(name, str) and name and name != "Anonymous"
            and isinstance(session, str) and session):
        raise _Failure(make_result(dest, "failure", login_failed(dest)))
    return name, session


def preview(dest: Destination, file: UploadFile, metadata: dict, extras: dict) -> dict:
    username = extras.get("username") or ""
    login = preview_request(
        "POST", dest.base_url + "/graphql",
        {"query": "login(username, password)", "username": username, "password": HIDDEN},
        "none (this request logs in)",
        note="Step 1: log in; the site answers with a session for steps 2 and 3.")
    auth = f"Authorization: Bearer {username}:{HIDDEN} (session from step 1)"
    check = preview_request("GET", dest.base_url + "/post/index.json",
                            {"tags": "md5:<the file's MD5>", "limit": "1"}, auth,
                            note="Step 2: check whether the image is already on the site.")
    upload = preview_request("POST", dest.base_url + "/graphql_upload",
                             build_upload_form(metadata, extras), auth,
                             describe_file("data0", file), note="Step 3: upload the post.")
    return make_preview(dest, [login, check, upload], _warnings(metadata))


def check_login(dest: Destination, extras: dict) -> dict:
    """Logs in (GraphQL login) without posting anything."""
    username = extras.get("username") or ""
    password = extras.get("api_key") or ""
    try:
        name, _session = _login(dest, username, password, _headers(dest, username))
    except _Failure as failure:
        return failure.result
    return make_result(dest, "success", f"Login OK for {redact(name, password)}.",
                       on_site=False)


def _existing_post_id(dest: Destination, headers: dict, md5: str):
    """The post that already has this file, or None (also when the lookup fails)."""
    try:
        response = requests.get(dest.base_url + "/post/index.json",
                                params={"tags": f"md5:{md5}", "limit": "1"},
                                headers=headers, timeout=TIMEOUT)
    except requests.RequestException:
        return None
    body = parse_json(response)
    if response.status_code == 200 and isinstance(body, list) and body \
            and isinstance(body[0], dict) and isinstance(body[0].get("id"), int):
        return body[0]["id"]
    return None


def _upload_error(body) -> str | None:
    if isinstance(body, dict) and body.get("error"):
        return str(body["error"])
    results = body.get("results") if isinstance(body, dict) else None
    if isinstance(results, list) and results and isinstance(results[0], dict) \
            and results[0].get("error"):
        return str(results[0]["error"])
    return None


def _new_post_id(body):
    results = body.get("results") if isinstance(body, dict) else None
    if isinstance(results, list) and results and isinstance(results[0], dict):
        ids = results[0].get("image_ids")
        if isinstance(ids, list) and ids and isinstance(ids[0], int):
            return ids[0]
    return None


def upload(dest: Destination, file: UploadFile, metadata: dict, extras: dict) -> dict:
    username = extras.get("username") or ""
    password = extras.get("api_key") or ""
    headers = _headers(dest, username)
    warnings = _warnings(metadata)

    # ---- step 1: log in
    try:
        name, session = _login(dest, username, password, headers, for_upload=True)
    except _Failure as failure:
        failure.result["warnings"] = warnings
        return failure.result
    secrets = (password, session, username)
    authed = {**headers, "Authorization": f"Bearer {name}:{session}"}

    def post_url(post_id) -> str:
        return f"{dest.base_url}/post/view/{post_id}"

    # ---- step 2: already on the site?
    # The site's own lookup by MD5, not protection; marked so systems in FIPS mode allow it.
    md5 = hashlib.md5(file.data, usedforsecurity=False).hexdigest()
    existing = _existing_post_id(dest, authed, md5)
    if existing is not None:
        return make_result(dest, "failure", ALREADY_ON_SITE,
                           post_url(existing), warnings, on_site=True)

    # ---- step 3: upload
    form = build_upload_form(metadata, extras)
    try:
        response = requests.post(
            dest.base_url + "/graphql_upload", data=form,
            files={"data0": (file.filename, file.data,
                             file.content_type or "application/octet-stream")},
            headers=authed, timeout=TIMEOUT, allow_redirects=False)
    except requests.RequestException as exc:
        return network_error_result(dest, exc, *secrets, warnings=warnings)
    if response.status_code == 429:
        return make_result(dest, "failure", RATE_LIMITED, warnings=warnings)
    if browser_check(response):
        return make_result(dest, "failure", BROWSER_CHECK_UPLOAD, dest.base_url + UPLOAD_PAGE,
                           warnings)
    body = parse_json(response)
    error = _upload_error(body)
    if error:
        duplicate = _DUPLICATE.search(error)
        if duplicate:
            return make_result(dest, "failure", ALREADY_ON_SITE,
                               post_url(duplicate.group(1)), warnings, on_site=True)
        return make_result(dest, "failure", "The site refused the upload: "
                           + redact(error, *secrets), warnings=warnings)
    post_id = _new_post_id(body)
    if response.status_code != 200 or post_id is None:
        detail = "" if body is not None else redact(response.text, *secrets)
        return make_result(dest, "failure",
                           f"Unexpected response (HTTP {response.status_code})"
                           + (f": {detail}" if detail else "")
                           + ". Check your uploads on the site before trying again.",
                           warnings=warnings)

    return make_result(dest, "success", "Uploaded.", post_url(post_id), warnings)


# ---------------------------------------------------------------------------- tag suggestions
# Shimmie's autocomplete extension, on at Pawbooru (tested 2026-11-18): no login, most-used
# first. The answer is {name: {"newtag": real tag or null, "count": N}}: for an alias the name
# is what was typed and newtag the real tag, which Shimmie's own page inserts (ext/autocomplete).
# Without limit it returns up to 1,000 tags, so limit=10 is always sent.
SUGGEST_ACCEPT = "application/json"


def suggest_url(dest: Destination, text: str) -> str:
    return f"{dest.base_url}/api/internal/autocomplete?s={quote(text, safe='')}&limit=10"


# The category is the name's prefix (Shimmie's tag categories); unknown prefixes get no colour.
_PREFIXES = {"artist": "artist", "creator": "artist", "character": "character", "oc": "character",
             "species": "species", "copyright": "copyright", "series": "copyright",
             "meta": "meta", "lore": "lore"}


def parse_suggestions(answer) -> list[dict]:
    if not isinstance(answer, dict):
        return []
    out = []
    for name, info in answer.items():
        if not isinstance(info, dict):
            continue
        real = info.get("newtag")
        if isinstance(real, str) and real.strip():
            out.append(suggestion(real, info.get("count"), name, category=prefix_category(real, _PREFIXES)))
        else:
            out.append(suggestion(name, info.get("count"), category=prefix_category(name, _PREFIXES)))
    return suggestions(out)
