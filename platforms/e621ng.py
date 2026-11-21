"""Adapter for e621ng-based sites (blep.art, floofgens).

Sources:
- The sites' "Help: API" page: POST /uploads.json, multipart/form-data; login + api_key,
  HTTP Basic Auth allowed; required fields upload[file], upload[tag_string], upload[source]
  (may be blank) and upload[rating].
- The sites' own uploader script, which sends:
    upload[file], upload[tag_string], upload[rating],
    upload[source] = "" if "No available source" else "\\n".join(sources),
    upload[description], upload[parent_id] (only when set)
  and blocks submission with fewer than 4 unique tags.

Tag rule (the same as the sites' own uploader): the plain-text tag box is space-separated.
Commas are turned into spaces and runs of whitespace collapse to one space.
"""

from __future__ import annotations

from urllib.parse import quote

import requests

from .base import (ALREADY_ON_SITE, BROWSER_CHECK_LOGIN, BROWSER_CHECK_UPLOAD, HIDDEN,
                   RATE_LIMITED, SQE_RATINGS, TIMEOUT, Destination, UploadFile, browser_check,
                   build_user_agent, describe_file, login_failed, make_preview, make_result,
                   network_error_result, normalize_space_tags, number_category, parse_json,
                   preview_request, redact, safe_https_url, space_tag_count, suggestion,
                   suggestions)

ENGINE = "e621ng"
MIN_TAGS = 4  # the sites' uploader blocks below this
# From the sites' upload pages (accept= attribute and site-settings JSON).
FILE_TYPES = frozenset({"png", "apng", "jpg", "jpeg", "gif", "webp", "webm", "mp4"})
# Size limits from the same pages, shown as warnings before posting.
FILE_LIMITS = {"max_gif_mb": 20, "max_side_px": 15000}
RECOMMENDED_GENERAL_TAGS = 10  # the sites' uploader asks for confirmation below this
MAX_SOURCES = 10
# The tag box on the page (templates/index.html, space_tag_box).
TAG_FORMAT = "space"
# The kind of tags these sites use (blep.art and floofgens). Tags are copied only between tag boxes
# of the same style (static/app.js), and Auto-Tag uses the tagger for that style.
TAG_STYLE = "furry"
AUTOTAG_KIND = TAG_STYLE  # which Auto-Tag model suits these sites
TAG_PLACEHOLDER = "artist_name anthro fox solo standing orange_fur smile outside"
TAG_HELP = ("Separate tags with spaces and use underscores inside multi-word tags (orange_fur). "
            "Include the artist, characters, species, body type (anthro, feral, …) and any "
            "contentious content. Tag only what you can see in the image.")
RATING_CHOICES = SQE_RATINGS
RATING_HELP = ("Required. Safe: no nudity or sexual content. Questionable: nudity or sexual "
               "themes without explicit sex. Explicit: sex, visible genitals, masturbation and "
               "similar.")
RATINGS = {choice[0] for choice in RATING_CHOICES}
# Tag kinds when copying tags to another box: KIND_READ and KIND_WRITE (see base.py).
# The sites store an artist as plain gridanon; artist:, character: and the like typed in the
# box only set a new tag's category, so they are read but never written.
KIND_READ = {"artist": "artist", "character": "character", "species": "species",
             "copyright": "copyright"}
KIND_WRITE: dict[str, str] = {}
KEYS_EXPIRE = " API keys on these sites can expire; check your API keys page."

normalize_tags = normalize_space_tags
tag_count = space_tag_count


def validate_tags(text: str, label: str = "blep.art/floofgens") -> list[str]:
    count = tag_count(text)
    if count < MIN_TAGS:
        return [(f"{label} tags: at least {MIN_TAGS} different tags are required "
                 f"(you entered {count}).")]
    return []


def parse_metadata(form, label: str) -> tuple[dict, list[str]]:
    """This engine's part of the form: the shared e621ng tag box and rating."""
    tags = form.get("e621ng_tags", "")
    rating = form.get("e621ng_rating", "")
    errors = [] if rating in RATINGS else [
        f"Choose a rating (Safe, Questionable or Explicit) for {label}."]
    return {"tags": tags, "rating": rating}, errors + validate_tags(tags, label)


def build_form(file: UploadFile, metadata: dict, extras: dict) -> tuple[dict, dict]:
    """Return (data, files) for requests.post. Kept separate so tests can inspect it."""
    e6 = metadata["e621ng"]
    data = {
        "upload[tag_string]": normalize_tags(e6["tags"]),
        "upload[rating]": e6["rating"],
        "upload[source]": "\n".join(metadata.get("sources") or []),
    }
    if metadata.get("description"):
        data["upload[description]"] = metadata["description"]
    if extras.get("parent_id") is not None:
        data["upload[parent_id]"] = str(extras["parent_id"])
    files = {
        "upload[file]": (file.filename, file.data,
                         file.content_type or "application/octet-stream"),
    }
    return data, files


def preview(dest: Destination, file: UploadFile, metadata: dict, extras: dict) -> dict:
    data, _files = build_form(file, metadata, extras)
    auth = f"HTTP Basic (username: {extras.get('username') or ''}, API key: {HIDDEN})"
    return make_preview(dest, [preview_request(
        "POST", dest.base_url + "/uploads.json", data, auth,
        describe_file("upload[file]", file))])


def check_login(dest: Destination, extras: dict) -> dict:
    """Read-only check of the username and API key.

    The API docs say GET /favorites.json without user_id lists the logged-in user's
    favorites, and returns 404 when "the user is not logged in".
    """
    username = extras.get("username") or ""
    api_key = extras.get("api_key") or ""
    try:
        response = requests.get(
            dest.base_url + "/favorites.json", params={"limit": 1},
            auth=(username, api_key),
            headers={"User-Agent": build_user_agent(dest, username),
                     "Accept": "application/json"},
            timeout=TIMEOUT)
    except requests.RequestException as exc:
        return network_error_result(dest, exc, api_key, username, may_have_posted=False)
    if response.status_code == 200:
        return make_result(dest, "success", f"Login OK for {username}.", on_site=False)
    if browser_check(response):
        return make_result(dest, "failure", BROWSER_CHECK_LOGIN, on_site=False)
    if response.status_code in (401, 403, 404):
        return make_result(dest, "failure", login_failed(dest) + KEYS_EXPIRE)
    return make_result(dest, "failure", f"Unexpected response (HTTP {response.status_code}).")


def upload(dest: Destination, file: UploadFile, metadata: dict, extras: dict) -> dict:
    username = extras.get("username") or ""
    api_key = extras.get("api_key") or ""
    data, files = build_form(file, metadata, extras)

    try:
        response = requests.post(
            dest.base_url + "/uploads.json",
            data=data,
            files=files,
            auth=(username, api_key),
            headers={"User-Agent": build_user_agent(dest, username),
                     "Accept": "application/json"},
            timeout=TIMEOUT,
        )
    except requests.RequestException as exc:
        return network_error_result(dest, exc, api_key, username)

    return interpret_response(dest, response, api_key, username)


# The site's own upload form, linked when the app can't post (Cloudflare's check).
UPLOAD_PAGE = "/uploads/new"


def interpret_response(dest: Destination, response, api_key: str = "", username: str = "") -> dict:
    status = response.status_code
    if browser_check(response):
        return make_result(dest, "failure", BROWSER_CHECK_UPLOAD, dest.base_url + UPLOAD_PAGE)
    body = parse_json(response)
    body = body if isinstance(body, dict) else {}
    reason = body.get("reason")
    detail = body.get("message") or reason
    detail = redact(detail, api_key, username) if detail else ""

    if 200 <= status < 300 and body.get("success") is not False and body.get("location"):
        location = str(body["location"])
        url = safe_https_url(dest.base_url, location)
        if location.startswith("/uploads/"):
            return make_result(dest, "success",
                               "Upload received; the site is still processing it.", url)
        return make_result(dest, "success", "Uploaded.", url)

    if reason == "duplicate" or (status == 412 and body.get("post_id")):
        url = safe_https_url(dest.base_url, body.get("location"))
        if not url and isinstance(body.get("post_id"), int):
            url = f"{dest.base_url}/posts/{body['post_id']}"
        return make_result(dest, "failure", ALREADY_ON_SITE, url,
                           on_site=True)

    if status in (401, 403):
        return make_result(dest, "failure", login_failed(dest) + KEYS_EXPIRE
                           + (f" Site said: {detail}" if detail else ""))
    if status == 421:
        return make_result(dest, "failure",
                           "The site is throttling your uploads (upload limit). Try again later.")
    if status == 429:
        return make_result(dest, "failure", RATE_LIMITED)
    if status == 503:
        return make_result(dest, "failure", "The site is busy or rate-limiting. Try again later.")
    if detail:
        return make_result(dest, "failure", f"Rejected (HTTP {status}): {detail}")
    if 200 <= status < 300:
        return make_result(dest, "failure",
                           f"Unexpected response (HTTP {status}); check the site to see "
                           "whether the post was created.")
    text = redact(response.text, api_key, username)
    return make_result(dest, "failure", f"HTTP {status}" + (f": {text}" if text else ""))


# ---------------------------------------------------------------------------- tag suggestions
# The sites' own tag-box lookup (tested on both sites, 2026-11-18): no login, most-used first,
# 10 results; an alias comes back as the real tag with antecedent_name. expiry=7 is what the
# sites' own pages send (it lets the sites' servers keep the answer).
SUGGEST_ACCEPT = "application/json"


def suggest_url(dest: Destination, text: str) -> str:
    return (f"{dest.base_url}/tags/autocomplete.json?search[name_matches]="
            f"{quote(text, safe='')}&expiry=7")


# e621ng's tag categories (Tag::Categories): 0 general and 6 invalid get no colour.
_CATEGORIES = {1: "artist", 3: "copyright", 4: "character", 5: "species", 7: "meta", 8: "lore"}


def parse_suggestions(answer) -> list[dict]:
    if not isinstance(answer, list):
        return []
    return suggestions(suggestion(item.get("name"), item.get("post_count"), item.get("antecedent_name"),
                                  category=number_category(item.get("category"), _CATEGORIES))
                       for item in answer if isinstance(item, dict))
