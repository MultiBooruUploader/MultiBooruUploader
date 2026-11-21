"""Adapter for Philomena-based sites (BeastForge, Tantabus).

BeastForge publishes no upload API documentation. Tantabus documents only a URL-based JSON
upload. This adapter follows the upstream Philomena source (philomena-dev/philomena,
master):
- POST /api/v1/json/images, with no captcha on this path.
- ApiTokenPlug reads conn.params["key"], which merges query and body params, so `key` is
  sent as a multipart form field and never appears in a URL.
- The file goes in multipart image[image].
- Creation casts image[description] (sent as Markdown, converted from the DText description
  by markup.py; BeastForge keeps [section] tags) and image[anonymous], with tags in image[tag_input] (comma-separated).
- Sources go in image[sources][N][source] (SourceInputForm; also what BeastForge's own web
  form sends). The old image[source_url] field is no longer used upstream.
- The tag validator needs at least 3 tags and at least one rating tag. Rating tags come in
  groups (Philomena's TagValidator, and both sites' Tag Guidelines): safe can't be combined
  with any other rating, and at most one sexual and one dark rating are allowed; grotesque
  combines with both. validate_tags checks the same, so an upload is never refused for it.

Confirmed by real uploads on both sites: key in the body
authenticates, the success JSON is {"image": {"id"}}, duplicates and wrong keys are reported,
and sources are saved.

Tag rule: the BeastForge tag box is comma-separated with spaces allowed inside a tag. Each
tag is trimmed, empty entries are dropped and the rest are joined with ", ".
"""

from __future__ import annotations

import re
from urllib.parse import quote

import requests

from .base import (ALREADY_ON_SITE, BROWSER_CHECK_LOGIN, BROWSER_CHECK_UPLOAD, HIDDEN,
                   RATE_LIMITED, TIMEOUT, Destination, UploadFile, browser_check, build_user_agent,
                   describe_file, flatten_errors, login_failed, make_preview, make_result,
                   network_error_result, parse_json, prefix_category, preview_request, redact,
                   suggestion, suggestions)
from .markup import dtext_to_markdown

ENGINE = "Philomena"
MIN_TAGS = 3
TAG_FORMAT = "comma"  # the rating is a tag; the box is drawn by templates/index.html
# Tag kinds when copying tags to another box: KIND_READ and KIND_WRITE (see base.py).
# The sites write the artist as creator:name (artist: also seen). oc: is read as a character
# but never written: the app can't tell an original character from a canon one. Other
# namespaces (commissioner:, editor:, prompter:, …) aren't artists, so they're copied as is.
KIND_READ = {"creator": "artist", "artist": "artist", "oc": "character"}
KIND_WRITE = {"artist": "creator"}
# The kind of tags these sites use (BeastForge and Tantabus). Tags are copied only between tag boxes
# of the same style (static/app.js), and Auto-Tag uses the tagger for that style.
TAG_STYLE = "furry"
AUTOTAG_KIND = TAG_STYLE  # which Auto-Tag model suits these sites
RECOMMENDED_GENERAL_TAGS = 0  # no count advice on these sites
# The rating tags, in the order the page lists them.
RATING_TAG_LIST = ("safe", "suggestive", "questionable", "explicit",
                   "semi-grimdark", "grimdark", "grotesque")
RATING_TAGS = frozenset(RATING_TAG_LIST)
SEXUAL_RATINGS = ("suggestive", "questionable", "explicit")
DARK_RATINGS = ("semi-grimdark", "grimdark")
# The Rating checkboxes on the page, in the sites' groups: (id, name shown, tags). A group
# with a name takes one rating at most (the page reads that from the template); safe goes
# alone. The same rules as rating_mix_errors.
RATING_GROUPS = (("safe", "", ("safe",)), ("sexual", "Sexual", SEXUAL_RATINGS),
                 ("dark", "Dark", DARK_RATINGS), ("gross", "", ("grotesque",)))
# The same colors as the other sites' rating buttons (static/style.css); dark and gross none.
RATING_CSS = {"safe": "rating-s", "suggestive": "rating-sens", "questionable": "rating-q",
              "explicit": "rating-e"}
# The sites' own one-line definitions (BeastForge's and Tantabus's Tag Guidelines), shown when
# the pointer rests on a rating on the page.
RATING_DEFINITIONS = {
    "safe": "Safe for work and children.",
    "suggestive": "Sexual implications and risqué/indecent acts or appearances like nudity.",
    "questionable": "Sexual acts that aren't quite sex, things closely resembling genitals, "
                    "and nudity with actual features like nipples.",
    "explicit": "Reproductive fluids and outright sex or genitals.",
    "semi-grimdark": "Dark, but not nightmare-inducing.",
    "grimdark": "Dark to the point of nightmares/PTSD.",
    "grotesque": "Disgusting.",
}
BODY_TYPE_TAGS = frozenset({"anthro", "feral", "human", "humanoid", "semi-anthro", "taur",
                            "zero pictured"})
# Philomena's mime-type check (engine source) and Tantabus's API docs.
FILE_TYPES = frozenset({"png", "jpg", "jpeg", "gif", "svg", "webm"})

# Newer Philomena: "has already been uploaded: it's image #N".
_DUPLICATE = re.compile(r"already been uploaded: it's image #?(\d+)", re.IGNORECASE)
# Older Philomena (Tantabus API docs): image_orig_sha512_hash: ["has already been taken"].
_DUPLICATE_OLD = re.compile(r"image_orig_sha512_hash\W+has already been taken", re.IGNORECASE)


def split_tags(text: str) -> list[str]:
    seen, tags = set(), []
    for raw in (text or "").split(","):
        tag = " ".join(raw.split())
        if tag and tag.lower() not in seen:
            seen.add(tag.lower())
            tags.append(tag)
    return tags


def normalize_tags(text: str) -> str:
    return ", ".join(split_tags(text))


def validate_tags(text: str, label: str = "BeastForge/Tantabus") -> list[str]:
    tags = split_tags(text)
    errors = []
    if len(tags) < MIN_TAGS:
        errors.append(f"{label} tags: at least {MIN_TAGS} comma-separated tags are required "
                      f"(you entered {len(tags)}).")
    if not any(t.lower() in RATING_TAGS for t in tags):
        errors.append(f"{label} tags: a rating tag is required ("
                      + ", ".join(RATING_TAG_LIST) + ").")
    return errors + rating_mix_errors(tags, label)


def rating_mix_errors(tags: list[str], label: str) -> list[str]:
    """The rating tags that can't go together, in the sites' terms."""
    lower = {t.lower() for t in tags}
    present = [r for r in RATING_TAG_LIST if r in lower]
    errors = []
    # The page's tag counter and Rating note say the same (static/app.js).
    if "safe" in present and len(present) > 1:
        others = ", ".join(r for r in present if r != "safe")
        errors.append(f"{label} tags: safe can't go with other ratings (remove safe or {others}).")
    for group, name in ((SEXUAL_RATINGS, "sexual"), (DARK_RATINGS, "dark")):
        chosen = [r for r in present if r in group]
        if len(chosen) > 1:
            errors.append(f"{label} tags: one {name} rating at most "
                          f"(you have {' and '.join(chosen)}).")
    return errors


def parse_metadata(form, label: str) -> tuple[dict, list[str]]:
    """This engine's part of the form: the shared tag box (the rating is a tag)."""
    tags = form.get("philomena_tags", "")
    return {"tags": tags}, validate_tags(tags, label)


def missing_tag_warnings(dest: Destination, text: str) -> list[str]:
    """Per-site tag rules (Destination.tag_warnings) the upload may not enforce."""
    tags = {t.lower() for t in split_tags(text)}
    warnings = []
    for label, group in dest.tag_warnings:
        if not tags & set(group):
            examples = ", ".join(sorted(group)[:3])
            warnings.append(f"No {label} tag ({examples}, …); {dest.name}'s tag rules "
                            "require one.")
    return warnings


def build_form(file: UploadFile, metadata: dict, api_key: str,
               anonymous: bool = False, sections: bool = False) -> tuple[dict, dict]:
    sources = metadata.get("sources") or []
    data = {
        "key": api_key,
        "image[tag_input]": normalize_tags(metadata["philomena"]["tags"]),
        "image[description]": dtext_to_markdown(metadata.get("description") or "", sections),
        "image[anonymous]": "true" if anonymous else "false",
    }
    # Current Philomena builds an image's sources only from image[sources][N][source]
    # (SourceInputForm); the old image[source_url] field is no longer used.
    for i, src in enumerate(sources):
        data[f"image[sources][{i}][source]"] = src
    files = {
        "image[image]": (file.filename, file.data,
                         file.content_type or "application/octet-stream"),
    }
    return data, files


def _warnings(dest: Destination, metadata: dict) -> list[str]:
    return missing_tag_warnings(dest, metadata["philomena"]["tags"])


def preview(dest: Destination, file: UploadFile, metadata: dict, extras: dict) -> dict:
    data, _files = build_form(file, metadata, "", bool(extras.get("anonymous")),
                              dest.markdown_sections)
    data["key"] = HIDDEN
    return make_preview(dest, [preview_request(
        "POST", dest.base_url + "/api/v1/json/images", data,
        "API key as the form field \"key\" (not in the URL)",
        describe_file("image[image]", file))],
        _warnings(dest, metadata))


def check_login(dest: Destination, extras: dict) -> dict:
    """Read-only check of the API key.

    The site's API docs say GET /api/v1/json/filters/user returns 403 when "no key is given
    or it is invalid". This is a GET, so the key has to go in the query string (the one
    exception to keeping keys out of addresses). It goes over HTTPS only and is redacted from
    any error text.
    """
    username = extras.get("username") or ""
    api_key = extras.get("api_key") or ""
    try:
        response = requests.get(
            dest.base_url + "/api/v1/json/filters/user", params={"key": api_key},
            headers={"User-Agent": build_user_agent(dest, username),
                     "Accept": "application/json"},
            timeout=TIMEOUT)
    except requests.RequestException as exc:
        return network_error_result(dest, exc, api_key, may_have_posted=False)
    if response.status_code == 200:
        return make_result(dest, "success", "API key OK.", on_site=False)
    if browser_check(response):
        return make_result(dest, "failure", BROWSER_CHECK_LOGIN, on_site=False)
    if response.status_code in (401, 403):
        return make_result(dest, "failure", login_failed(dest))
    return make_result(dest, "failure", f"Unexpected response (HTTP {response.status_code}).")


def upload(dest: Destination, file: UploadFile, metadata: dict, extras: dict) -> dict:
    username = extras.get("username") or ""
    api_key = extras.get("api_key") or ""
    data, files = build_form(file, metadata, api_key, bool(extras.get("anonymous")),
                             dest.markdown_sections)
    warnings = _warnings(dest, metadata)

    try:
        response = requests.post(
            dest.base_url + "/api/v1/json/images",
            data=data,
            files=files,
            headers={"User-Agent": build_user_agent(dest, username),
                     "Accept": "application/json"},
            timeout=TIMEOUT,
            # The key is in the form: a redirect (307/308 would send the form again) never
            # takes it anywhere else.
            allow_redirects=False,
        )
    except requests.RequestException as exc:
        return network_error_result(dest, exc, api_key, warnings=warnings)

    return interpret_response(dest, response, api_key, warnings)


def _find_id(body) -> int | None:
    if isinstance(body, dict):
        image = body.get("image")
        if isinstance(image, dict) and isinstance(image.get("id"), int):
            return image["id"]
        if isinstance(body.get("id"), int):
            return body["id"]
    return None


# The site's own upload form, linked when the app can't post (Cloudflare's check).
UPLOAD_PAGE = "/images/new"


def interpret_response(dest: Destination, response, api_key: str = "", warnings=()) -> dict:
    warnings = list(warnings)
    status = response.status_code
    body = parse_json(response)

    if 200 <= status < 300:
        image_id = _find_id(body)
        if image_id is not None:
            return make_result(dest, "success", "Uploaded.",
                               f"{dest.base_url}/images/{image_id}", warnings)
        return make_result(dest, "success",
                           "Uploaded, but the post ID could not be read from the response; "
                           "find it in your uploads on the site.", None, warnings)

    if browser_check(response):
        return make_result(dest, "failure", BROWSER_CHECK_UPLOAD, dest.base_url + UPLOAD_PAGE,
                           warnings)
    if 300 <= status < 400:
        return make_result(dest, "failure",
                           f"The site answered with a redirect (HTTP {status}), so the upload "
                           "wasn't passed on. Check your uploads on the site before trying "
                           "again.", warnings=warnings)
    raw = redact(response.text, api_key)
    match = _DUPLICATE.search(response.text or "")
    if match:
        return make_result(dest, "failure", ALREADY_ON_SITE,
                           f"{dest.base_url}/images/{match.group(1)}", warnings, on_site=True)
    if _DUPLICATE_OLD.search(response.text or ""):
        return make_result(dest, "failure", ALREADY_ON_SITE,
                           None, warnings, on_site=True)
    if status == 401:
        return make_result(dest, "failure", login_failed(dest), warnings=warnings)
    if status == 403:
        return make_result(dest, "failure",
                           "Not allowed (banned, or uploading is disabled for this account).",
                           warnings=warnings)
    if status == 429:
        msg = body.get("error") if isinstance(body, dict) else None
        return make_result(dest, "failure",
                           RATE_LIMITED + (f" Site said: {redact(msg, api_key)}" if msg else ""),
                           warnings=warnings)
    if status == 400 and body is not None:
        lines = flatten_errors(body)
        if lines:
            return make_result(dest, "failure",
                               "Rejected: " + redact("; ".join(lines), api_key),
                               warnings=warnings)
    if status == 404:
        return make_result(dest, "failure",
                           f"Upload endpoint not found (HTTP 404). {dest.name} may not support "
                           "API uploads in the way upstream Philomena does.", warnings=warnings)
    return make_result(dest, "failure", f"HTTP {status}" + (f": {raw}" if raw else ""),
                       warnings=warnings)


# ---------------------------------------------------------------------------- tag suggestions
# The sites' own tag-box lookup, the version their own pages use (vsn=2, upstream since March
# 2025; tested on both sites, 2026-11-18): no login, most-used first, up to 10 results, at
# least 3 letters, {"suggestions": [{"alias", "canonical", "images"}]}, where alias is the
# other name that matched (null for the tag itself). A site without vsn=2 sends the old
# answer, a list of {"label": "fox (18386)", "value": "fox"} (5 results, aliases folded into
# their tag), which is read too. Asking for JSON only ("Accept: application/json") is refused
# with 406 on this route, so the header is */*.
SUGGEST_ACCEPT = "*/*"
_LABEL = re.compile(r"^(.*) \((\d+)\)$")
# The lookup sends no category, so only a namespace prefix gives one: Philomena's "origin"
# namespaces (who made it) as artist, oc: as character, series-like ones as copyright. Most
# species and character tags have no prefix, so no colour.
_PREFIXES = {**dict.fromkeys(("artist", "creator", "editor", "photographer", "colorist",
                              "prompter", "generator", "commissioner"), "artist"),
             "oc": "character", "series": "copyright", "comic": "copyright",
             "fanfic": "copyright", "art pack": "copyright"}


def suggest_url(dest: Destination, text: str) -> str:
    return f"{dest.base_url}/autocomplete/tags?vsn=2&term={quote(text, safe='')}&limit=10"


def parse_suggestions(answer) -> list[dict]:
    if isinstance(answer, list):
        return _old_suggestions(answer)
    items = answer.get("suggestions") if isinstance(answer, dict) else None
    if not isinstance(items, list):
        return []
    # A tag can come back itself and through its aliases: listed once, where it first comes,
    # and without an alias note if it matched itself.
    found: dict[str, dict] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        canonical = item.get("canonical")
        category = prefix_category(canonical, _PREFIXES) if isinstance(canonical, str) else None
        tag = suggestion(canonical, item.get("images"), item.get("alias"), category=category)
        if tag is None:
            continue
        key = tag["name"].lower()
        if key not in found:
            found[key] = tag
        elif tag["alias"] is None:
            found[key].update(alias=None, why=None)
    return suggestions(found.values())


def _old_suggestions(answer: list) -> list[dict]:
    out = []
    for item in answer:
        if not isinstance(item, dict):
            continue
        label, value = item.get("label"), item.get("value")
        m = _LABEL.match(label) if isinstance(label, str) else None
        category = prefix_category(value, _PREFIXES) if isinstance(value, str) else None
        out.append(suggestion(value, int(m[2]) if m else None, category=category))
    return suggestions(out)
