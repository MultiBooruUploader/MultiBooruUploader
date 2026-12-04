"""Adapter tests: request building and response parsing. requests.post is mocked."""

import unittest
from unittest import mock

import requests

from platforms import DESTINATIONS, UploadFile, danbooru, e621ng, philomena
from platforms.base import (BROWSER_CHECK, BROWSER_CHECK_LOGIN, BROWSER_CHECK_UPLOAD, RATE_LIMITED,
                            browser_check, build_user_agent, login_failed, redact,
                            safe_https_url)

UA = "MultiBooruUploader/1.0.0 (+https://github.com/MultiBooruUploader/MultiBooruUploader;"

BLEP = next(d for d in DESTINATIONS if d.id == "blep")
BEAST = next(d for d in DESTINATIONS if d.id == "beastforge")
TANTA = next(d for d in DESTINATIONS if d.id == "tantabus")
KEY = "SECRET-API-KEY-XYZ"
FILE = UploadFile(data=b"bytes", filename="pic.png", content_type="image/png")


def response(status, text=""):
    r = mock.Mock()
    r.status_code = status
    r.text = text
    return r


def e6_metadata(**kw):
    md = {"sources": ["https://a.example/1", "https://b.example/2"],
          "description": "desc",
          "e621ng": {"tags": "fox,  solo\nsmile outside", "rating": "q"}}
    md.update(kw)
    return md


def pm_metadata(**kw):
    md = {"sources": ["https://a.example/1"], "description": "desc",
          "philomena": {"tags": " safe ,anthro,  red   fox ,, safe"}}
    md.update(kw)
    return md


class SameWordingTests(unittest.TestCase):
    """Every engine words a refused login and a rate limit the same way."""

    def test_login_failed_names_what_the_site_uses(self):
        by_id = {d.id: d for d in DESTINATIONS}
        self.assertEqual(login_failed(by_id["blep"]),
                         "Login failed. Check the username and API key.")
        self.assertEqual(login_failed(by_id["aibooru"]),
                         "Login failed. Check the username and API key.")
        self.assertEqual(login_failed(by_id["beastforge"]), "Login failed. Check the API key.")
        self.assertEqual(login_failed(by_id["pawbooru"]),
                         "Login failed. Check the username and password.")

    def test_rate_limited(self):
        self.assertEqual(e621ng.interpret_response(BLEP, response(429))["message"], RATE_LIMITED)
        self.assertEqual(philomena.interpret_response(BEAST, response(429, "{}"))["message"],
                         RATE_LIMITED)
        r = philomena.interpret_response(BEAST, response(429, '{"error": "Slow down"}'))
        self.assertEqual(r["message"], RATE_LIMITED + " Site said: Slow down")
        aib = next(d for d in DESTINATIONS if d.id == "aibooru")
        r = danbooru._http_failure(aib, response(429), "Upload step", (KEY,), [])
        self.assertEqual(r["message"], "Upload step: " + RATE_LIMITED)


class BaseHelperTests(unittest.TestCase):
    def test_redact(self):
        text = f"GET https://x.test/api?key={KEY}&a=1 failed for {KEY} and user:pw@ https://u:p@h.test/"
        out = redact(text, KEY)
        self.assertNotIn(KEY, out)
        self.assertNotIn("u:p@", out)
        self.assertIn("[redacted]", out)

    def test_timeout_messages(self):
        """A connection timeout (nothing sent) reads differently from a slow answer."""
        from platforms.base import network_error_result
        r = network_error_result(BLEP, requests.ConnectTimeout("x"))
        self.assertEqual(r["message"], "Couldn't connect to the site within 10 seconds.")
        r = network_error_result(BLEP, requests.ReadTimeout("x"))
        self.assertEqual(r["message"], "No response from the site in time. The upload may or "
                                       "may not have gone through; check the site before "
                                       "trying again.")
        r = network_error_result(BLEP, requests.ReadTimeout("x"), may_have_posted=False)
        self.assertEqual(r["message"], "No response from the site in time.")

    def test_redact_truncates(self):
        self.assertLessEqual(len(redact("x" * 5000)), 301)

    def test_user_agent(self):
        self.assertEqual(build_user_agent(BLEP, "alice"),
                         "MultiBooruUploader/1.0.0 (+https://github.com/MultiBooruUploader/"
                         "MultiBooruUploader; by alice on blep.art)")
        self.assertEqual(build_user_agent(BEAST, ""),
                         "MultiBooruUploader/1.0.0 (+https://github.com/MultiBooruUploader/"
                         "MultiBooruUploader; for BeastForge)")
        self.assertEqual(build_user_agent(BLEP, "  alice "), build_user_agent(BLEP, "alice"))

    def test_safe_https_url(self):
        self.assertEqual(safe_https_url("https://blep.art", "/posts/1"), "https://blep.art/posts/1")
        self.assertIsNone(safe_https_url("https://blep.art", "//evil.example/x"))
        self.assertIsNone(safe_https_url("https://blep.art", "javascript:alert(1)"))
        self.assertIsNone(safe_https_url("https://blep.art", "https://evil.example/"))


class DestinationConfigTests(unittest.TestCase):
    def test_six_sites_in_upload_order(self):
        self.assertEqual([d.id for d in DESTINATIONS],
                         ["blep", "floofgens", "beastforge", "tantabus", "pawbooru", "aibooru"])

    def test_every_site_has_preview_and_check(self):
        for d in DESTINATIONS:
            with self.subTest(site=d.id):
                self.assertIsNotNone(d.preview)
                self.assertIsNotNone(d.check_login)

    def test_profiles_complete_and_icons_exist(self):
        import os
        icons = os.path.join(os.path.dirname(os.path.dirname(__file__)), "static", "icons")
        for d in DESTINATIONS:
            with self.subTest(site=d.id):
                self.assertTrue(d.base_url.startswith("https://"))
                self.assertTrue(d.description)
                self.assertTrue(d.file_types)
                self.assertTrue(os.path.isfile(os.path.join(icons, d.icon)), d.icon)

    def test_every_site_links_to_its_api_key_page(self):
        urls = {d.id: d.api_key_url for d in DESTINATIONS}
        self.assertEqual(urls["blep"], "https://blep.art/api_keys")
        self.assertEqual(urls["floofgens"], "https://floofgens.net/api_keys")
        for d in DESTINATIONS:
            with self.subTest(site=d.id):
                self.assertTrue(d.api_key_help)
                if not d.uses_password:
                    self.assertTrue(d.api_key_url.startswith(d.base_url + "/"))
                else:  # Pawbooru: an account password, so there's no key page to link
                    self.assertIsNone(d.api_key_url)

    def test_tag_help(self):
        """Each site's tag help, so a wording change is always deliberate."""
        by_id = {d.id: d.tag_help for d in DESTINATIONS}
        self.assertEqual(by_id["pawbooru"],
                         "Categories are part of the tag: artist:name (every artist), "
                         "character:name, species:fox, copyright:name. Include any contentious "
                         "content. Humans and demi-humans (anything not furry) need the human "
                         "tag.")
        self.assertEqual(by_id["beastforge"],
                         "Needs a body-type tag (anthro, feral, human, humanoid, semi-anthro, "
                         "taur, zero pictured) and creator:name (or creator needed). "
                         "OCs: oc:name (owner).")
        self.assertTrue(by_id["tantabus"].startswith("Pony content only."))
        self.assertTrue(by_id["aibooru"].startswith("Anime style only."))
        self.assertEqual((by_id["blep"], by_id["floofgens"]), ("", ""))
        self.assertNotIn("18+", by_id["pawbooru"])
        # The Danbooru group's line says how its tags differ from the furry sites'.
        self.assertEqual(danbooru.TAG_HELP,
                         "Separate tags with spaces and use underscores inside multi-word tags "
                         "(long_hair). AIBooru uses Danbooru-style tags, unlike the other "
                         "sites: 1girl, 1boy or 2girls instead of female or male, and furry "
                         "instead of anthro.")

    def test_file_limits(self):
        """Size limits live in the site list, not in the page script."""
        limits = {d.id: (d.max_gif_mb, d.max_side_px) for d in DESTINATIONS}
        self.assertEqual(limits["blep"], (20, 15000))
        self.assertEqual(limits["floofgens"], (20, 15000))
        self.assertEqual({v for k, v in limits.items() if k not in ("blep", "floofgens")},
                         {(None, None)})

    def test_descriptions(self):
        by_id = {d.id: d.description for d in DESTINATIONS}
        self.assertEqual(by_id, {"blep": "Furry & Pony", "floofgens": "Furry & Pony",
                                 "aibooru": "Anime, Anime Furries & Anime Ponies",
                                 "beastforge": "Furry & Pony", "tantabus": "Pony Only",
                                 "pawbooru": "Furry, Pony & Some Anime"})

    def test_result_shape(self):
        r = philomena.interpret_response(BEAST, response(200, '{"image":{"id":1}}'))
        self.assertEqual(r["id"], "beastforge")
        self.assertTrue(r["on_site"])
        r = philomena.interpret_response(BEAST, response(401))
        self.assertFalse(r["on_site"])


class E621ngTests(unittest.TestCase):
    def test_tag_normalization_and_count(self):
        self.assertEqual(e621ng.normalize_tags("fox,  solo\nsmile"), "fox solo smile")
        self.assertEqual(e621ng.tag_count("fox Fox solo"), 2)
        self.assertTrue(e621ng.validate_tags("a b c"))
        self.assertEqual(e621ng.validate_tags("a b c d"), [])

    @mock.patch("platforms.e621ng.requests.post")
    def test_request_is_built_as_documented(self, post):
        post.return_value = response(200, '{"success":true,"location":"/posts/42","post_id":42}')
        result = e621ng.upload(BLEP, FILE, e6_metadata(),
                               {"username": "alice", "api_key": KEY, "parent_id": 7})
        args, kwargs = post.call_args
        self.assertEqual(args[0], "https://blep.art/uploads.json")
        self.assertNotIn(KEY, args[0])
        self.assertEqual(kwargs["auth"], ("alice", KEY))
        self.assertEqual(kwargs["data"], {
            "upload[tag_string]": "fox solo smile outside",
            "upload[rating]": "q",
            "upload[source]": "https://a.example/1\nhttps://b.example/2",
            "upload[description]": "desc",
            "upload[parent_id]": "7",
        })
        self.assertEqual(kwargs["files"]["upload[file]"], ("pic.png", b"bytes", "image/png"))
        self.assertEqual(kwargs["headers"]["User-Agent"],
                         UA + " by alice on blep.art)")
        self.assertIn("timeout", kwargs)
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["url"], "https://blep.art/posts/42")

    def test_blank_source_and_no_parent(self):
        data, _ = e621ng.build_form(FILE, e6_metadata(sources=[], description=""),
                                    {"parent_id": None})
        self.assertEqual(data["upload[source]"], "")  # same as the site's "No available source"
        self.assertNotIn("upload[parent_id]", data)
        self.assertNotIn("upload[description]", data)

    def test_processing_location(self):
        r = e621ng.interpret_response(
            BLEP, response(200, '{"success":true,"location":"/uploads/9"}'))
        self.assertEqual(r["status"], "success")
        self.assertIn("processing", r["message"])
        self.assertEqual(r["url"], "https://blep.art/uploads/9")

    def test_duplicate(self):
        r = e621ng.interpret_response(BLEP, response(
            412, '{"success":false,"reason":"duplicate","location":"/posts/5","post_id":5}'))
        self.assertEqual(r["status"], "failure")
        self.assertIn("already", r["message"])
        self.assertEqual(r["url"], "https://blep.art/posts/5")
        self.assertTrue(r["on_site"])  # the page unticks it to prevent reposting

    def test_auth_failure(self):
        r = e621ng.interpret_response(BLEP, response(403, "<html>Forbidden</html>"))
        self.assertEqual(r["status"], "failure")
        self.assertIn("Login failed", r["message"])
        self.assertIn("can expire", r["message"])

    def test_invalid_record_shows_reason(self):
        r = e621ng.interpret_response(BLEP, response(
            422, '{"success":false,"reason":"invalid","message":"Tag string too short"}'))
        self.assertIn("Tag string too short", r["message"])

    def test_throttled_and_busy(self):
        self.assertIn("throttling", e621ng.interpret_response(BLEP, response(421))["message"])
        self.assertIn("busy", e621ng.interpret_response(BLEP, response(503))["message"])

    def test_malformed_json(self):
        r = e621ng.interpret_response(BLEP, response(500, '{"success":true",}'))
        self.assertEqual(r["status"], "failure")
        self.assertIn("HTTP 500", r["message"])

    def test_200_without_location_is_not_claimed_as_success(self):
        r = e621ng.interpret_response(BLEP, response(200, "<html>login page</html>"))
        self.assertEqual(r["status"], "failure")

    def test_error_text_redacted(self):
        r = e621ng.interpret_response(BLEP, response(500, f"oops api_key={KEY}"), KEY, "alice")
        self.assertNotIn(KEY, r["message"])

    @mock.patch("platforms.e621ng.requests.post", side_effect=requests.Timeout("slow"))
    def test_timeout(self, _post):
        r = e621ng.upload(BLEP, FILE, e6_metadata(), {"username": "a", "api_key": KEY})
        self.assertEqual(r["status"], "failure")
        self.assertIn("may or may not", r["message"])

    @mock.patch("platforms.e621ng.requests.post")
    def test_connection_error_redacted(self, post):
        post.side_effect = requests.ConnectionError(f"failed https://alice:{KEY}@blep.art/")
        r = e621ng.upload(BLEP, FILE, e6_metadata(), {"username": "alice", "api_key": KEY})
        self.assertNotIn(KEY, r["message"])


class PhilomenaTests(unittest.TestCase):
    def test_tags(self):
        self.assertEqual(philomena.normalize_tags(" safe ,anthro,  red   fox ,, safe"),
                         "safe, anthro, red fox")
        self.assertTrue(any("at least 3" in e for e in philomena.validate_tags("safe, fox")))
        self.assertTrue(any("rating" in e for e in philomena.validate_tags("a, b, c")))
        self.assertEqual(philomena.validate_tags("Safe, anthro, fox"), [])
        self.assertEqual(philomena.missing_tag_warnings(BEAST, "safe, anthro, fox"), [])
        self.assertTrue(philomena.missing_tag_warnings(BEAST, "safe, fox, solo"))
        # Tantabus has no body-type rule.
        self.assertEqual(philomena.missing_tag_warnings(TANTA, "safe, pony, solo"), [])

    def test_rating_mixes_follow_the_sites_rules(self):
        # Philomena's TagValidator: safe alone; one sexual and one dark rating at most;
        # grotesque goes with either. The upload would be refused otherwise.
        for ok in ("explicit, grimdark, grotesque, fox", "grimdark, fox, solo",
                   "Suggestive, Semi-Grimdark, fox", "grotesque, fox, solo", "safe, fox, solo"):
            with self.subTest(ok=ok):
                self.assertEqual(philomena.validate_tags(ok), [])
        cases = {"safe, explicit, fox": "safe can't go with other ratings",
                 "safe, grotesque, fox": "remove safe or grotesque",
                 "suggestive, explicit, fox": "one sexual rating at most (you have suggestive and explicit)",
                 "semi-grimdark, grimdark, fox": "one dark rating at most"}
        for tags, expected in cases.items():
            with self.subTest(tags=tags):
                errors = philomena.validate_tags(tags, "BeastForge")
                self.assertEqual(len(errors), 1, errors)
                self.assertIn(expected, errors[0])
                self.assertTrue(errors[0].startswith("BeastForge tags: "))

    def test_kind_prefixes_read_back_what_they_write(self):
        # Copying tags between boxes (static/app.js) writes KIND_WRITE's prefix; the same box
        # must read it back as the same kind. Only the four kinds the page converts.
        from platforms import FAMILY_MODULES
        for family, module in FAMILY_MODULES.items():
            with self.subTest(family=family):
                for kind, prefix in module.KIND_WRITE.items():
                    self.assertEqual(module.KIND_READ.get(prefix), kind)
                kinds = set(module.KIND_READ.values()) | set(module.KIND_WRITE)
                self.assertLessEqual(kinds, {"artist", "character", "species", "copyright"})
        self.assertEqual(philomena.KIND_WRITE, {"artist": "creator"})  # never oc:
        self.assertNotIn("commissioner", philomena.KIND_READ)

    def test_tag_help_leaves_enforcement_to_the_sites(self):
        # Broad on purpose: the sites' lists of what must be tagged can change.
        self.assertIn("any contentious content", e621ng.TAG_HELP)
        self.assertNotIn("action", e621ng.TAG_HELP)
        # The label above the box and the counter already say 10+ general tags.
        self.assertNotIn("10 general", e621ng.TAG_HELP)

    def test_artist_and_creator_rules(self):
        """AIBooru requires an artist tag; BeastForge and Tantabus ask for a creator (or
        artist) tag, with creator needed / artist needed for an unknown one."""
        rules = {d.id: [(r.kind, r.label, r.tags, r.prefixed, r.clues) for r in d.required_kinds]
                 for d in DESTINATIONS}
        # prefixed: where the kind is part of the tag's name, a plain artist name doesn't count.
        # clues: Pawbooru's characters warn only when another box has one Pawbooru lacks.
        self.assertEqual(rules, {
            "blep": [], "floofgens": [],
            "aibooru": [("artist", "artist", (), False, False),
                        ("character", "character", ("original",), False, True)],
            "beastforge": [("artist", "creator", ("creator needed",), True, False)],
            "tantabus": [("artist", "creator", ("artist needed",), True, False)],
            "pawbooru": [("artist", "artist", (), True, False),
                         ("character", "character", (), True, True)],
        })
        for d in DESTINATIONS:
            for r in d.required_kinds:
                with self.subTest(site=d.id):
                    self.assertTrue(r.text.startswith("no ") and r.text.endswith("."))
                    self.assertNotIn("ban", r.text)

    def test_site_guides(self):
        """Every site links its own tagging and rating help (checked to exist 2026-11-19)."""
        for d in DESTINATIONS:
            with self.subTest(site=d.id):
                self.assertTrue(d.tag_guide_url.startswith(d.base_url + "/"))
                if d.id == "pawbooru":  # its rating section is unfinished: tagging only
                    self.assertEqual(d.rating_guide_url, "")
                else:
                    self.assertTrue(d.rating_guide_url.startswith(d.base_url + "/"))

    def test_rating_groups_cover_every_rating_tag_once(self):
        tags = [t for _, _, group in philomena.RATING_GROUPS for t in group]
        self.assertEqual(sorted(tags), sorted(philomena.RATING_TAG_LIST))
        self.assertEqual(set(philomena.RATING_DEFINITIONS), set(philomena.RATING_TAG_LIST))

    @mock.patch("platforms.philomena.requests.post")
    def test_request_is_built_from_engine_source(self, post):
        post.return_value = response(200, '{"image":{"id":321,"tags":["safe"]}}')
        result = philomena.upload(BEAST, FILE, pm_metadata(), {"username": "alice", "api_key": KEY})
        args, kwargs = post.call_args
        self.assertEqual(args[0], "https://www.beastforge.org/api/v1/json/images")
        self.assertNotIn(KEY, args[0])  # key is in the body, never the URL
        self.assertNotIn("params", kwargs)
        self.assertNotIn("auth", kwargs)
        self.assertEqual(kwargs["data"], {
            "key": KEY,
            "image[tag_input]": "safe, anthro, red fox",
            "image[description]": "desc",
            "image[anonymous]": "false",
            "image[sources][0][source]": "https://a.example/1",
        })
        self.assertEqual(kwargs["files"]["image[image]"], ("pic.png", b"bytes", "image/png"))
        self.assertEqual(kwargs["headers"]["User-Agent"],
                         UA + " by alice on BeastForge)")
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["url"], "https://www.beastforge.org/images/321")
        self.assertIs(kwargs["allow_redirects"], False)  # the key in the form goes nowhere else

    @mock.patch("platforms.philomena.requests.post")
    def test_redirect_is_not_followed(self, post):
        for status in (301, 302, 307, 308):
            with self.subTest(status=status):
                post.return_value = response(status, "")
                r = philomena.upload(BEAST, FILE, pm_metadata(), {"api_key": KEY})
                self.assertEqual(r["status"], "failure")
                self.assertIn("redirect", r["message"])
                self.assertIn("Check your uploads", r["message"])
                self.assertNotIn(KEY, repr(r))

    def test_no_sources(self):
        data, _ = philomena.build_form(FILE, pm_metadata(sources=[]), KEY)
        self.assertFalse([k for k in data if "source" in k])

    @mock.patch("platforms.philomena.requests.post")
    def test_multiple_sources_sent_without_warning(self, post):
        post.return_value = response(200, '{"image":{"id":1}}')
        md = pm_metadata(sources=["https://a.example/1", "https://b.example/2"])
        r = philomena.upload(BEAST, FILE, md, {"api_key": KEY})
        self.assertFalse(any("source" in w for w in r["warnings"]))
        self.assertNotIn("image[source_url]", post.call_args.kwargs["data"])
        self.assertEqual(post.call_args.kwargs["data"]["image[sources][1][source]"],
                         "https://b.example/2")

    def test_success_without_id(self):
        r = philomena.interpret_response(BEAST, response(200, "{}"))
        self.assertEqual(r["status"], "success")
        self.assertIsNone(r["url"])

    def test_top_level_id(self):
        r = philomena.interpret_response(BEAST, response(200, '{"id": 77}'))
        self.assertEqual(r["url"], "https://www.beastforge.org/images/77")

    def test_validation_errors_flattened(self):
        r = philomena.interpret_response(BEAST, response(
            400, '{"errors":{"tag_input":["must contain at least 3 tags"],'
                 '"image":["can\'t be blank"]}}'))
        self.assertEqual(r["status"], "failure")
        self.assertIn("tag_input: must contain at least 3 tags", r["message"])
        self.assertIn("image: can't be blank", r["message"])

    def test_duplicate(self):
        r = philomena.interpret_response(BEAST, response(
            400, '{"errors":{"image_orig_sha512_hash":["has already been uploaded: it\'s image #55"]}}'))
        self.assertIn("already", r["message"])
        self.assertEqual(r["url"], "https://www.beastforge.org/images/55")

    def test_status_codes(self):
        self.assertIn("API key", philomena.interpret_response(BEAST, response(401))["message"])
        self.assertIn("Not allowed", philomena.interpret_response(BEAST, response(403))["message"])
        r = philomena.interpret_response(BEAST, response(
            429, '{"error":"You may only upload images once every 5 seconds."}'))
        self.assertIn("once every 5 seconds", r["message"])
        self.assertIn("not found", philomena.interpret_response(BEAST, response(404))["message"])

    def test_duplicate_older_philomena_wording(self):
        # Tantabus API docs: image_orig_sha512_hash "has already been taken".
        r = philomena.interpret_response(TANTA, response(
            400, '{"errors":{"image_orig_sha512_hash":["has already been taken"]}}'))
        self.assertIn("already", r["message"])
        self.assertTrue(r["on_site"])
        self.assertIsNone(r["url"])

    @mock.patch("platforms.philomena.requests.post")
    def test_tantabus_uses_its_own_url(self, post):
        post.return_value = response(200, '{"image":{"id":8}}')
        r = philomena.upload(TANTA, FILE, pm_metadata(), {"api_key": KEY})
        self.assertEqual(post.call_args.args[0], "https://tantabus.ai/api/v1/json/images")
        self.assertEqual(r["url"], "https://tantabus.ai/images/8")
        self.assertEqual(r["warnings"], [])  # no body-type rule on Tantabus

    @mock.patch("platforms.philomena.requests.post")
    def test_exception_text_redacted(self, post):
        post.side_effect = requests.ConnectionError(f"https://www.beastforge.org/x?key={KEY}")
        r = philomena.upload(BEAST, FILE, pm_metadata(), {"api_key": KEY})
        self.assertNotIn(KEY, r["message"])


class ParseMetadataTests(unittest.TestCase):
    """Each engine reads its own part of the form."""

    def test_e621ng(self):
        meta, errors = e621ng.parse_metadata({"e621ng_tags": "a b c d", "e621ng_rating": "q"}, "X")
        self.assertEqual((meta, errors), ({"tags": "a b c d", "rating": "q"}, []))
        _meta, errors = e621ng.parse_metadata({"e621ng_tags": "a"}, "blep.art")
        self.assertTrue(errors[0].startswith("Choose a rating") and "blep.art" in errors[0])
        self.assertTrue(errors[1].startswith("blep.art tags:"), errors)

    def test_danbooru(self):
        from platforms import danbooru
        meta, errors = danbooru.parse_metadata({"danbooru_tags": "a", "danbooru_rating": "g"}, "X")
        self.assertEqual((meta, errors), ({"tags": "a", "rating": "g"}, []))
        _meta, errors = danbooru.parse_metadata({"danbooru_rating": "x"}, "AIBooru")
        self.assertEqual(len(errors), 2)

    def test_philomena(self):
        meta, errors = philomena.parse_metadata({"philomena_tags": "safe, a, b"}, "X")
        self.assertEqual((meta, errors), ({"tags": "safe, a, b"}, []))
        _meta, errors = philomena.parse_metadata({}, "Tantabus")
        self.assertTrue(errors and all(e.startswith("Tantabus tags:") for e in errors))


class PreviewNoteTests(unittest.TestCase):
    def test_notes(self):
        from platforms import danbooru
        self.assertEqual(philomena.preview(BEAST, FILE, pm_metadata(), {})["requests"][0]["note"], "")
        aibooru = next(d for d in DESTINATIONS if d.id == "aibooru")
        md = {"sources": [], "description": "", "danbooru": {"tags": "a", "rating": "g"}}
        notes = [r["note"] for r in danbooru.preview(aibooru, FILE, md, {})["requests"]]
        self.assertEqual(notes, ["Step 1: upload the file.",
                                 "Step 2: create the post from the uploaded file."])


if __name__ == "__main__":
    unittest.main()


def challenged(status=403, header=True):
    """Cloudflare's browser check, as Pawbooru sent it on 2026-11-21."""
    r = mock.Mock()
    r.status_code = status
    r.headers = requests.structures.CaseInsensitiveDict(
        {"Server": "cloudflare", **({"CF-Mitigated": "challenge"} if header else {})})
    r.text = ('<!DOCTYPE html><html lang="en-US"><head><title>Just a moment...</title>'
              '<script src="/cdn-cgi/challenge-platform/h/g/orchestrate/chl_page/v1"></script>')
    return r


class BrowserCheckTests(unittest.TestCase):
    """A Cloudflare check isn't a login failure, on any site, and nothing was uploaded."""

    def test_recognised(self):
        self.assertTrue(browser_check(challenged()))
        self.assertTrue(browser_check(challenged(503)))
        self.assertTrue(browser_check(challenged(header=False)))  # the page alone, on a 403
        self.assertFalse(browser_check(challenged(header=False), read_body=False))
        page = challenged(200, header=False)  # a normal page may carry the script
        self.assertFalse(browser_check(page))
        self.assertFalse(browser_check(response(403, "<html>Forbidden</html>")))
        self.assertFalse(browser_check(response(200, "{}")))

    def test_e621ng(self):
        with mock.patch("platforms.e621ng.requests.get", return_value=challenged()):
            r = e621ng.check_login(BLEP, {"username": "alice", "api_key": KEY})
        self.assertEqual((r["status"], r["message"], r["on_site"]),
                         ("failure", BROWSER_CHECK_LOGIN, False))
        r = e621ng.interpret_response(BLEP, challenged())
        self.assertEqual((r["message"], r["on_site"], r["url"]),
                         (BROWSER_CHECK_UPLOAD, False, "https://blep.art/uploads/new"))

    def test_philomena(self):
        with mock.patch("platforms.philomena.requests.get", return_value=challenged()):
            r = philomena.check_login(BEAST, {"api_key": KEY})
        self.assertEqual((r["status"], r["message"]), ("failure", BROWSER_CHECK_LOGIN))
        r = philomena.interpret_response(BEAST, challenged(), KEY, ["a warning"])
        self.assertEqual((r["message"], r["warnings"], r["url"]),
                         (BROWSER_CHECK_UPLOAD, ["a warning"], BEAST.base_url + "/images/new"))

    def test_danbooru(self):
        aib = next(d for d in DESTINATIONS if d.id == "aibooru")
        with mock.patch("platforms.danbooru.requests.get", return_value=challenged()):
            r = danbooru.check_login(aib, {"username": "alice", "api_key": KEY})
        self.assertEqual((r["status"], r["message"]), ("failure", BROWSER_CHECK_LOGIN))
        r = danbooru._http_failure(aib, challenged(), "Upload step", (KEY,), [])
        self.assertEqual((r["message"], r["url"]),
                         ("Upload step: " + BROWSER_CHECK_UPLOAD, aib.base_url + "/uploads/new"))
        # At the post step the file is already up, so "nothing was uploaded" would be wrong.
        r = danbooru._http_failure(aib, challenged(), "Post step", (KEY,), [], "https://x/u/1")
        self.assertEqual((r["message"], r["url"]), ("Post step: " + BROWSER_CHECK, "https://x/u/1"))

    def test_shimmie(self):
        from platforms import shimmie
        paw = next(d for d in DESTINATIONS if d.id == "pawbooru")
        extras = {"username": "alice", "api_key": KEY, "parent_id": None}
        with mock.patch("platforms.shimmie.requests.post", return_value=challenged()):
            r = shimmie.check_login(paw, extras)
            self.assertEqual((r["status"], r["message"]), ("failure", BROWSER_CHECK_LOGIN))
            md = {"sources": [], "description": "", "shimmie": {"tags": "fox", "rating": "s"}}
            r = shimmie.upload(paw, FILE, md, extras)
            self.assertEqual((r["message"], r["on_site"], r["url"]),
                             (BROWSER_CHECK_UPLOAD, False, "https://pawbooru.org/upload"))
        login = response(200, '{"data": {"login": {"user": {"name": "alice"}, "session": "s"}}}')
        with mock.patch("platforms.shimmie.requests.post", side_effect=[login, challenged()]), \
                mock.patch("platforms.shimmie.requests.get", return_value=response(200, "[]")):
            r = shimmie.upload(paw, FILE, md, extras)
        self.assertEqual((r["message"], r["on_site"], r["url"]),
                         (BROWSER_CHECK_UPLOAD, False, "https://pawbooru.org/upload"))

    def test_wording(self):
        # The words people see on the check, a way on, and no blame on the login.
        for text in (BROWSER_CHECK_LOGIN, BROWSER_CHECK_UPLOAD):
            self.assertIn('"Verify you are human"', text)
            self.assertIn("isn't a problem with your login", text)
            self.assertIn("in your browser as usual", text)
        self.assertIn("nothing was uploaded", BROWSER_CHECK_UPLOAD)
        self.assertIn("linked below", BROWSER_CHECK_UPLOAD)
