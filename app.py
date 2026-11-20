"""MultiBooruUploader: a local, single-user web form that posts an image to multiple boorus.

Run with:  python app.py   then open http://127.0.0.1:5000

The app is for use on your own computer only. It binds to 127.0.0.1 and has debug mode off.
It saves nothing, except a login you choose to save, which goes only into the operating
system's credential store (credentials.py). See README.md.
"""

from __future__ import annotations

import sys

# The same minimum as start.bat and start.sh. 3.14 is recommended (README.md).
if sys.version_info < (3, 11):  # noqa: UP036  e.g. macOS's built-in python3 is 3.9
    sys.exit("MultiBooruUploader needs Python 3.11 or newer; 3.14 is recommended (this is "
             f"{sys.version_info.major}.{sys.version_info.minor}). See README.md.")

# Imported after the version check, so an older Python gets the message above.
import logging
import os
import re
import secrets
import socket
import threading
import time

from flask import Flask, abort, jsonify, render_template, request
from werkzeug.exceptions import RequestEntityTooLarge

import credentials
import platforms
import suggest
import updates
from platforms import FAMILY_MODULES, UploadFile, make_result, philomena
from platforms.base import APP_USER_AGENT, CONTROL_CHARS, redact
from tagger import paths as tagger_paths  # stdlib only; models load elsewhere
from tagger import settings as tagger_settings


# ---------------------------------------------------------------------------- configuration
def env_number(name: str, default: int, low: int, high: int) -> int:
    """A whole-number setting from the environment; a bad value stops with a short message."""
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    if not (raw.isascii() and raw.isdigit()) or not low <= int(raw) <= high:
        sys.exit(f"The {name} setting must be a whole number from {low} to {high} "
                 f"(it is {raw[:20]!r}). Change or remove it, then start the app again.")
    return int(raw)


HOST = "127.0.0.1"  # never 0.0.0.0: local use only
PORT = env_number("MBU_PORT", 5000, 1, 65535)
MAX_UPLOAD_MB = env_number("MBU_MAX_UPLOAD_MB", 105, 1, 10_000)  # whole request, in MB
CHECK_UPDATES = env_number("MBU_CHECK_UPDATES", 1, 0, 1)  # 0: never ask GitHub (updates.py)
MAX_SOURCES = 10
MAX_DESCRIPTION_BYTES = 50_000  # Philomena's limit; e621ng's is 50,000 characters

# Looked up at request time so tests can replace it.
DESTINATIONS = platforms.DESTINATIONS

# A new random token every time the app starts; never stored anywhere.
CSRF_TOKEN = secrets.token_urlsafe(32)

_URL_RE = re.compile(r"^https?://\S+$", re.IGNORECASE)
_INT_RE = re.compile(r"^\d+$")

# ---------------------------------------------------------------------------- logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("mbu")
# urllib3 logs full request URLs at DEBUG; keep it (and requests) quiet.
logging.getLogger("urllib3").setLevel(logging.WARNING)
logging.getLogger("requests").setLevel(logging.WARNING)

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_MB * 1024 * 1024


# ---------------------------------------------------------------------------- request guard
def _allowed_hosts() -> set[str]:
    return {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}


@app.before_request
def guard():
    """Block DNS-rebinding and cross-site requests."""
    if request.host not in _allowed_hosts():
        abort(403, "Unexpected Host header.")
    origin = request.headers.get("Origin")
    if origin is not None and origin != f"http://{request.host}":
        abort(403, "Cross-origin request refused.")
    if request.method == "POST":
        # Sent by app.js as a custom header. Another site can't send it without a CORS
        # preflight, which this app never approves.
        token = request.headers.get("X-CSRF-Token", "")
        if not secrets.compare_digest(token, CSRF_TOKEN):
            abort(403, "Missing or invalid form token. Reload the page and try again.")


# Sent with every answer. The page can't be shown inside another website's page (so it can't
# be used to trick a click), only the app's own script files run, the browser doesn't guess
# file types, and links carry no "came from" address. Images, styles and the file preview
# are left alone.
SECURITY_HEADERS = {
    "Content-Security-Policy": ("script-src 'self'; object-src 'none'; base-uri 'none'; "
                                "form-action 'self'; frame-ancestors 'none'"),
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


@app.after_request
def security_headers(response):
    for name, value in SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    return response


@app.errorhandler(403)
def forbidden(err):
    return jsonify(errors=[getattr(err, "description", "Forbidden.")]), 403


@app.errorhandler(RequestEntityTooLarge)
def too_large(_err):
    return jsonify(errors=[(f"The upload is too large. The limit is {MAX_UPLOAD_MB} MB "
                            "(set the MBU_MAX_UPLOAD_MB environment variable to change it).")]), 413


@app.errorhandler(Exception)
def unexpected(err):
    # Never return a stack trace. Log only the exception type.
    if hasattr(err, "code") and isinstance(err.code, int):
        return jsonify(errors=[getattr(err, "description", "Request error.")]), err.code
    log.error("Unexpected server error: %s", type(err).__name__)
    return jsonify(errors=["Unexpected server error."]), 500


# ---------------------------------------------------------------------------- pages
def _dest_view(dest) -> dict:
    """Template-friendly copy of a Destination's display data (JSON-serialisable)."""
    return {
        "id": dest.id, "name": dest.name, "base_url": dest.base_url, "family": dest.family,
        "needs_username": dest.needs_username,
        "description": dest.description, "icon": dest.icon,
        "api_key_help": dest.api_key_help, "api_key_url": dest.api_key_url,
        "secret_label": dest.secret_label, "secret_name": dest.secret_name,
        "tag_help": dest.tag_help,
        "tag_guide_url": dest.tag_guide_url,
        "rating_guide_url": dest.rating_guide_url,
        "tag_warnings": [{"label": label, "tags": sorted(tags)}
                         for label, tags in dest.tag_warnings],
        "required_kinds": [{"kind": r.kind, "label": r.label, "text": r.text, "tags": list(r.tags),
                            "prefixed": r.prefixed, "clues": r.clues} for r in dest.required_kinds],
        "file_types": sorted(dest.file_types),
        "file_limits": {name: value for name, value in (("max_gif_mb", dest.max_gif_mb),
                                                         ("max_side_px", dest.max_side_px))
                        if value is not None},
        "supports_parent": dest.supports_parent,
        "supports_anonymous": dest.supports_anonymous,
        # Only the username of a saved login; the key never goes into the page.
        "saved_username": credentials.saved_username(dest),
    }


# How file types are listed in the page's help, and which spelling stands for which.
_TYPE_ORDER = ("png", "apng", "jpg", "gif", "webp", "avif", "svg", "webm", "mp4")


def _list_words(words: list[str]) -> str:
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def file_type_help() -> list[str]:
    """One sentence per group of sites that accept the same files, built from the same
    Destination data that drives the warnings before posting."""
    groups: dict[tuple, list[str]] = {}
    for dest in DESTINATIONS:
        if not dest.file_types:  # nothing known: no sentence
            continue
        key = (dest.file_types, dest.max_gif_mb, dest.max_side_px)
        groups.setdefault(key, []).append(dest.name)
    out = []
    for (types, max_gif_mb, max_side_px), names in groups.items():
        shown = [t for t in _TYPE_ORDER if t in types]
        shown += sorted(types - set(_TYPE_ORDER) - {"jpeg"})
        if max_gif_mb:
            shown = [f"gif (max {max_gif_mb} MB)" if t == "gif" else t for t in shown]
        sentence = (f"{' & '.join(names)} accept{'s' if len(names) == 1 else ''} "
                    f"{_list_words(shown)}")
        if max_side_px:
            sentence += f", up to {max_side_px:,} px per side"
        out.append(sentence + ".")
    return out


@app.get("/")
def index():
    families = []
    for family, module in FAMILY_MODULES.items():
        dests = [d for d in DESTINATIONS if d.family == family]
        if dests:
            # Engine facts come from the adapter module (ENGINE, MIN_TAGS, …). The note says
            # what the grouped sites have in common: the tag format, not the tags themselves.
            note = f"{module.ENGINE} tag format"
            families.append({"id": family,
                             "short": " & ".join(d.name for d in dests),
                             "note": note,
                             "engine": module.ENGINE,
                             "min_tags": module.MIN_TAGS,
                             "recommended": module.RECOMMENDED_GENERAL_TAGS,
                             # The tag box (space_tag_box in the template) for space formats.
                             "tag_format": module.TAG_FORMAT,
                             # Kind prefixes for copying tags between boxes (static/app.js).
                             "kind_read": getattr(module, "KIND_READ", {}),
                             "kind_write": getattr(module, "KIND_WRITE", {}),
                             "autotag_kind": getattr(module, "AUTOTAG_KIND", ""),
                             # Copying tags only between boxes of the same style ("" = none).
                             "tag_style": getattr(module, "TAG_STYLE", ""),
                             "placeholder": getattr(module, "TAG_PLACEHOLDER", ""),
                             "tag_help": getattr(module, "TAG_HELP", ""),
                             "ratings": getattr(module, "RATING_CHOICES", ()),
                             "rating_help": getattr(module, "RATING_HELP", ""),
                             "site_help": [d for d in dests if d.tag_help],
                             "destinations": [_dest_view(d) for d in dests]})
    return render_template(
        "index.html",
        families=families,
        csrf_token=CSRF_TOKEN,
        max_upload_mb=MAX_UPLOAD_MB,
        max_sources=MAX_SOURCES,
        suggest_tags=SETTINGS.suggestions_enabled,
        suggest_colors=SETTINGS.suggestions_colors,
        highlight_tags=SETTINGS.highlight_tags,
        rating_tags=philomena.RATING_TAG_LIST,
        rating_groups=philomena.RATING_GROUPS,
        rating_css=philomena.RATING_CSS,
        rating_definitions=philomena.RATING_DEFINITIONS,
        file_type_help=file_type_help(),
        max_description_bytes=MAX_DESCRIPTION_BYTES,
        store_available=credentials.available(),
    )


# ---------------------------------------------------------------------------- form handling
class FormErrors(list):
    """Error messages, plus the page sections they belong to (so the page can highlight them).

    Sections: "image" (file, sources, description), "sites", a family id such as "e621ng",
    or "dest:<id>" for one site's card.
    """

    def __init__(self):
        super().__init__()
        self.sections: list[str] = []

    def add(self, section: str, *messages: str) -> None:
        if messages:
            self.extend(messages)
            if section not in self.sections:
                self.sections.append(section)


def error_response(errors):
    return jsonify(errors=list(errors), error_sections=getattr(errors, "sections", [])), 400


def parse_form(form, files) -> tuple[dict | None, list[str]]:
    """Validate the submission. Returns (job, errors); every problem is reported at once."""
    errors = FormErrors()
    file = _parse_file(files, errors)
    selected = _parse_destinations(form, errors)
    metadata = {"sources": _parse_sources(form, errors),
                "description": _parse_description(form, errors)}

    # Each engine reads its own tag box and rating (the adapter's parse_metadata).
    for family, module in FAMILY_MODULES.items():
        names = [d.name for d in selected if d.family == family]
        if names:
            metadata[family], family_errors = module.parse_metadata(form, "/".join(names))
            errors.add(family, *family_errors)

    extras = {dest.id: _parse_extras(form, dest, errors) for dest in selected}

    if errors:
        return None, errors
    return {"file": file, "destinations": selected, "metadata": metadata,
            "extras": extras}, []


def _parse_file(files, errors: FormErrors) -> UploadFile | None:
    upload = files.get("file")
    if upload is None or not upload.filename:
        errors.add("image", "Choose an image file.")
        return None
    data = upload.read()
    if not data:
        errors.add("image", "The selected file is empty.")
        return None
    return UploadFile(data=data, filename=upload.filename, content_type=upload.mimetype or None)


def _parse_destinations(form, errors: FormErrors) -> list:
    selected_ids = form.getlist("dest")
    selected = [d for d in DESTINATIONS if d.id in selected_ids]
    if not selected:
        errors.add("sites", "Select at least one site.")
    return selected


def _parse_sources(form, errors: FormErrors) -> list[str]:
    """One field per source box (a value with several lines is split too); exact duplicates
    are sent once."""
    sources = list(dict.fromkeys(
        line.strip() for value in form.getlist("sources")
        for line in value.splitlines() if line.strip()))
    if len(sources) > MAX_SOURCES:
        errors.add("image", f"Enter at most {MAX_SOURCES} sources.")
    for src in sources:
        if not _URL_RE.match(src):
            errors.add("image", f"Source is not a http(s) URL: {src[:100]}")
    return sources


def _parse_description(form, errors: FormErrors) -> str:
    # Browsers send text areas with Windows line endings; every site gets plain new lines.
    description = form.get("description", "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if len(description.encode("utf-8")) > MAX_DESCRIPTION_BYTES:
        errors.add("image", f"The description is too long (limit about {MAX_DESCRIPTION_BYTES:,} characters; "
                   "emoji and accented letters count as 2 to 4).")
    return description


def _parse_extras(form, dest, errors: FormErrors) -> dict:
    """One site's credentials, parent ID and anonymous choice."""
    creds, cred_errors = parse_credentials(form, dest)
    errors.add(f"dest:{dest.id}", *cred_errors)
    parent_id = None
    if dest.supports_parent:
        raw = form.get(f"{dest.id}_parent_id", "").strip()
        if raw:
            if _INT_RE.match(raw) and int(raw) > 0:
                parent_id = int(raw)
            else:
                errors.add(f"dest:{dest.id}", f"{dest.name}: Parent Post ID must be a whole number.")
    anonymous = dest.supports_anonymous and form.get(f"{dest.id}_anonymous") == "1"
    return {**creds, "parent_id": parent_id, "anonymous": anonymous}


def typed_credentials(form, dest) -> tuple[dict, list[str]]:
    """The username and API key (or password) typed on the card."""
    username = form.get(f"{dest.id}_username", "").strip()
    raw = form.get(f"{dest.id}_api_key", "")
    # Keys never contain spaces, so stray ones are trimmed; a password is kept exactly.
    api_key = raw if dest.uses_password else raw.strip()
    errors = []
    if dest.needs_username and not username:
        errors.append(f"{dest.name}: enter your username.")
    if not raw.strip():
        errors.append(f"{dest.name}: enter your {dest.secret_name}.")
    return {"username": username, "api_key": api_key}, errors


def parse_credentials(form, dest) -> tuple[dict, list[str]]:
    """A typed API key wins (used for this request only); otherwise the saved login."""
    if not form.get(f"{dest.id}_api_key", "").strip() and credentials.available():
        try:
            saved = credentials.load(dest)
        except credentials.StoreError as exc:
            return {"username": "", "api_key": ""}, [
                f"{dest.name}: {exc} Type the {dest.secret_name} instead."]
        if saved:
            return saved, []
    return typed_credentials(form, dest)


def _run_per_destination(job, action: str) -> list[dict]:
    """Call one hook per selected destination; one failure never stops the others."""
    out = []
    for dest in job["destinations"]:
        extras = job["extras"][dest.id]
        hook = getattr(dest, action)
        started = time.monotonic()
        try:
            out.append(hook(dest, job["file"], job["metadata"], extras))
        except Exception as exc:  # noqa: BLE001  one site's bug must not stop the others
            message = redact(f"{type(exc).__name__}: {exc}",
                             extras.get("api_key"), extras.get("username"))
            out.append(make_result(dest, "failure", "Unexpected error: " + message))
        if action == "upload":  # how long each site took, to compare sites (never the key)
            log.info("Upload to %s: %s (%.1f s)", dest.name, out[-1].get("status"),
                     time.monotonic() - started)
    return out


@app.post("/upload")
def upload():
    job, errors = parse_form(request.form, request.files)
    if errors:
        return error_response(errors)
    return jsonify(results=_run_per_destination(job, "upload"))


@app.post("/preview")
def preview():
    """Validate and show what would be sent to each site. Nothing is sent anywhere."""
    job, errors = parse_form(request.form, request.files)
    if errors:
        return error_response(errors)
    return jsonify(previews=_run_per_destination(job, "preview"))


def _form_dest():
    return next((d for d in DESTINATIONS if d.id == request.form.get("dest")), None)


def _run_check(dest, creds) -> dict:
    try:
        result = dest.check_login(dest, creds)
    except Exception as exc:  # noqa: BLE001  shown as that site's result, never a crash
        result = make_result(dest, "failure", "Unexpected error: " + redact(
            f"{type(exc).__name__}: {exc}", creds["api_key"], creds["username"]))
    log.info("Login check for %s: %s", dest.name, result.get("status"))
    return result


@app.post("/check-login")
def check_login():
    """One read-only request to a single site to confirm its credentials (typed or saved)."""
    dest = _form_dest()
    if dest is None:
        return jsonify(errors=["Unknown site."]), 400
    creds, errors = parse_credentials(request.form, dest)
    if errors:
        return jsonify(errors=errors), 400
    return jsonify(result=_run_check(dest, creds))


@app.post("/credentials/save")
def save_login():
    """Check the typed login, and only if it works, save it in the OS credential store.
    The reply never contains the key."""
    dest = _form_dest()
    if dest is None:
        return jsonify(errors=["Unknown site."]), 400
    if not credentials.available():
        return jsonify(errors=["Saving logins isn't available on this system."]), 400
    creds, errors = typed_credentials(request.form, dest)
    if errors:
        return jsonify(errors=errors), 400
    result = _run_check(dest, creds)
    if result.get("status") != "success":
        return jsonify(saved=False, result=result)
    try:
        credentials.save(dest, creds["username"], creds["api_key"])
    except credentials.StoreError as exc:
        return jsonify(errors=[str(exc)]), 500
    log.info("Login saved for %s", dest.name)
    return jsonify(saved=True, username=creds["username"], result=make_result(
        dest, "success", "Login works and is saved in your computer's secure credential storage.",
        on_site=False))


@app.post("/credentials/forget")
def forget_login():
    dest = _form_dest()
    if dest is None:
        return jsonify(errors=["Unknown site."]), 400
    try:
        credentials.forget(dest)
    except credentials.StoreError as exc:
        return jsonify(errors=[str(exc)]), 500
    log.info("Login forgotten for %s", dest.name)
    return jsonify(saved=False)


# ---------------------------------------------------------------------------- Auto-Tag
# Read from settings.toml when the app starts (__main__); the defaults otherwise (tests).
SETTINGS = tagger_settings.Settings()
_autotag: dict = {}
_autotag_lock = threading.Lock()


def autotag():
    """(engine, downloader), made on first use so the app starts as fast as before. Tests
    replace them by filling _autotag."""
    with _autotag_lock:
        if not _autotag:
            from tagger import engine, runtime, store
            root = tagger_paths.models_dir(SETTINGS.models_folder)
            _autotag["engine"] = engine.Engine(
                SETTINGS, root, runtime=runtime.Runtime(tagger_paths.runtime_dir()))
            _autotag["downloader"] = store.Downloader(APP_USER_AGENT)
        return _autotag["engine"], _autotag["downloader"]


def _autotag_kind():
    eng, _ = autotag()
    kind = request.form.get("kind", "")
    return kind if kind in eng.models else None


@app.get("/autotag/status")
def autotag_status():
    eng, downloader = autotag()
    return jsonify(eng.status(downloader))


@app.post("/autotag/download")
def autotag_download():
    from tagger import store
    eng, downloader = autotag()
    kind = _autotag_kind()
    if kind is None:
        return jsonify(errors=["Unknown model kind."]), 400
    reason = eng.reason(kind)
    if reason:
        return jsonify(errors=[reason]), 409
    if eng.installed(kind):
        return jsonify(errors=["The model is already downloaded."]), 409
    model = eng.model(kind)
    running = downloader.running_kind()
    if running is not None and running != kind:
        return jsonify(errors=[("The other tagger is downloading now. Wait for it to finish, "
                                "then press Auto-Tag again.")]), 409
    if running is None:
        try:
            store.check_space(eng.root, model)
        except store.DownloadError as exc:
            return jsonify(errors=[str(exc)]), 507
        downloader.start(model, eng.root)
    return jsonify(download=downloader.status(kind)), 202


@app.post("/autotag/install")
def autotag_install():
    """Install Auto-Tag's libraries into its own environment (after the page's approval)."""
    from tagger import runtime as runtime_mod
    eng, _ = autotag()
    rt = eng.runtime
    if rt is None:
        return jsonify(errors=["Auto-Tag's libraries can't be installed from here."]), 409
    # The same reasons that grey the button (the computer, a suitable Python, the Visual C++
    # runtime): nothing is installed that couldn't run.
    reason = next((r for r in map(eng.reason, eng.models) if r), "")
    if reason:
        return jsonify(errors=[reason]), 409
    state = rt.state()
    if state == "installing":
        return jsonify(libraries=rt.status()), 202
    if state == "ready":
        return jsonify(errors=["Auto-Tag's libraries are already installed."]), 409
    if eng.busy():
        return jsonify(errors=["Auto-Tag is running. Try again when it has finished."]), 409
    if not rt.python_found():
        return jsonify(errors=[runtime_mod.MSG_NO_PYTHON]), 409
    space = rt.check_space()
    if space:
        return jsonify(errors=[space]), 507
    rt.start(before=eng.stop_between_runs)
    return jsonify(libraries=rt.status()), 202


@app.post("/autotag/install/cancel")
def autotag_install_cancel():
    eng, _ = autotag()
    if eng.runtime is not None:
        eng.runtime.cancel()
    return jsonify(cancelled=True)


@app.post("/autotag/cancel")
def autotag_cancel():
    _, downloader = autotag()
    kind = _autotag_kind()
    if kind is None:
        return jsonify(errors=["Unknown model kind."]), 400
    downloader.cancel(kind)
    return jsonify(cancelled=True)


@app.post("/autotag/tag")
def autotag_tag():
    from tagger.engine import MSG_IMAGE, TagError
    eng, _ = autotag()
    kind = _autotag_kind()
    if kind is None:
        return jsonify(errors=["Unknown model kind."]), 400
    upload = request.files.get("file")
    data = upload.read() if upload is not None else b""
    if not data:
        return jsonify(errors=[MSG_IMAGE]), 400
    try:
        result = eng.tag(kind, data)
    except TagError as exc:
        return jsonify(errors=[str(exc)]), exc.status
    log.info("Auto-Tag (%s): %d tags in %s s", kind, len(result["tags"]), result["seconds"])
    return jsonify(result)


# ---------------------------------------------------------------------------- tag suggestions
SUGGESTER = suggest.Suggester()  # tests replace it


@app.post("/tags/suggest")  # POST behind the form token: other websites can't trigger lookups
def tags_suggest():
    """Suggestions for one tag box: family, its selected sites (site, repeated) and q, the
    word being typed. {"tags": [...]} or {"stale": true}; anything unusable gives no tags.
    Turned off in settings.toml, no site is ever asked (the page doesn't ask either)."""
    if not SETTINGS.suggestions_enabled:
        return jsonify(tags=[])
    family = request.form.get("family", "")
    ids = request.form.getlist("site")
    dests = [d for d in DESTINATIONS if d.id in ids and d.family == family]
    # A leading "-" (removing a tag) isn't part of the name; "*" would be a wildcard search.
    text = request.form.get("q", "").strip().lstrip("-").replace("*", "").strip()
    if (not dests or len(dests) != len(set(ids)) or not 3 <= len(text) <= 64
            or CONTROL_CHARS.search(text)):
        return jsonify(tags=[])
    return jsonify(SUGGESTER.box_suggestions(dests, text, SETTINGS.suggestions_shown))


# ---------------------------------------------------------------------------- update notice
UPDATE_CHECKER = updates.Checker()  # tests replace it


@app.post("/update/status")  # POST: only this page can make the app ask GitHub
def update_status():
    """{"newer": {"version", "url"}} when GitHub has a newer release, else {}. Turned off
    (MBU_CHECK_UPDATES=0), GitHub is never asked."""
    newer = UPDATE_CHECKER.status() if CHECK_UPDATES else None
    return jsonify(newer=newer) if newer else jsonify({})


def port_in_use(host: str = HOST, port: int = PORT) -> bool:
    """True if something already accepts connections on host:port.

    On Windows a second server can bind the same port without an error, and an older copy
    of the app would keep answering. Checking first avoids that confusion.
    """
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex((host, port)) == 0


if __name__ == "__main__":
    import atexit
    import webbrowser

    tagger_settings.ensure_file()  # so there's a file to edit, with every default
    try:
        SETTINGS = tagger_settings.load()
    except tagger_settings.SettingsError as exc:
        sys.exit(str(exc))
    atexit.register(lambda: _autotag and _autotag["engine"].stop())

    def _stop_installs():
        from tagger import runtime as runtime_mod
        runtime_mod.stop_all()
    atexit.register(_stop_installs)

    url = f"http://{HOST}:{PORT}"
    open_browser = os.environ.get("MBU_OPEN_BROWSER") == "1"  # set by start.bat and start.sh
    if port_in_use():
        print(f"Port {PORT} is already in use; MultiBooruUploader (or another program) is "
              f"already running at {url}.\nStop it first (Ctrl+C in its window) to run this "
              "copy, or set MBU_PORT to use another port.")
        if open_browser:
            webbrowser.open(url)
        sys.exit(1)
    print(f"MultiBooruUploader running at {url}  (press Ctrl+C to stop)")
    if open_browser:
        threading.Timer(1.5, webbrowser.open, args=[url]).start()
    # Waitress, not Flask's built-in development server (which isn't meant for handing to
    # users and prints a warning saying so). Still only this computer: HOST is 127.0.0.1.
    from waitress import serve
    serve(app, host=HOST, port=PORT, threads=8, max_request_body_size=(MAX_UPLOAD_MB + 1) * 1024 * 1024)
