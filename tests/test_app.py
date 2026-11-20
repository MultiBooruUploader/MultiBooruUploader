"""Web-layer tests: form, validation, guard, upload flow. Fake destinations; no network."""

import io
import json
import logging
import os
import re
import unittest
from unittest import mock

import app as app_module
import credentials
from platforms import Destination, make_result

# Never touch the real OS credential store from the tests.
credentials.use_store(credentials.MemoryStore())

BASE = "http://127.0.0.1:5000"
KEY_A = "SECRET-KEY-AAAA-1234"
KEY_B = "SECRET-KEY-BBBB-5678"
PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def snapshot(root):
    out = set()
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in (".git", ".venv", "__pycache__")]
        for name in filenames:
            out.add(os.path.join(dirpath, name))
    return out


class FakeAdapter:
    def __init__(self, behaviour="success", url="https://example.test/posts/1"):
        self.behaviour = behaviour
        self.url = url
        self.calls = []

    def __call__(self, dest, file, metadata, extras):
        self.calls.append((dest, file, metadata, extras))
        if self.behaviour == "raise":
            raise RuntimeError(f"boom with key {extras['api_key']}")
        if self.behaviour == "failure":
            return make_result(dest, "failure", "Rejected by fake")
        return make_result(dest, "success", "Uploaded.", self.url)


def fake_preview(dest, file, metadata, extras):
    return {"id": dest.id, "platform": dest.name, "warnings": [],
            "requests": [{"method": "POST", "url": dest.base_url + "/x", "auth": "hidden",
                          "fields": {"tags": "t"}, "file": None, "note": ""}]}


class FakeCheck:
    def __init__(self):
        self.calls = []

    def __call__(self, dest, extras):
        self.calls.append(extras)
        if extras["api_key"] == "raise":
            raise RuntimeError(f"boom {extras['username']}")
        return make_result(dest, "success", "Login OK.", on_site=False)


def fake_dest(id_, family, adapter, needs_username=True, check=None):
    return Destination(id=id_, name=f"Fake {id_}", base_url=f"https://{id_}.test",
                       family=family, needs_username=needs_username,
                       upload=adapter, preview=fake_preview, check_login=check or FakeCheck(),
                       supports_parent=family in ("e621ng", "danbooru"),
                       supports_anonymous=family == "philomena")


def heading(names, note):
    """The markup of a site group's heading: the site names, then the small grey note."""
    return f'{names} <span class="legend-note">{note}</span>'


class AppTestCase(unittest.TestCase):
    def setUp(self):
        self.store = credentials.MemoryStore()
        credentials.use_store(self.store)
        self.client = app_module.app.test_client()
        self.a1 = FakeAdapter()
        self.a2 = FakeAdapter()
        self.a3 = FakeAdapter()
        self.a4 = FakeAdapter()
        self.checker = FakeCheck()
        dests = [fake_dest("one", "e621ng", self.a1, check=self.checker),
                 fake_dest("two", "e621ng", self.a2),
                 fake_dest("four", "danbooru", self.a4),
                 fake_dest("three", "philomena", self.a3, needs_username=False)]
        patcher = mock.patch.object(app_module, "DESTINATIONS", dests)
        patcher.start()
        self.addCleanup(patcher.stop)

    def headers(self, **extra):
        h = {"X-CSRF-Token": app_module.CSRF_TOKEN}
        h.update(extra)
        return h

    def form(self, **overrides):
        data = {
            "file": (io.BytesIO(b"\x89PNG fake image bytes"), "picture.png", "image/png"),
            "dest": ["one", "two"],
            "sources": "https://example.com/a\nhttps://example.com/b",
            "description": "A description.",
            "e621ng_tags": "fox solo smile outside",
            "e621ng_rating": "s",
            "philomena_tags": "safe, anthro, fox",
            "danbooru_tags": "1girl solo smile",
            "danbooru_rating": "g",
            "one_username": "alice", "one_api_key": KEY_A,
            "two_username": "alice", "two_api_key": KEY_B,
            "three_username": "", "three_api_key": KEY_B,
            "four_username": "alice", "four_api_key": KEY_A,
        }
        data.update(overrides)
        return {k: v for k, v in data.items() if v is not None}

    def call(self, path, data, headers=None):
        """A plain form POST (Check login, Save login, Forget) with the page's token."""
        return self.client.post(path, data=data, base_url=BASE,
                                headers=self.headers() if headers is None else headers)

    def post(self, data, headers=None, base_url=BASE, path="/upload"):
        return self.client.post(path, data=data, base_url=base_url,
                                headers=self.headers() if headers is None else headers,
                                content_type="multipart/form-data")


class PythonVersionTests(unittest.TestCase):
    def test_old_python_is_refused_with_a_clear_message(self):
        import runpy
        import sys

        path = os.path.join(PROJECT_DIR, "app.py")
        for old in ((3, 9, 6), (3, 10, 11)):
            class Version(tuple):
                major, minor = old[:2]

            with self.subTest(old=old), \
                    mock.patch.object(sys, "version_info", Version(old)), \
                    self.assertRaises(SystemExit) as cm:
                runpy.run_path(path, run_name="version_check")
            self.assertIn(f"needs Python 3.11 or newer; 3.14 is recommended (this is "
                          f"{old[0]}.{old[1]})", str(cm.exception.code))

    def test_start_scripts_use_the_same_minimum_and_prefer_3_14(self):
        """start.bat and start.sh choose the Python; app.py refuses anything older."""
        def read(name):
            with open(os.path.join(PROJECT_DIR, name), encoding="utf-8") as f:
                return f.read()

        self.assertIn("sys.version_info < (3, 11)", read("app.py"))
        bat, sh = read("start.bat"), read("start.sh")
        for script in (bat, sh):
            self.assertIn("sys.version_info >= (3, 11)", script)
            self.assertIn("3.14 is recommended", script)
        self.assertIn('set "MBU_PYTHONS=3.14 3.13 3.12 3.11"', bat)
        self.assertIn('PYTHONS="python3.14 python3.13 python3.12 python3.11 python3"', sh)
        # An existing environment is checked and explained, never deleted by the scripts: the
        # only folders they ever remove are their own Python download's (I13).
        for script, own in ((bat, ("%MBU_PART%", "%MBU_PYDIR%")), (sh, ("$PIN_PART", "$PIN_DIR"))):
            for line in script.splitlines():
                if "rmdir" in line or "rm -" in line:
                    self.assertNotIn(".venv", line)
                    words = line.replace('"', " ").split()
                    targets = [w for w in words[words.index("rmdir" if "rmdir" in words else "-rf") + 1:]
                               if not w.startswith("/")]
                    self.assertTrue(targets and all(t in own for t in targets), line)

    def test_start_scripts_fetch_python_only_as_pinned(self):
        """With no suitable Python, the scripts offer the pinned one (python-download.txt): they
        ask first, check its SHA-256 before unpacking, and use only HTTPS and the system's own
        tools (design I13)."""
        def read(name):
            with open(os.path.join(PROJECT_DIR, name), encoding="utf-8") as f:
                return f.read()

        bat, sh = read("start.bat"), read("start.sh")
        for script in (bat, sh):
            self.assertIn("python-download.txt", script)
            self.assertIn("--proto \"=https\"" if script is bat else "--proto '=https'", script)
            self.assertNotIn("sudo", script)
        # Asked first; then checked, then unpacked.
        self.assertIn('choice /c YN /n /m "Download Python now? [Y/N] "', bat)
        self.assertIn('printf "Download Python now? [y/N] "', sh)
        self.assertIn("[ -t 0 ] || return 1", sh)  # never without someone to answer
        for script, check, unpack in ((bat, 'certutil.exe" -hashfile', 'tar.exe" -xzf'),
                                      (sh, '[ "$got" = "$PIN_SHA" ] || fetch_failed contents',
                                       'tar -xzf "$archive"')):
            self.assertLess(script.index(check), script.index(unpack))
        # The pinned size caps the download (I15).
        self.assertIn("--max-filesize %MBU_SIZE%", bat)
        self.assertIn('--max-filesize "$PIN_SIZE"', sh)
        self.assertIn('[ "$(wc -c < "$archive" | tr -d \' \')" = "$PIN_SIZE" ]', sh)  # wget too
        # Revocation checks where the network allows them (Windows' curl would fail otherwise).
        self.assertIn('set "MBU_REVOKE=--ssl-revoke-best-effort"', bat)
        # Windows' own curl, certutil and tar, by full path, even without %SystemRoot%.
        self.assertIn('set "MBU_SYS=%MBU_WIN%\\System32"', bat)
        self.assertIn('if not defined MBU_WIN set "MBU_WIN=C:\\Windows"', bat)
        for tool in ("curl.exe", "certutil.exe", "tar.exe"):
            self.assertIn(f'"%MBU_SYS%\\{tool}"', bat)
        # Each start downloads into a folder of its own.
        self.assertIn('.partial-%RANDOM%%RANDOM%"', bat)
        self.assertIn('PIN_PART="$PIN_DIR.partial.$$"', sh)

    def test_start_scripts_use_the_apps_own_folder(self):
        """The scripts keep the downloaded Python in the same per-user folder as the app
        (tagger/paths.py), and say so in the same terms."""
        import shutil
        import subprocess
        import sys
        import tempfile
        from pathlib import PurePosixPath

        from tagger import paths

        def read(name):
            with open(os.path.join(PROJECT_DIR, name), encoding="utf-8") as f:
                return f.read()

        bat, sh = read("start.bat"), read("start.sh")
        self.assertEqual(paths.APP_FOLDER, "MultiBooruUploader")
        self.assertIn('set "MBU_HOME=%LOCALAPPDATA%"', bat)
        self.assertIn('if not defined MBU_HOME set "MBU_HOME=%USERPROFILE%\\AppData\\Local"', bat)
        self.assertIn('\\MultiBooruUploader\\python\\', bat)
        start = sh.index("data_dir() {")
        function = sh[start:sh.index("\n}\n", start) + 3]
        home = "/home/someone"
        cases = [("Darwin", {}), ("Linux", {}), ("Linux", {"XDG_DATA_HOME": "/data/x"}),
                 ("Linux", {"XDG_DATA_HOME": "relative/x"})]
        for system, env in cases:
            expected = paths.data_dir(environ=env, platform="darwin" if system == "Darwin"
                                      else "linux", home=PurePosixPath(home))
            with self.subTest(system=system, env=env):
                if sys.platform == "win32" or not shutil.which("sh"):
                    self.skipTest("needs a POSIX shell")
                with tempfile.TemporaryDirectory() as d:
                    shim = os.path.join(d, "uname")
                    with open(shim, "w") as f:
                        f.write(f"#!/bin/sh\necho {system}\n")
                    os.chmod(shim, 0o755)
                    out = subprocess.run(
                        ["sh", "-c", function + "data_dir"], capture_output=True, text=True,
                        env={"PATH": d + os.pathsep + os.environ["PATH"], "HOME": home, **env},
                        check=True).stdout.strip()
                self.assertEqual(out, str(expected).replace("\\", "/"))
        # The pin has a line for each system the scripts ask for.
        rows = {tuple(line.split()[:2]) for line in read("python-download.txt").splitlines()
                if line.strip() and not line.startswith("#")}
        self.assertEqual(rows, {("windows", "x86_64"), ("windows", "arm64"), ("macos", "arm64"),
                                ("macos", "x86_64"), ("linux", "x86_64"), ("linux", "arm64")})



class ServerStartTests(unittest.TestCase):
    def test_starts_with_waitress_on_this_computer_only(self):
        import runpy
        import socket

        import waitress

        with socket.socket() as sock:  # a port nothing is listening on
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        env = {"MBU_PORT": str(port), "MBU_OPEN_BROWSER": ""}
        # Not the real per-user settings file: the defaults, and nothing written there.
        with mock.patch.dict(os.environ, env), mock.patch.object(waitress, "serve") as serve, \
                mock.patch("tagger.settings.ensure_file") as ensure, \
                mock.patch("tagger.settings.load", return_value=app_module.tagger_settings.Settings()), \
                 mock.patch("builtins.print"):
            runpy.run_path(os.path.join(PROJECT_DIR, "app.py"), run_name="__main__")
        serve.assert_called_once()
        ensure.assert_called_once()
        kwargs = serve.call_args.kwargs
        self.assertEqual((kwargs["host"], kwargs["port"]), ("127.0.0.1", port))
        # Waitress's own limit sits above Flask's, so Flask's friendly "too large" message wins.
        self.assertGreater(kwargs["max_request_body_size"], app_module.app.config["MAX_CONTENT_LENGTH"])


    def test_bad_number_settings_stop_with_a_message(self):
        for raw in ("5000a", "0", "70000", "-1", "²", "1e3"):
            with mock.patch.dict(os.environ, {"MBU_PORT": raw}), \
                    self.assertRaises(SystemExit) as stop:
                app_module.env_number("MBU_PORT", 5000, 1, 65535)
            self.assertIn("MBU_PORT setting must be a whole number from 1 to 65535",
                          str(stop.exception.code), raw)
        for raw, expected in (("", 5000), (" 8080 ", 8080)):
            with mock.patch.dict(os.environ, {"MBU_PORT": raw}):
                self.assertEqual(app_module.env_number("MBU_PORT", 5000, 1, 65535), expected)


class HelpTextTests(unittest.TestCase):
    def test_file_type_help_follows_the_site_data(self):
        help_text = app_module.file_type_help()
        self.assertIn("blep.art & floofgens accept png, apng, jpg, gif (max 20 MB), webp, webm "
                      "and mp4, up to 15,000 px per side.", help_text)
        self.assertIn("BeastForge & Tantabus accept png, jpg, gif, svg and webm.", help_text)
        self.assertIn("Pawbooru accepts png, jpg, gif, webp, webm and mp4.", help_text)
        # Every type a site accepts is named (jpeg is the same as jpg).
        for dest in app_module.platforms.DESTINATIONS:
            sentence = next(s for s in help_text if dest.name in s)
            for file_type in dest.file_types - {"jpeg"}:
                self.assertRegex(sentence, rf"\b{file_type}\b", dest.name)


class PageTests(AppTestCase):
    def test_home_page_loads_with_fields(self):
        resp = self.client.get("/", base_url=BASE)
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        for needle in ['type="file"', 'name="sources"', 'name="description"',
                       'name="e621ng_tags"', 'name="e621ng_rating"', 'name="philomena_tags"',
                       'type="password"', "Post Image", app_module.CSRF_TOKEN,
                       'name="one_parent_id"']:
            self.assertIn(needle, html)
        self.assertIn('name="four_parent_id"', html)
        self.assertNotIn("three_parent_id", html)  # no parent posts on Philomena
        self.assertIn('name="three_anonymous"', html)
        self.assertNotIn("one_anonymous", html)
        self.assertIn('class="secondary check-login" data-dest="one"', html)
        for needle in ['name="danbooru_tags"', 'name="danbooru_rating" value="g"',
                       'id="preview"', 'id="copy-results"', 'id="description_status"']:
            self.assertIn(needle, html)
        self.assertNotIn("No available source", html)  # no longer shown

    def test_page_shows_group_titles_and_convert_buttons(self):
        html = self.client.get("/", base_url=BASE).get_data(as_text=True)
        self.assertIn(heading("Fake one &amp; Fake two", "e621ng tag format"), html)
        self.assertIn(heading("Fake three", "Philomena tag format"), html)
        for fam in ("e621ng", "philomena", "danbooru"):
            self.assertEqual(html.count(f'class="convert" data-from="{fam}"'), 1)  # one per group
        self.assertNotIn("data-to=", html)
        self.assertIn(heading("Fake four", "Danbooru tag format"), html)


class RealSitePageTests(unittest.TestCase):
    """The page as configured with the real five sites (no uploads are made)."""

    def test_site_guides_under_each_tag_box(self):
        html = app_module.app.test_client().get("/", base_url=BASE).get_data(as_text=True)
        self.assertEqual(html.count('class="help site-guides"'), 4)  # one per tag box
        self.assertIn('blep.art:\n          <a href="https://blep.art/help/tags" target="_blank" '
                      'rel="noopener noreferrer">tags ↗</a>', html)
        # One page for both: linked by the site's name.
        self.assertIn('<a href="https://tantabus.ai/pages/tags" target="_blank" '
                      'rel="noopener noreferrer">Tantabus ↗</a>', html)
        # Pawbooru's rating section is unfinished: only its tagging guidelines.
        self.assertIn('Pawbooru:\n          <a href="https://pawbooru.org/wiki/Tagging%20Guidelines" '
                      'target="_blank" rel="noopener noreferrer">tagging guidelines ↗</a>', html)
        self.assertNotIn("Rating guide:", html)

    def test_all_sites_rendered_with_profile(self):
        client = app_module.app.test_client()
        html = client.get("/", base_url=BASE).get_data(as_text=True)
        for name, url, icon in [("blep.art", "https://blep.art", "blep.svg"),
                                ("floofgens", "https://floofgens.net", "floofgens.svg"),
                                ("AIBooru", "https://aibooru.online", "aibooru.png"),
                                ("BeastForge", "https://www.beastforge.org", "beastforge.png"),
                                ("Tantabus", "https://tantabus.ai", "tantabus.svg"),
                                ("Pawbooru", "https://pawbooru.org", "pawbooru.png")]:
            with self.subTest(site=name):
                self.assertIn(f'href="{url}"', html)
                self.assertIn(f"icons/{icon}", html)
                self.assertIn(f"Open {name} in a new tab", html)
        self.assertIn("Furry &amp; Pony", html)
        self.assertIn("Pony Only", html)
        self.assertIn("Anime, Anime Furries &amp; Anime Ponies", html)
        self.assertIn(heading("AIBooru", "Danbooru tag format"), html)
        self.assertIn('class="rating-sens"', html)
        self.assertIn(heading("BeastForge &amp; Tantabus", "Philomena tag format"), html)
        self.assertIn(heading("blep.art &amp; floofgens", "e621ng tag format"), html)
        self.assertIn(heading("Pawbooru", "Shimmie tag format"), html)
        self.assertIn("Furry, Pony &amp; Some Anime", html)
        # Groups in order; AIBooru (the slowest site) stays last.
        order = [html.index(f'data-family="{f}" data-short') for f in
                 ("e621ng", "philomena", "shimmie", "danbooru")]
        self.assertEqual(order, sorted(order))
        self.assertNotIn("shared tags", html)
        for word in (" tick ", " tick the", "Tick at", "unticked,"):  # "select", not "tick"
            self.assertNotIn(word, html)
        # BeastForge & Tantabus: the rating tags as checkboxes in the sites' groups, with the
        # sites' definitions on hover and their guides linked. They have no name: only the
        # tag box is sent.
        for tag in ("safe", "suggestive", "questionable", "explicit", "semi-grimdark",
                    "grimdark", "grotesque"):
            with self.subTest(rating=tag):
                self.assertRegex(html, rf'<input type="checkbox" data-rating-tag="{tag}" '
                                       rf'data-rating-group="\w+" data-family="philomena">')
        self.assertIn('title="Dark to the point of nightmares/PTSD."', html)
        self.assertIn('aria-label="Sexual, one at most"', html)
        self.assertIn('href="https://www.beastforge.org/pages/tags"', html)
        self.assertIn('href="https://tantabus.ai/pages/tags"', html)
        # The introduction and the page description.
        # Iteration 18: the tagline sits on the title line; the check hint in the button row.
        self.assertIn('MultiBooruUploader\n    <span class="tagline">— Upload an image to multiple booru sites at once.</span></h1>', html)
        self.assertRegex(html, r'(?s)<div class="actions">(?:(?!</div>).)*class="help actions-hint">Checks every field on this computer; nothing is sent.')
        self.assertIn('id="preview" class="secondary">Check before posting</button>', html)
        self.assertIn('<p class="steps">Add your image and its details, select the sites to post to and fill in their tags (Auto-Tag can suggest them), then press Post Image.</p>', html)
        self.assertIn('<meta name="description" content="Upload an image to multiple booru sites at once.">', html)
        # Tag numbers come from the adapters; e621ng says 10+ like AIBooru.
        self.assertIn('id="e621ng_tag_status" data-min="4" data-recommended="10"', html)
        self.assertIn('id="danbooru_tag_status" data-min="1" data-recommended="10"', html)
        self.assertIn('id="philomena_tag_status" data-min="3"', html)
        self.assertIn('id="shimmie_tag_status" data-min="1" data-recommended="10"', html)
        self.assertEqual(html.count("space-separated · 10+ general tags expected"), 3)
        self.assertEqual(html.count("This site checks the key through the web address (sent over HTTPS)."), 2)
        self.assertEqual(html.count("Forgotten after each post unless you press Save login."), 6)
        self.assertIn("Leave empty only if the image hasn't been posted online before.", html)
        self.assertEqual(html.count("Check login tests your login without uploading anything."), 6)
        # Pawbooru asks for a password, the others for an API key.
        self.assertIn('<label for="pawbooru_api_key">Password</label>', html)
        self.assertIn('aria-label="Show the Pawbooru password"', html)
        self.assertIn("Pawbooru has no API keys, so this is your account password.", html)
        self.assertIn('<label for="blep_api_key">API key</label>', html)
        self.assertIn("Runs only on this computer. Logins are saved only if you press Save login.", html)
        with mock.patch.object(app_module.credentials, "available", return_value=False):
            plain = client.get("/", base_url=BASE).get_data(as_text=True)
        self.assertIn("Runs only on this computer. Logins are never saved.", plain)
        self.assertIn("AIBooru and Pawbooru only keep the first.", html)
        self.assertNotIn("Credential Manager", html)
        self.assertIn('class="rating-s"', html)
        self.assertIn('id="dropzone"', html)
        self.assertIn("Links like the artist's page", html)  # help text

    def test_data_attributes_are_valid_json(self):
        import json
        import re
        client = app_module.app.test_client()
        html = client.get("/", base_url=BASE).get_data(as_text=True)
        attrs = re.findall(r"data-(?:tag-warnings|file-types|file-limits)='([^']*)'", html)
        self.assertEqual(len(attrs), 18)
        self.assertIn("""data-file-limits='{"max_gif_mb": 20, "max_side_px": 15000}'""", html)
        for raw in attrs:
            json.loads(raw.replace("&#34;", '"').replace("&quot;", '"'))
        self.assertIn("semi-anthro", html)  # BeastForge body-type rule present

    def test_icons_served(self):
        client = app_module.app.test_client()
        for icon in ("blep.svg", "floofgens.svg", "aibooru.png", "beastforge.png",
                     "tantabus.svg", "pawbooru.png"):
            resp = client.get(f"/static/icons/{icon}", base_url=BASE)
            self.assertEqual(resp.status_code, 200, icon)
            resp.close()


class ValidationTests(AppTestCase):
    def assertRejected(self, resp, fragment):
        self.assertEqual(resp.status_code, 400)
        errors = resp.get_json()["errors"]
        self.assertTrue(any(fragment in e for e in errors), errors)
        self.assertEqual(self.a1.calls + self.a2.calls + self.a3.calls + self.a4.calls, [])

    def test_missing_file(self):
        self.assertRejected(self.post(self.form(file=None)), "Choose an image file")

    def test_empty_file(self):
        self.assertRejected(self.post(self.form(file=(io.BytesIO(b""), "x.png"))), "empty")

    def test_no_destination(self):
        self.assertRejected(self.post(self.form(dest=None)), "Select at least one site.")

    def test_missing_api_key(self):
        self.assertRejected(self.post(self.form(one_api_key="")), "Fake one: enter your API key")

    def test_missing_username_when_required(self):
        self.assertRejected(self.post(self.form(one_username="")), "Fake one: enter your username")

    def test_username_optional_for_philomena(self):
        resp = self.post(self.form(dest=["three"], three_username=""))
        self.assertEqual(resp.status_code, 200)

    def test_parent_id_must_be_whole_number(self):
        for bad in ["abc", "1.5", "-3", "0"]:
            with self.subTest(bad=bad):
                self.assertRejected(self.post(self.form(one_parent_id=bad)),
                                    "Parent Post ID must be a whole number")

    def test_parent_id_valid_is_passed_per_destination(self):
        resp = self.post(self.form(one_parent_id="12345"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(self.a1.calls[0][3]["parent_id"], 12345)
        self.assertIsNone(self.a2.calls[0][3]["parent_id"])

    def test_rating_required_for_e621ng(self):
        self.assertRejected(self.post(self.form(e621ng_rating=None)), "Choose a rating")
        self.assertRejected(self.post(self.form(e621ng_rating="x")), "Choose a rating")

    def test_e621ng_minimum_tags(self):
        self.assertRejected(self.post(self.form(e621ng_tags="fox solo fox")), "at least 4")

    def test_philomena_tag_rules(self):
        self.assertRejected(self.post(self.form(dest=["three"], philomena_tags="safe, fox")),
                            "at least 3")
        self.assertRejected(self.post(self.form(dest=["three"],
                                                philomena_tags="anthro, fox, solo")),
                            "rating tag is required")

    def test_e621ng_fields_not_required_when_only_philomena_selected(self):
        resp = self.post(self.form(dest=["three"], e621ng_tags="", e621ng_rating=None))
        self.assertEqual(resp.status_code, 200)

    def test_danbooru_rating_and_tags(self):
        self.assertRejected(self.post(self.form(dest=["four"], danbooru_rating=None)),
                            "General, Sensitive, Questionable or Explicit")
        self.assertRejected(self.post(self.form(dest=["four"], danbooru_rating="x")),
                            "Choose a rating")
        self.assertRejected(self.post(self.form(dest=["four"], danbooru_tags=" ")),
                            "at least one tag")

    def test_danbooru_metadata_and_parent(self):
        resp = self.post(self.form(dest=["four"], four_parent_id="77", e621ng_tags="",
                                   e621ng_rating=None))
        self.assertEqual(resp.status_code, 200, resp.get_json())
        _dest, _file, metadata, extras = self.a4.calls[0]
        self.assertEqual(metadata["danbooru"], {"tags": "1girl solo smile", "rating": "g"})
        self.assertNotIn("e621ng", metadata)
        self.assertEqual(extras["parent_id"], 77)

    def test_anonymous_only_for_supporting_sites(self):
        resp = self.post(self.form(dest=["one", "three"], three_anonymous="1",
                                   one_anonymous="1"))
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(self.a3.calls[0][3]["anonymous"])
        self.assertFalse(self.a1.calls[0][3]["anonymous"])
        self.post(self.form(dest=["three"]))
        self.assertFalse(self.a3.calls[1][3]["anonymous"])

    def test_description_byte_limit(self):
        limit = app_module.MAX_DESCRIPTION_BYTES
        two_byte_char = "\u00e9"
        self.assertRejected(self.post(self.form(description=two_byte_char * (limit // 2 + 1))),
                            "description is too long")
        resp = self.post(self.form(description="a" * limit))
        self.assertEqual(resp.status_code, 200)

    def test_sources_must_be_urls(self):
        self.assertRejected(self.post(self.form(sources="not a url")), "not a http(s) URL")

    def test_too_many_sources(self):
        many = "\n".join(f"https://example.com/{i}" for i in range(11))
        self.assertRejected(self.post(self.form(sources=many)), "at most 10 sources")

    def test_all_errors_reported_together(self):
        resp = self.post(self.form(file=None, one_api_key="", e621ng_rating=None))
        self.assertEqual(resp.status_code, 400)
        self.assertGreaterEqual(len(resp.get_json()["errors"]), 3)

    def test_oversized_request(self):
        old = app_module.app.config["MAX_CONTENT_LENGTH"]
        app_module.app.config["MAX_CONTENT_LENGTH"] = 1024
        try:
            big = (io.BytesIO(b"x" * 4096), "big.png", "image/png")
            resp = self.post(self.form(file=big))
        finally:
            app_module.app.config["MAX_CONTENT_LENGTH"] = old
        self.assertEqual(resp.status_code, 413)
        self.assertIn("too large", resp.get_json()["errors"][0])


class GuardTests(AppTestCase):
    def test_missing_csrf_token(self):
        resp = self.post(self.form(), headers={})
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(self.a1.calls, [])

    def test_wrong_csrf_token(self):
        resp = self.post(self.form(), headers={"X-CSRF-Token": "nope"})
        self.assertEqual(resp.status_code, 403)

    def test_foreign_host_refused(self):
        resp = self.client.get("/", base_url="http://evil.example:5000")
        self.assertEqual(resp.status_code, 403)
        self.assertNotIn(app_module.CSRF_TOKEN, resp.get_data(as_text=True))

    def test_cross_origin_refused(self):
        resp = self.post(self.form(), headers=self.headers(Origin="https://evil.example"))
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(self.a1.calls, [])

    def test_same_origin_allowed(self):
        resp = self.post(self.form(), headers=self.headers(Origin=BASE))
        self.assertEqual(resp.status_code, 200)

    def test_localhost_name_allowed(self):
        resp = self.client.get("/", base_url="http://localhost:5000")
        self.assertEqual(resp.status_code, 200)

    def test_security_headers(self):
        # The page, its files, a JSON answer and a refusal all carry them.
        answers = [self.client.get("/", base_url=BASE), self.client.get("/static/app.js", base_url=BASE),
                   self.post(self.form()), self.post(self.form(), headers={})]
        for resp in answers:
            with self.subTest(status=resp.status_code, type=resp.mimetype):
                csp = resp.headers["Content-Security-Policy"]
                self.assertIn("frame-ancestors 'none'", csp)
                self.assertIn("script-src 'self'", csp)
                self.assertNotIn("unsafe", csp)
                self.assertEqual(resp.headers["X-Frame-Options"], "DENY")
                self.assertEqual(resp.headers["X-Content-Type-Options"], "nosniff")
                self.assertEqual(resp.headers["Referrer-Policy"], "no-referrer")

    def test_page_has_no_inline_script(self):
        # script-src 'self' blocks inline scripts and on…= handlers: the page must have none.
        html = self.client.get("/", base_url=BASE).get_data(as_text=True)
        for tag in re.findall(r"<script\b[^>]*>", html):
            self.assertIn(" src=", tag)
        self.assertNotRegex(html, r"<[^>]+\son[a-z]+\s*=")
        self.assertNotIn("javascript:", html)


class UploadTimingTests(AppTestCase):
    def test_each_site_logs_its_time_and_never_the_key(self):
        self.a2.behaviour = "raise"
        clock = mock.Mock()
        clock.monotonic.side_effect = [10.0, 22.34, 30.0, 31.0]  # start/end, per site
        with mock.patch.object(app_module, "time", clock), \
                self.assertLogs("mbu", "INFO") as logs:
            self.assertEqual(self.post(self.form()).status_code, 200)
        self.assertEqual(logs.output, ["INFO:mbu:Upload to Fake one: success (12.3 s)",
                                       "INFO:mbu:Upload to Fake two: failure (1.0 s)"])
        self.assertNotIn(KEY_A, "\n".join(logs.output))
        self.assertNotIn(KEY_B, "\n".join(logs.output))


class FlowTests(AppTestCase):
    def test_metadata_and_file_passed_to_adapters(self):
        resp = self.post(self.form())
        self.assertEqual(resp.status_code, 200)
        _dest, file, metadata, extras = self.a1.calls[0]
        self.assertEqual(file.filename, "picture.png")
        self.assertEqual(file.content_type, "image/png")
        self.assertEqual(file.data, b"\x89PNG fake image bytes")
        self.assertEqual(metadata["sources"], ["https://example.com/a", "https://example.com/b"])
        self.assertEqual(metadata["e621ng"], {"tags": "fox solo smile outside", "rating": "s"})
        self.assertEqual(extras["api_key"], KEY_A)
        self.assertEqual(self.a3.calls, [])  # not selected

    def test_failure_does_not_stop_later_destinations(self):
        self.a1.behaviour = "failure"
        resp = self.post(self.form(dest=["one", "two", "three"]))
        results = resp.get_json()["results"]
        self.assertEqual([r["status"] for r in results], ["failure", "success", "success"])
        self.assertEqual(len(self.a2.calls), 1)
        self.assertEqual(len(self.a3.calls), 1)

    def test_exception_does_not_stop_later_destinations_and_is_redacted(self):
        self.a1.behaviour = "raise"
        resp = self.post(self.form())
        results = resp.get_json()["results"]
        self.assertEqual(results[0]["status"], "failure")
        self.assertIn("RuntimeError", results[0]["message"])
        self.assertNotIn(KEY_A, results[0]["message"])
        self.assertEqual(results[1]["status"], "success")

    def test_success_result_includes_url(self):
        self.a1.url = "https://one.test/posts/99"
        resp = self.post(self.form(dest=["one"]))
        result = resp.get_json()["results"][0]
        self.assertEqual(result["id"], "one")
        self.assertTrue(result["on_site"])
        self.assertEqual(result["platform"], "Fake one")
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["url"], "https://one.test/posts/99")

    def test_secrets_not_in_response_or_logs(self):
        self.a1.behaviour = "raise"
        with self.assertLogs(level="DEBUG") as captured:
            logging.getLogger("mbu").info("marker")  # make sure something is captured
            resp = self.post(self.form(dest=["one", "two", "three"]))
        body = resp.get_data(as_text=True)
        logs = "\n".join(captured.output)
        for secret in (KEY_A, KEY_B):
            self.assertNotIn(secret, body)
            self.assertNotIn(secret, logs)

    def test_validation_error_response_has_no_secrets(self):
        resp = self.post(self.form(one_parent_id="bad"))
        body = resp.get_data(as_text=True)
        self.assertNotIn(KEY_A, body)
        self.assertNotIn(KEY_B, body)

    def test_no_files_written(self):
        before = snapshot(PROJECT_DIR)
        self.post(self.form(dest=["one", "two", "three"]))
        after = snapshot(PROJECT_DIR)
        self.assertEqual(after - before, set())


class PortCheckTests(unittest.TestCase):
    def test_port_in_use_detects_listener(self):
        import socket
        with socket.socket() as server:
            server.bind(("127.0.0.1", 0))
            server.listen(1)
            port = server.getsockname()[1]
            self.assertTrue(app_module.port_in_use("127.0.0.1", port))
        self.assertFalse(app_module.port_in_use("127.0.0.1", port))


if __name__ == "__main__":
    unittest.main()


class PreviewTests(AppTestCase):
    def test_preview_sends_nothing_and_returns_requests(self):
        resp = self.post(self.form(dest=["one", "three"]), path="/preview")
        self.assertEqual(resp.status_code, 200)
        previews = resp.get_json()["previews"]
        self.assertEqual([p["id"] for p in previews], ["one", "three"])
        self.assertEqual(self.a1.calls + self.a3.calls, [])
        self.assertNotIn(KEY_A, resp.get_data(as_text=True))

    def test_preview_validates_like_upload(self):
        resp = self.post(self.form(e621ng_rating=None), path="/preview")
        self.assertEqual(resp.status_code, 400)
        self.assertTrue(any("Choose a rating" in e for e in resp.get_json()["errors"]))

    def test_preview_needs_csrf(self):
        resp = self.post(self.form(), headers={}, path="/preview")
        self.assertEqual(resp.status_code, 403)


class CheckLoginTests(AppTestCase):
    def test_check_calls_only_that_site(self):
        resp = self.call("/check-login", {"dest": "one", "one_username": "alice", "one_api_key": KEY_A})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json()["result"]["status"], "success")
        self.assertFalse(resp.get_json()["result"]["on_site"])
        self.assertEqual(self.checker.calls, [{"username": "alice", "api_key": KEY_A}])
        self.assertEqual(self.a1.calls, [])

    def test_check_requires_credentials(self):
        resp = self.call("/check-login", {"dest": "one", "one_username": "", "one_api_key": ""})
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(len(resp.get_json()["errors"]), 2)
        self.assertEqual(self.checker.calls, [])

    def test_unknown_or_unsupported_site(self):
        resp = self.call("/check-login", {"dest": "nope", "nope_username": "a", "nope_api_key": KEY_A})
        self.assertEqual(resp.status_code, 400)

    def test_check_exception_is_redacted(self):
        resp = self.call("/check-login", {"dest": "one", "one_username": "alice", "one_api_key": "raise"})
        msg = resp.get_json()["result"]["message"]
        self.assertIn("RuntimeError", msg)
        self.assertNotIn("alice", msg)

    def test_check_needs_csrf(self):
        resp = self.call("/check-login", {"dest": "one", "one_username": "a", "one_api_key": KEY_A},
                          headers={})
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(self.checker.calls, [])


class SavedLoginTests(AppTestCase):
    """Phase C: logins saved in the OS credential store (here an in-memory stand-in)."""

    def save_one(self, username="alice", key=KEY_B):
        dest = next(d for d in app_module.DESTINATIONS if d.id == "one")
        credentials.save(dest, username, key)

    def test_save_checks_first_then_saves(self):
        resp = self.call("/credentials/save",
                         {"dest": "one", "one_username": "alice", "one_api_key": KEY_A})
        body = resp.get_json()
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(body["saved"])
        self.assertEqual(body["username"], "alice")
        self.assertEqual(self.checker.calls, [{"username": "alice", "api_key": KEY_A}])
        self.assertNotIn(KEY_A, resp.get_data(as_text=True))  # the key never comes back
        stored = self.store.items[("MultiBooruUploader", "one.test")]
        self.assertEqual(json.loads(stored), {"username": "alice", "api_key": KEY_A})

    def test_failed_check_saves_nothing(self):
        resp = self.call("/credentials/save",
                         {"dest": "one", "one_username": "alice", "one_api_key": "raise"})
        self.assertFalse(resp.get_json()["saved"])
        self.assertEqual(self.store.items, {})

    def test_save_needs_typed_credentials_and_csrf(self):
        resp = self.call("/credentials/save",
                         {"dest": "one", "one_username": "", "one_api_key": ""})
        self.assertEqual(resp.status_code, 400)
        resp = self.call("/credentials/save",
                         {"dest": "one", "one_username": "a", "one_api_key": KEY_A}, headers={})
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(self.store.items, {})

    def test_save_when_no_store_on_this_system(self):
        with mock.patch.object(credentials, "available", return_value=False):
            resp = self.call("/credentials/save",
                             {"dest": "one", "one_username": "a", "one_api_key": KEY_A})
            html = self.client.get("/", base_url=BASE).get_data(as_text=True)
        self.assertEqual(resp.status_code, 400)
        self.assertIn("isn't available", resp.get_json()["errors"][0])
        self.assertNotIn("save-login", html)
        self.assertIn("Saving logins isn't available on this system.", html)

    def test_upload_uses_saved_login_when_no_key_typed(self):
        self.save_one()
        resp = self.post(self.form(dest=["one"], one_username="", one_api_key=""))
        self.assertEqual(resp.status_code, 200, resp.get_json())
        extras = self.a1.calls[0][3]
        self.assertEqual((extras["username"], extras["api_key"]), ("alice", KEY_B))
        self.assertNotIn(KEY_B, resp.get_data(as_text=True))

    def test_typed_key_wins_and_saved_login_is_kept(self):
        self.save_one()
        resp = self.post(self.form(dest=["one"], one_username="bob", one_api_key=KEY_A))
        self.assertEqual(resp.status_code, 200)
        extras = self.a1.calls[0][3]
        self.assertEqual((extras["username"], extras["api_key"]), ("bob", KEY_A))
        self.assertIn(("MultiBooruUploader", "one.test"), self.store.items)

    def test_check_login_uses_saved_login(self):
        self.save_one()
        resp = self.call("/check-login", {"dest": "one", "one_username": "", "one_api_key": ""})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(self.checker.calls, [{"username": "alice", "api_key": KEY_B}])

    def test_forget(self):
        self.save_one()
        for _ in range(2):  # forgetting twice is fine
            resp = self.call("/credentials/forget", {"dest": "one"})
            self.assertEqual(resp.get_json(), {"saved": False})
        self.assertEqual(self.store.items, {})
        resp = self.post(self.form(dest=["one"], one_username="", one_api_key=""))
        self.assertEqual(resp.status_code, 400)

    def test_page_shows_saved_username_never_the_key(self):
        self.save_one()
        html = self.client.get("/", base_url=BASE).get_data(as_text=True)
        self.assertIn('data-saved-login="one">', html)
        self.assertIn("Saved login<span data-saved-name>: alice</span>", html)
        self.assertNotIn(KEY_B, html)
        self.assertIn('data-saved-login="two" hidden', html)
        self.assertIn('class="secondary save-login" data-dest="two">Save login', html)

    def test_store_error_is_reported_without_the_key(self):
        class BrokenStore(credentials.MemoryStore):
            def get_password(self, service, name):
                raise RuntimeError("locked " + KEY_A)
        credentials.use_store(BrokenStore())
        resp = self.post(self.form(dest=["one"], one_username="", one_api_key=""))
        self.assertEqual(resp.status_code, 400)
        text = resp.get_data(as_text=True)
        self.assertIn("couldn't read the login", text)
        self.assertNotIn(KEY_A, text)
        self.assertEqual(self.client.get("/", base_url=BASE).status_code, 200)

    def test_saving_writes_no_files(self):
        before = snapshot(PROJECT_DIR)
        self.call("/credentials/save", {"dest": "one", "one_username": "a", "one_api_key": KEY_A})
        self.assertEqual(snapshot(PROJECT_DIR), before)


class ErrorPathTests(AppTestCase):
    """Rare failures: every answer is short JSON without details or keys."""

    def test_unknown_address_and_method_answer_json(self):
        resp = self.client.get("/nowhere", base_url=BASE)
        self.assertEqual(resp.status_code, 404)
        self.assertTrue(resp.get_json()["errors"])
        resp = self.client.get("/upload", base_url=BASE)
        self.assertEqual(resp.status_code, 405)
        self.assertTrue(resp.get_json()["errors"])

    def test_unexpected_error_hides_the_details(self):
        with mock.patch.object(app_module, "parse_form",
                               side_effect=RuntimeError("detail " + KEY_A)),                 self.assertLogs("mbu", "ERROR") as logs:
            resp = self.post(self.form())
        self.assertEqual(resp.status_code, 500)
        self.assertEqual(resp.get_json(), {"errors": ["Unexpected server error."]})
        self.assertEqual(logs.output, ["ERROR:mbu:Unexpected server error: RuntimeError"])

    def test_save_and_forget_an_unknown_site(self):
        for path in ("/credentials/save", "/credentials/forget"):
            resp = self.call(path, {"dest": "nope"})
            self.assertEqual((resp.status_code, resp.get_json()),
                             (400, {"errors": ["Unknown site."]}), path)

    def test_store_failure_when_saving_or_forgetting(self):
        class BrokenStore(credentials.MemoryStore):
            def set_password(self, service, name, value):
                raise RuntimeError("locked " + value)

            def delete_password(self, service, name):
                raise RuntimeError("locked " + KEY_A)
        credentials.use_store(BrokenStore())
        with self.assertLogs("mbu.credentials", "WARNING"):
            resp = self.call("/credentials/save",
                             {"dest": "one", "one_username": "alice", "one_api_key": KEY_A})
        self.assertEqual(resp.status_code, 500)
        self.assertIn("couldn't save the login", resp.get_data(as_text=True))
        self.assertNotIn(KEY_A, resp.get_data(as_text=True))
        with self.assertLogs("mbu.credentials", "WARNING"):
            resp = self.call("/credentials/forget", {"dest": "one"})
        self.assertEqual(resp.status_code, 500)
        self.assertIn("couldn't remove the login", resp.get_data(as_text=True))
        self.assertNotIn(KEY_A, resp.get_data(as_text=True))


class Iteration4Tests(AppTestCase):
    def test_error_sections_name_the_parts_of_the_page(self):
        resp = self.post(self.form(file=None, one_api_key="", e621ng_rating=None,
                                   dest=["one", "three"], philomena_tags="fox"))
        body = resp.get_json()
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(body["error_sections"], ["image", "e621ng", "philomena", "dest:one"])

    def test_no_site_error_section(self):
        body = self.post(self.form(dest=None)).get_json()
        self.assertIn("sites", body["error_sections"])

    def test_tag_errors_name_only_ticked_sites(self):
        errors = self.post(self.form(dest=["one"], e621ng_tags="a")).get_json()["errors"]
        self.assertTrue(any(e.startswith("Fake one tags:") for e in errors), errors)
        errors = self.post(self.form(dest=["three"], philomena_tags="fox")).get_json()["errors"]
        self.assertTrue(any(e.startswith("Fake three tags:") for e in errors), errors)

    def test_duplicate_sources_sent_once(self):
        resp = self.post(self.form(dest=["one"],
                                   sources="https://a.example/1\nhttps://a.example/1\n\nhttps://b.example/2"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(self.a1.calls[0][2]["sources"],
                         ["https://a.example/1", "https://b.example/2"])

    def test_preview_errors_have_sections(self):
        resp = self.post(self.form(e621ng_rating=None), path="/preview")
        self.assertEqual(resp.get_json()["error_sections"], ["e621ng"])

    def test_page_has_kind_prefixes_and_start_over_at_the_end(self):
        html = self.client.get("/", base_url=BASE).get_data(as_text=True)
        self.assertIn("data-kind-write='{\"artist\": \"creator\"}'", html)
        self.assertIn("data-kind-read=", html)
        self.assertIn("data-required-kinds='[]'", html)
        actions = html[html.index('<div class="actions">'):]
        self.assertLess(actions.index("actions-hint"), actions.index('id="clear"'))
        self.assertLess(actions.index('id="undo-clear"'), actions.index('id="clear"'))

    def test_only_working_buttons_show_the_busy_cursor(self):
        # An unavailable button (Auto-Tag with no image, a full source list) isn't working:
        # the busy cursor is only for aria-busy, set while checking, posting or tagging.
        import re
        with open(os.path.join(os.path.dirname(app_module.__file__), "static", "style.css"),
                  encoding="utf-8") as fh:
            css = fh.read()
        busy_rules = [m.group(1).strip() for m in re.finditer(r"([^{}]+)\{[^}]*cursor:\s*progress", css)]
        self.assertEqual(busy_rules, ['button[aria-busy="true"]'])
        self.assertIn("button:disabled { opacity: 0.6; cursor: not-allowed; }", css)

    def test_theme_is_set_before_the_page_is_drawn(self):
        # theme.js in <head>, before the stylesheet, so a dark page never flashes white.
        html = self.client.get("/", base_url=BASE).get_data(as_text=True)
        head = html[:html.index("</head>")]
        self.assertLess(head.index("theme.js"), head.index("style.css"))
        self.assertIn('id="theme-toggle"', html)
        self.assertIn('role="switch"', html)
        self.assertIn('aria-label="Dark theme"', html)

    def test_dark_theme_sets_every_color(self):
        # A color added to the light theme but not the dark one would stay light in Dark.
        import re
        with open(os.path.join(os.path.dirname(app_module.__file__), "static", "style.css"),
                  encoding="utf-8") as fh:
            css = fh.read()

        def block(opening):
            start = css.index(opening)
            return css[start:css.index("}", start)]

        def names(text):
            return set(re.findall(r"(--[\w-]+):", text))

        light, dark = block(":root {"), block(':root[data-theme="dark"] {')
        self.assertEqual(names(light), names(dark))
        self.assertIn("color-scheme: light", light)
        self.assertIn("color-scheme: dark", dark)

    def test_page_has_new_controls(self):
        html = self.client.get("/", base_url=BASE).get_data(as_text=True)
        for needle in ['rel="icon"', 'id="sources_status"', 'class="secondary small reveal"',
                       'data-section="dest:one"', 'data-section="image"', "paste one (Ctrl+V)",
                       "Links like the artist's page", 'id="add-source"']:
            self.assertIn(needle, html)
        self.assertIn('id="submit" disabled', html)  # enabled by the page once a site is ticked
        resp = self.client.get("/static/favicon.svg", base_url=BASE)
        self.assertEqual(resp.status_code, 200)
        resp.close()


class RealSiteOrderTests(unittest.TestCase):
    def test_real_sites_group_order(self):
        html = app_module.app.test_client().get("/", base_url=BASE).get_data(as_text=True)
        positions = [html.index(f'id="dest-{i}"') for i in
                     ("blep", "floofgens", "beastforge", "tantabus", "aibooru")]
        self.assertEqual(positions, sorted(positions))


class SourceBoxTests(AppTestCase):
    """Iteration 7: one source per box, every box named "sources"."""

    assertRejected = ValidationTests.assertRejected

    def test_one_field_per_box(self):
        resp = self.post(self.form(dest=["one"],
                                   sources=["https://a.example/1", "", " https://b.example/2 "]))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(self.a1.calls[0][2]["sources"],
                         ["https://a.example/1", "https://b.example/2"])

    def test_duplicates_across_boxes_sent_once(self):
        self.post(self.form(dest=["one"], sources=["https://a.example/1", "https://a.example/1"]))
        self.assertEqual(self.a1.calls[0][2]["sources"], ["https://a.example/1"])

    def test_limit_counts_all_boxes(self):
        many = [f"https://a.example/{i}" for i in range(11)]
        self.assertRejected(self.post(self.form(sources=many)), "at most 10 sources")

    def test_bad_box_rejected(self):
        self.assertRejected(self.post(self.form(sources=["https://a.example/1", "nope"])),
                            "not a http(s) URL")

    def test_page_has_one_source_box(self):
        html = self.client.get("/", base_url=BASE).get_data(as_text=True)
        self.assertEqual(html.count('name="sources"'), 1)
        self.assertIn('data-max="10"', html)
        self.assertNotIn('<textarea id="sources"', html)


class LineEndingTests(AppTestCase):
    def test_description_line_endings_normalized(self):
        self.post(self.form(dest=["one"], description="  a\r\n\r\nb\rc\r\n  "))
        self.assertEqual(self.a1.calls[0][2]["description"], "a\n\nb\nc")



class TagBoxTemplateTests(unittest.TestCase):
    """The space-separated tag boxes come from one template block fed by each adapter."""

    def test_rating_radios_match_each_adapter(self):
        import re

        from platforms import FAMILY_MODULES
        html = app_module.app.test_client().get("/", base_url=BASE).get_data(as_text=True)
        for family, module in FAMILY_MODULES.items():
            with self.subTest(family=family):
                values = set(re.findall(rf'name="{family}_rating" value="([a-z])"', html))
                if module.TAG_FORMAT == "space":
                    self.assertEqual(values, module.RATINGS)
                    self.assertIn(f'id="{family}_tags" name="{family}_tags" rows="4" '
                                  'spellcheck="false" data-tag-format="space"', html)
                    self.assertIn(module.RATING_HELP, html)
                else:
                    self.assertEqual(values, set())
                    self.assertIn('data-tag-format="comma"', html)
        # Every rating radio says where it sits on the shared scale used by "Copy these tags".
        self.assertEqual(html.count('data-shared="'), 3 + 3 + 4)

    def test_tag_styles(self):
        # Tags are copied only between boxes of the same style, and Auto-Tag's tagger follows
        # it: AIBooru's anime tags never mix with the furry sites' (static/app.js).
        from platforms import FAMILY_MODULES
        html = app_module.app.test_client().get("/", base_url=BASE).get_data(as_text=True)
        styles = {family: module.TAG_STYLE for family, module in FAMILY_MODULES.items()}
        self.assertEqual(styles, {"e621ng": "furry", "philomena": "furry", "shimmie": "furry",
                                  "danbooru": "anime"})
        for family, module in FAMILY_MODULES.items():
            with self.subTest(family=family):
                self.assertEqual(module.AUTOTAG_KIND, module.TAG_STYLE)
                self.assertIn(f'data-family="{family}" data-short="', html)
                self.assertRegex(html, rf'data-family="{family}" data-short="[^"]*" '
                                       rf'data-tag-style="{module.TAG_STYLE}"')
        self.assertIn("Copy these tags to the other furry tag boxes →", html)
        self.assertNotIn("Copy these tags to the other tag boxes", html)

class PasswordCredentialTests(unittest.TestCase):
    """Pawbooru asks for an account password (no API keys), kept exactly as typed."""

    def test_password_kept_exactly_and_named_in_errors(self):
        paw = next(d for d in app_module.DESTINATIONS if d.id == "pawbooru")
        creds, errors = app_module.typed_credentials(
            {"pawbooru_username": " alice ", "pawbooru_api_key": " pass word "}, paw)
        self.assertEqual((creds, errors), ({"username": "alice", "api_key": " pass word "}, []))
        _, errors = app_module.typed_credentials(
            {"pawbooru_username": "alice", "pawbooru_api_key": "   "}, paw)
        self.assertEqual(errors, ["Pawbooru: enter your password."])
        blep = next(d for d in app_module.DESTINATIONS if d.id == "blep")
        creds, _ = app_module.typed_credentials(
            {"blep_username": "a", "blep_api_key": " KEY "}, blep)
        self.assertEqual(creds["api_key"], "KEY")
