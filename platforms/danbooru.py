"""Adapter for Danbooru-based sites (AIBooru).

Sources:
- AIBooru's help:api, api:uploads, api:posts and howto:rate wiki pages: login + api_key or
  HTTP Basic auth; POST /uploads.json then POST /posts.json with upload_media_asset_id;
  post[tag_string], post[rating] (g/s/q/e), post[source], post[parent_id].
- Upstream Danbooru source (AIBooru's fork isn't public):
  - UploadPolicy permits upload[files][N], so the file goes in upload[files][0].
  - File uploads are processed during the request. Upload status is
    pending|processing|completed|error; asset status is pending|processing|active|failed.
  - PostsController#create reads a top-level upload_media_asset_id. Artist commentary goes
    in post[artist_commentary][original_description].
  - A duplicate (same MD5) at post creation merges tags into the existing post and answers
    with a 302 redirect to it, so redirects are never followed here. To avoid that merge,
    the upload is stopped after step 1 when media_asset.post already exists.

Field rules:
- Tags: the same syntax as e621ng (space-separated, underscores inside tags). Commas become
  spaces and whitespace collapses.
- Description: sent as the artist commentary's original description, since Danbooru has no
  description field. Sections become [expand] (markup.py).
- Sources: Danbooru keeps one source string, so only the first is sent, with a warning
  when there are more.
"""

from __future__ import annotations

import time
from urllib.parse import quote

import requests

from .base import (ALREADY_ON_SITE, BROWSER_CHECK, BROWSER_CHECK_LOGIN, BROWSER_CHECK_UPLOAD,
                   HIDDEN, RATE_LIMITED, TIMEOUT, Destination, UploadFile, browser_check,
                   build_user_agent, describe_file, flatten_errors, login_failed, make_preview,
                   make_result, network_error_result, normalize_space_tags, number_category,
                   parse_json, preview_request, redact, safe_https_url, space_tag_count,
                   suggestion, suggestions)
from .markup import dtext_for_danbooru

ENGINE = "Danbooru"
MIN_TAGS = 1  # Danbooru only warns; AIBooru's rules ask for 10+ general tags (shown as help)
RECOMMENDED_GENERAL_TAGS = 10
# The tag box on the page (templates/index.html, space_tag_box).
TAG_FORMAT = "space"
# The kind of tags these sites use (AIBooru: AI-generated anime art). Tags are copied only between tag boxes
# of the same style (static/app.js), and Auto-Tag uses the tagger for that style.
TAG_STYLE = "anime"
AUTOTAG_KIND = TAG_STYLE  # which Auto-Tag model suits these sites
TAG_PLACEHOLDER = "self-upload 1girl solo long_hair blue_eyes smile looking_at_viewer novelai"
TAG_HELP = ("Separate tags with spaces and use underscores inside multi-word tags (long_hair). "
            "AIBooru uses Danbooru-style tags, unlike the other sites: 1girl, 1boy or 2girls "
            "instead of female or male, and furry instead of anthro.")
RATING_CHOICES = (("g", "General", "rating-g", "safe"),
                  ("s", "Sensitive", "rating-sens", "suggestive"),
                  ("q", "Questionable", "rating-q", "questionable"),
                  ("e", "Explicit", "rating-e", "explicit"))
RATING_HELP = ("Required. General: nothing sexual or suggestive. Sensitive: mild suggestiveness, "
               "revealing outfits, light violence. Questionable: nudity or strongly sexual themes "
               "without explicit sex. Explicit: sex or visible genitals.")
RATINGS = {choice[0] for choice in RATING_CHOICES}
# Tag kinds when copying tags to another box: KIND_READ and KIND_WRITE (see base.py).
# artist: and character: name a new tag's category (AIBooru's howto:tag: "Character names
# carry the prefix character:"); on an existing tag of that category they change nothing.
KIND_READ = {"artist": "artist", "character": "character", "copyright": "copyright"}
KIND_WRITE = {"artist": "artist", "character": "character"}
# Upstream MediaAsset::FILE_TYPES, without swf/zip.
FILE_TYPES = frozenset({"jpg", "jpeg", "png", "gif", "webp", "avif", "mp4", "webm"})

POLL_SECONDS = 30  # how long to wait for a still-processing upload
POLL_INTERVAL = 2
_WORKING = ("pending", "processing")  # upload and media-asset statuses that may still change
_sleep = time.sleep  # replaced in tests


normalize_tags = normalize_space_tags
tag_count = space_tag_count


def validate_tags(text: str) -> list[str]:
    if tag_count(text) < MIN_TAGS:
        return [("AIBooru tags: enter at least one tag (AIBooru's rules ask for 10 or more "
                 "general tags).")]
    return []


def parse_metadata(form, label: str) -> tuple[dict, list[str]]:
    """This engine's part of the form: the AIBooru tag box and rating."""
    tags = form.get("danbooru_tags", "")
    rating = form.get("danbooru_rating", "")
    errors = [] if rating in RATINGS else [
        f"Choose a rating (General, Sensitive, Questionable or Explicit) for {label}."]
    return {"tags": tags, "rating": rating}, errors + validate_tags(tags)


def build_post_form(metadata: dict, extras: dict, asset_id) -> dict:
    db = metadata["danbooru"]
    sources = metadata.get("sources") or []
    data = {
        "upload_media_asset_id": str(asset_id),
        "post[tag_string]": normalize_tags(db["tags"]),
        "post[rating]": db["rating"],
        "post[source]": sources[0] if sources else "",
    }
    if extras.get("parent_id") is not None:
        data["post[parent_id]"] = str(extras["parent_id"])
    if metadata.get("description"):
        data["post[artist_commentary][original_description]"] = dtext_for_danbooru(
            metadata["description"])
    return data


def _warnings(metadata: dict) -> list[str]:
    sources = metadata.get("sources") or []
    if len(sources) > 1:
        return [(f"AIBooru keeps one source; only the first was sent ({len(sources) - 1} "
                 "not sent).")]
    return []


def _headers(dest: Destination, username: str) -> dict:
    return {"User-Agent": build_user_agent(dest, username), "Accept": "application/json"}


def preview(dest: Destination, file: UploadFile, metadata: dict, extras: dict) -> dict:
    auth = f"HTTP Basic (username: {extras.get('username') or ''}, API key: {HIDDEN})"
    step1 = preview_request("POST", dest.base_url + "/uploads.json", {}, auth,
                            describe_file("upload[files][0]", file),
                            note="Step 1: upload the file.")
    step2 = preview_request("POST", dest.base_url + "/posts.json",
                            build_post_form(metadata, extras, "<id from step 1>"), auth,
                            note="Step 2: create the post from the uploaded file.")
    return make_preview(dest, [step1, step2], _warnings(metadata))


def check_login(dest: Destination, extras: dict) -> dict:
    """Read-only check: GET /profile.json is documented on AIBooru's help:api page."""
    username = extras.get("username") or ""
    api_key = extras.get("api_key") or ""
    try:
        response = requests.get(dest.base_url + "/profile.json", auth=(username, api_key),
                                headers=_headers(dest, username), timeout=TIMEOUT)
    except requests.RequestException as exc:
        return network_error_result(dest, exc, api_key, username, may_have_posted=False)
    body = parse_json(response)
    if response.status_code == 200 and isinstance(body, dict) and body.get("name"):
        name = redact(body["name"], api_key)
        return make_result(dest, "success", f"Login OK for {name}.", on_site=False)
    if browser_check(response):
        return make_result(dest, "failure", BROWSER_CHECK_LOGIN, on_site=False)
    if response.status_code in (401, 403) or response.status_code == 200:
        return make_result(dest, "failure", login_failed(dest))
    return make_result(dest, "failure", f"Unexpected response (HTTP {response.status_code}).")


def _first_asset(upload_body) -> dict | None:
    assets = upload_body.get("upload_media_assets") if isinstance(upload_body, dict) else None
    if isinstance(assets, list) and assets and isinstance(assets[0], dict):
        return assets[0]
    return None


def _existing_post_id(asset: dict):
    """The post that already has this file, if any. Upstream Danbooru's UploadsController
    answers with upload_media_assets → media_asset → post."""
    media_asset = asset.get("media_asset")
    post = media_asset.get("post") if isinstance(media_asset, dict) else None
    if isinstance(post, dict) and isinstance(post.get("id"), int):
        return post["id"]
    return None


def _error_text(response, *secrets) -> str:
    body = parse_json(response)
    if body is not None:
        lines = flatten_errors(body)
        if lines:
            return redact("; ".join(lines), *secrets)
    return redact(response.text, *secrets)


# The site's own upload form, linked when the app can't post (Cloudflare's check).
UPLOAD_PAGE = "/uploads/new"


def _http_failure(dest, response, stage: str, secrets, warnings, extra_url=None) -> dict:
    status = response.status_code
    if browser_check(response):
        # The first step's check stops everything (link: the site's upload form); at the post
        # step the file is already up, and the link is to it.
        if stage == "Upload step":
            msg, extra_url = BROWSER_CHECK_UPLOAD, extra_url or dest.base_url + UPLOAD_PAGE
        else:
            msg = BROWSER_CHECK
    elif status == 401:
        msg = login_failed(dest)
    elif status == 403:
        msg = "Not allowed (account restricted, banned, or out of upload slots)."
    elif status == 429:
        msg = RATE_LIMITED
    else:
        detail = _error_text(response, *secrets)
        msg = f"HTTP {status}" + (f": {detail}" if detail else "")
    return make_result(dest, "failure", f"{stage}: {msg}", extra_url, warnings)


def upload(dest: Destination, file: UploadFile, metadata: dict, extras: dict) -> dict:
    username = extras.get("username") or ""
    api_key = extras.get("api_key") or ""
    secrets = (api_key, username)
    auth = (username, api_key)
    headers = _headers(dest, username)
    warnings = _warnings(metadata)

    # ---- step 1: upload the file
    try:
        response = requests.post(
            dest.base_url + "/uploads.json",
            files={"upload[files][0]": (file.filename, file.data,
                                        file.content_type or "application/octet-stream")},
            auth=auth, headers=headers, timeout=TIMEOUT, allow_redirects=False)
    except requests.RequestException as exc:
        return network_error_result(dest, exc, *secrets, warnings=warnings)
    if not 200 <= response.status_code < 300:
        return _http_failure(dest, response, "Upload step", secrets, warnings)

    body = parse_json(response)
    if not isinstance(body, dict) or not isinstance(body.get("id"), int):
        return make_result(dest, "failure",
                           "Upload step: unexpected response; check your uploads on the site.",
                           warnings=warnings)
    upload_id = body["id"]
    upload_url = f"{dest.base_url}/uploads/{upload_id}"

    # Poll (read-only) while the file is still being processed. A finished upload
    # ("completed" or "error") is final, even if it lists no file.
    asset = _first_asset(body)
    deadline = time.monotonic() + POLL_SECONDS
    while (body.get("status") in _WORKING
           or (asset is None and body.get("status") not in ("completed", "error"))
           or (asset is not None and asset.get("status") in _WORKING)):
        if body.get("status") == "error" or time.monotonic() >= deadline:
            break
        _sleep(POLL_INTERVAL)
        try:
            poll = requests.get(upload_url + ".json", auth=auth, headers=headers,
                                timeout=TIMEOUT)
        except requests.RequestException:
            break
        polled = parse_json(poll)
        if poll.status_code != 200 or not isinstance(polled, dict):
            break
        body, asset = polled, _first_asset(polled)

    if body.get("status") == "error" or (asset and asset.get("status") == "failed"):
        detail = (asset or {}).get("error") or body.get("error") or "unknown error"
        return make_result(dest, "failure",
                           "The site rejected the file: " + redact(detail, *secrets),
                           warnings=warnings)
    if asset is None and body.get("status") == "completed":
        return make_result(dest, "failure",
                           "Upload step: the site didn't say which file it stored. Finish the "
                           "post in the browser using the link.", upload_url, warnings)
    if not asset or asset.get("status") != "active" or not isinstance(asset.get("id"), int):
        return make_result(dest, "failure",
                           "The file is still processing on the site. Finish the post in the "
                           "browser using the link.", upload_url, warnings)

    existing = _existing_post_id(asset)
    if existing is not None:
        # Already posted: stop here, so the site doesn't merge our tags into that post.
        return make_result(dest, "failure", ALREADY_ON_SITE,
                           f"{dest.base_url}/posts/{existing}", warnings, on_site=True)

    # ---- step 2: create the post
    data = build_post_form(metadata, extras, asset["id"])
    try:
        response = requests.post(dest.base_url + "/posts.json", data=data, auth=auth,
                                 headers=headers, timeout=TIMEOUT, allow_redirects=False)
    except requests.RequestException as exc:
        result = network_error_result(dest, exc, *secrets, warnings=warnings)
        result["url"] = upload_url
        return result

    if 300 <= response.status_code < 400:
        location = response.headers.get("Location", "")
        url = safe_https_url(dest.base_url, location)
        return make_result(dest, "failure",
                           ALREADY_ON_SITE + " AIBooru merged your tags and "
                           "rating into the existing post; check it.", url, warnings,
                           on_site=True)
    post = parse_json(response)
    if 200 <= response.status_code < 300 and isinstance(post, dict) \
            and isinstance(post.get("id"), int):
        message = "Uploaded."
        if post.get("is_pending"):
            message = "Uploaded; waiting in the moderation queue."
        return make_result(dest, "success", message,
                           f"{dest.base_url}/posts/{post['id']}", warnings)
    result = _http_failure(dest, response, "Post step", secrets, warnings, upload_url)
    result["message"] += " The file is uploaded; finish the post in the browser using the link."
    return result


# ---------------------------------------------------------------------------- tag suggestions
# The site's own tag-box lookup (tested 2026-11-18): no login, exact matches first; an alias
# comes back as the real tag (value) with antecedent. Up to 100 allowed; 10 asked for.
SUGGEST_ACCEPT = "application/json"
# Danbooru's result types that say why a tag matched (AutocompleteService). Plain "tag" and
# "tag-word" (a word inside the name) need no note. A close spelling's antecedent is only
# what was typed, so it isn't shown.
_REASONS = {"tag-alias": "alias", "tag-other-name": "other_name",
            "tag-abbreviation": "abbreviation", "tag-autocorrect": "spelling"}
# Danbooru's tag categories: 0 general gets no colour. 6 "model" is AIBooru's own (the AI
# model an image was made with; its stylesheet's tag-type-6).
_CATEGORIES = {1: "artist", 3: "copyright", 4: "character", 5: "meta", 6: "model"}


def suggest_url(dest: Destination, text: str) -> str:
    return (f"{dest.base_url}/autocomplete.json?search[query]={quote(text, safe='')}"
            "&search[type]=tag_query&limit=10")


def parse_suggestions(answer) -> list[dict]:
    if not isinstance(answer, list):
        return []
    out = []
    for item in answer:
        if not isinstance(item, dict):
            continue
        why = _REASONS.get(item.get("type"))
        alias = None if why == "spelling" else item.get("antecedent")
        category = number_category(item.get("category"), _CATEGORIES)
        out.append(suggestion(item.get("value"), item.get("post_count"), alias, why, category))
    return suggestions(out)
