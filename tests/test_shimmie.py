"""Shimmie adapter (Pawbooru) tests. requests.post and requests.get are mocked."""

import hashlib
import json
import unittest
from unittest import mock

import requests

from platforms import DESTINATIONS, UploadFile, shimmie
from platforms.markup import dtext_to_bbcode

PAW = next(d for d in DESTINATIONS if d.id == "pawbooru")
PASSWORD = "correct horse battery"
SESSION = "abc123session456"
FILE = UploadFile(data=b"image-bytes", filename="pic.png", content_type="image/png")
MD5 = hashlib.md5(b"image-bytes", usedforsecurity=False).hexdigest()
EXTRAS = {"username": "alice", "api_key": PASSWORD, "parent_id": None}


def response(status, body=None, text=None):
    r = mock.Mock()
    r.status_code = status
    r.text = text if text is not None else json.dumps(body)
    return r


def login_ok(name="Alice"):
    return response(200, {"data": {"login": {"user": {"name": name}, "session": SESSION,
                                             "error": None}}})


LOGIN_BAD = response(200, {"data": {"login": {"user": {"name": "Anonymous"}, "session": None,
                                              "error": "No user found"}}})


def metadata(**kw):
    md = {"sources": ["https://a.example/1", "https://b.example/2"],
          "description": 'h2. About\n"my page":https://a.example/x',
          "shimmie": {"tags": "species:fox,  anthro\nsolo", "rating": "q"}}
    md.update(kw)
    return md


UPLOADED = response(200, {"results": [{"image_ids": [77]}]})


class ShimmieFormTests(unittest.TestCase):
    def test_parse_metadata(self):
        md, errors = shimmie.parse_metadata({"shimmie_tags": "fox", "shimmie_rating": "e"},
                                            "Pawbooru")
        self.assertEqual((md, errors), ({"tags": "fox", "rating": "e"}, []))
        _, errors = shimmie.parse_metadata({"shimmie_tags": " ", "shimmie_rating": "g"},
                                           "Pawbooru")
        self.assertEqual(errors, ["Choose a rating (Safe, Questionable or Explicit) for Pawbooru.",
                                  "Pawbooru tags: enter at least one tag."])

    def test_upload_form(self):
        form = shimmie.build_upload_form(metadata(), {"parent_id": 12})
        self.assertEqual(form, {
            "tags": "species:fox anthro solo", "rating": "q", "source": "https://a.example/1",
            "description": "[h2]About[/h2]\n[url=https://a.example/x]my page[/url]",
            "parent": "12"})
        form = shimmie.build_upload_form(metadata(sources=[], description=""), {})
        self.assertEqual(form, {"tags": "species:fox anthro solo", "rating": "q"})

    def test_preview_hides_the_password(self):
        preview = shimmie.preview(PAW, FILE, metadata(), EXTRAS)
        text = json.dumps(preview)
        self.assertNotIn(PASSWORD, text)
        self.assertEqual([r["url"] for r in preview["requests"]],
                         ["https://pawbooru.org/graphql", "https://pawbooru.org/post/index.json",
                          "https://pawbooru.org/graphql_upload"])
        self.assertIn("only the first was sent (1 not sent)", preview["warnings"][0])


@mock.patch("platforms.shimmie.requests.get")
@mock.patch("platforms.shimmie.requests.post")
class ShimmieLoginTests(unittest.TestCase):
    def test_check_login_ok(self, post_, get_):
        post_.return_value = login_ok()
        result = shimmie.check_login(PAW, EXTRAS)
        self.assertEqual((result["status"], result["message"]), ("success", "Login OK for Alice."))
        self.assertFalse(result["on_site"])
        call = post_.call_args
        self.assertEqual(call.args[0], "https://pawbooru.org/graphql")
        # The password travels only in the JSON body, never in the address.
        self.assertEqual(call.kwargs["json"]["variables"],
                         {"username": "alice", "password": PASSWORD})
        self.assertNotIn("params", call.kwargs)
        get_.assert_not_called()

    def test_check_login_failed(self, post_, get_):
        post_.return_value = LOGIN_BAD
        result = shimmie.check_login(PAW, EXTRAS)
        self.assertEqual(result["message"], "Login failed. Check the username and password.")

    def test_check_login_unexpected_and_network(self, post_, get_):
        post_.return_value = response(403, text="<html>Cloudflare</html>")
        self.assertIn("unexpected response (HTTP 403)",
                      shimmie.check_login(PAW, EXTRAS)["message"])
        post_.reset_mock()
        post_.side_effect = requests.ConnectionError(f"boom {PASSWORD}")
        with self.assertLogs("mbu.shimmie", "WARNING") as logs:
            message = shimmie.check_login(PAW, EXTRAS)["message"]
        self.assertTrue(message.startswith("Login: could not connect"), message)
        self.assertNotIn("Nothing was uploaded", message)  # Check login never uploads
        self.assertNotIn(PASSWORD, message)
        self.assertEqual(post_.call_count, 2)  # one retry
        self.assertEqual(logs.output, ["WARNING:mbu.shimmie:Pawbooru login: ConnectionError; retrying",
                                       "WARNING:mbu.shimmie:Pawbooru login: ConnectionError"])
        self.assertNotIn(PASSWORD, " ".join(logs.output))

    def test_login_waits_less_and_retries_once(self, post_, get_):
        post_.side_effect = [requests.ConnectTimeout("slow"), login_ok()]
        with self.assertLogs("mbu.shimmie", "WARNING"):
            result = shimmie.check_login(PAW, EXTRAS)
        self.assertEqual(result["status"], "success")
        self.assertEqual(post_.call_args.kwargs["timeout"], (10, 30))

    def test_login_timeout_during_a_post(self, post_, get_):
        post_.side_effect = [requests.ConnectTimeout("slow"), requests.ConnectTimeout("slow")]
        with self.assertLogs("mbu.shimmie", "WARNING"):
            result = shimmie.upload(PAW, FILE, metadata(), EXTRAS)
        self.assertEqual(result["message"], "Login: couldn't connect to the site within 10 "
                                            "seconds. Nothing was uploaded.")
        get_.assert_not_called()
        post_.side_effect = [requests.ReadTimeout("slow"), requests.ReadTimeout("slow")]
        with self.assertLogs("mbu.shimmie", "WARNING"):
            result = shimmie.upload(PAW, FILE, metadata(), EXTRAS)
        self.assertEqual(result["message"], "Login: no response from the site in time. "
                                            "Nothing was uploaded.")

    def test_wrong_password_is_not_retried(self, post_, get_):
        post_.return_value = LOGIN_BAD
        shimmie.check_login(PAW, EXTRAS)
        self.assertEqual(post_.call_count, 1)

    def test_failed_login_uploads_nothing(self, post_, get_):
        post_.return_value = LOGIN_BAD
        result = shimmie.upload(PAW, FILE, metadata(), EXTRAS)
        self.assertEqual(result["status"], "failure")
        self.assertEqual(post_.call_count, 1)  # only the login
        get_.assert_not_called()
        self.assertEqual(len(result["warnings"]), 1)  # the sources warning is kept


@mock.patch("platforms.shimmie.requests.get")
@mock.patch("platforms.shimmie.requests.post")
class ShimmieUploadTests(unittest.TestCase):
    def test_success(self, post_, get_):
        post_.side_effect = [login_ok(), UPLOADED]
        get_.side_effect = [response(200, [])]
        result = shimmie.upload(PAW, FILE, metadata(), {**EXTRAS, "parent_id": 3})
        self.assertEqual((result["status"], result["message"], result["url"]),
                         ("success", "Uploaded.", "https://pawbooru.org/post/view/77"))
        upload_call = post_.call_args_list[1]
        self.assertEqual(upload_call.args[0], "https://pawbooru.org/graphql_upload")
        self.assertEqual(upload_call.kwargs["headers"]["Authorization"], f"Bearer Alice:{SESSION}")
        self.assertIn("data0", upload_call.kwargs["files"])
        self.assertEqual(upload_call.kwargs["data"]["rating"], "q")
        self.assertEqual(upload_call.kwargs["data"]["parent"], "3")
        # Duplicate check by MD5 before the upload, and nothing after it:
        # three requests in all.
        self.assertEqual(get_.call_args.kwargs["params"]["tags"], f"md5:{MD5}")
        self.assertEqual((post_.call_count, get_.call_count), (2, 1))
        self.assertEqual(len(result["warnings"]), 1)  # only the sources warning

    def test_duplicate_found_before_upload(self, post_, get_):
        post_.side_effect = [login_ok()]
        get_.side_effect = [response(200, [{"id": 5}])]
        result = shimmie.upload(PAW, FILE, metadata(), EXTRAS)
        self.assertEqual((result["message"], result["url"], result["on_site"]),
                         ("This image is already on this site.",
                          "https://pawbooru.org/post/view/5", True))
        self.assertEqual(post_.call_count, 1)  # nothing uploaded

    def test_duplicate_reported_by_upload(self, post_, get_):
        post_.side_effect = [login_ok(), response(200, {"results": [
            {"error": ">>9 already has hash 0123abcd"}]})]
        get_.side_effect = [requests.Timeout("slow")]  # lookup failed: upload anyway
        result = shimmie.upload(PAW, FILE, metadata(), EXTRAS)
        self.assertEqual((result["url"], result["on_site"]),
                         ("https://pawbooru.org/post/view/9", True))

    def test_site_refusal_is_scrubbed(self, post_, get_):
        post_.side_effect = [login_ok(), response(200, {"error": f"User cannot create posts {SESSION}"})]
        get_.side_effect = [response(200, [])]
        result = shimmie.upload(PAW, FILE, metadata(), EXTRAS)
        self.assertTrue(result["message"].startswith("The site refused the upload: User cannot"))
        self.assertNotIn(SESSION, result["message"])
        self.assertFalse(result["on_site"])

    def test_unexpected_upload_response(self, post_, get_):
        post_.side_effect = [login_ok(), response(502, text="<html>Bad gateway</html>")]
        get_.side_effect = [response(200, [])]
        result = shimmie.upload(PAW, FILE, metadata(), EXTRAS)
        self.assertIn("Unexpected response (HTTP 502)", result["message"])
        self.assertIn("Check your uploads on the site", result["message"])

    def test_rate_limited(self, post_, get_):
        post_.side_effect = [login_ok(), response(429, text="Too Many Requests")]
        get_.side_effect = [response(200, [])]
        result = shimmie.upload(PAW, FILE, metadata(), EXTRAS)
        self.assertEqual(result["message"], shimmie.RATE_LIMITED)
        self.assertEqual(len(result["warnings"]), 1)  # the sources warning is kept
        post_.side_effect = [response(429, text="Too Many Requests")]
        result = shimmie.check_login(PAW, EXTRAS)
        self.assertTrue(result["message"].startswith("Login: the site is limiting requests"),
                        result["message"])

    def test_upload_timeout(self, post_, get_):
        post_.side_effect = [login_ok(), requests.Timeout("slow")]
        get_.side_effect = [response(200, [])]
        result = shimmie.upload(PAW, FILE, metadata(), EXTRAS)
        self.assertIn("may or may not have gone through", result["message"])


class BBCodeTests(unittest.TestCase):
    def test_inline_tags_pass_through(self):
        text = "[b]b[/b] [i]i[/i] [u]u[/u] [s]s[/s] [spoiler]x[/spoiler] [quote]q[/quote]"
        self.assertEqual(dtext_to_bbcode(text), text)

    def test_links_headings_sections_colour(self):
        self.assertEqual(dtext_to_bbcode('"site":https://a.example/x.'),
                         "[url=https://a.example/x]site[/url].")
        self.assertEqual(dtext_to_bbcode('"site":[https://a.example/x]'),
                         "[url=https://a.example/x]site[/url]")
        self.assertEqual(dtext_to_bbcode("h1. Top\nh6. Small"), "[h1]Top[/h1]\n[h4]Small[/h4]")
        self.assertEqual(dtext_to_bbcode("[section=More]body[/section]"), "[b]More[/b]\nbody")
        self.assertEqual(dtext_to_bbcode("[color=red]red[/color]"), "red")

    def test_code_is_left_alone(self):
        text = '[code]h1. "x":https://a.example[/code]'
        self.assertEqual(dtext_to_bbcode(text), text)
        self.assertEqual(dtext_to_bbcode(""), "")


if __name__ == "__main__":
    unittest.main()
