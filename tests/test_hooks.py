"""Tests for the AIBooru (Danbooru) adapter and every adapter's preview / check_login hooks.

requests.get / requests.post are mocked; nothing is sent anywhere.
"""

import json
import unittest
from unittest import mock

import requests

from platforms import DESTINATIONS, UploadFile, danbooru, e621ng, philomena

BLEP = next(d for d in DESTINATIONS if d.id == "blep")
AIB = next(d for d in DESTINATIONS if d.id == "aibooru")
BEAST = next(d for d in DESTINATIONS if d.id == "beastforge")
KEY = "SECRET-API-KEY-XYZ"
FILE = UploadFile(data=b"bytes", filename="pic.png", content_type="image/png")
EXTRAS = {"username": "alice", "api_key": KEY, "parent_id": None, "anonymous": False}


def response(status, body=None, headers=None, text=None):
    r = mock.Mock()
    r.status_code = status
    r.text = text if text is not None else ("" if body is None else json.dumps(body))
    r.headers = headers or {}
    return r


def db_metadata(**kw):
    md = {"sources": ["https://a.example/1", "https://b.example/2"], "description": "desc",
          "danbooru": {"tags": "1girl,  solo\nsmile", "rating": "s"}}
    md.update(kw)
    return md


def upload_body(upload_status="completed", asset_status="active", post=None, asset_id=55):
    # The shape of upstream Danbooru's reply: upload_media_assets → media_asset → post.
    asset = {"id": asset_id, "status": asset_status, "media_asset": {"id": asset_id}}
    if post is not None:
        asset["media_asset"]["post"] = post
    return {"id": 123, "status": upload_status, "upload_media_assets": [asset]}


def all_text(result):
    return json.dumps(result)


class DanbooruFormTests(unittest.TestCase):
    def test_post_form(self):
        data = danbooru.build_post_form(db_metadata(), dict(EXTRAS, parent_id=7), 55)
        self.assertEqual(data, {
            "upload_media_asset_id": "55",
            "post[tag_string]": "1girl solo smile",
            "post[rating]": "s",
            "post[source]": "https://a.example/1",
            "post[parent_id]": "7",
            "post[artist_commentary][original_description]": "desc",
        })

    def test_post_form_minimal(self):
        data = danbooru.build_post_form(db_metadata(sources=[], description=""), EXTRAS, 1)
        self.assertEqual(data["post[source]"], "")
        self.assertNotIn("post[parent_id]", data)
        self.assertNotIn("post[artist_commentary][original_description]", data)

    def test_tags(self):
        self.assertEqual(danbooru.tag_count("a A b"), 2)
        self.assertTrue(danbooru.validate_tags("  "))
        self.assertEqual(danbooru.validate_tags("solo"), [])


@mock.patch.object(danbooru, "_sleep", lambda _s: None)
class DanbooruUploadTests(unittest.TestCase):
    def run_upload(self, post_side_effect, get_side_effect=None, metadata=None):
        with mock.patch("platforms.danbooru.requests.post", side_effect=post_side_effect) as post, \
                mock.patch("platforms.danbooru.requests.get",
                           side_effect=get_side_effect or []) as get:
            result = danbooru.upload(AIB, FILE, metadata or db_metadata(), EXTRAS)
        return result, post, get

    def test_two_step_success(self):
        result, post, get = self.run_upload([
            response(201, upload_body()),
            response(201, {"id": 4321, "is_pending": True}),
        ])
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["url"], "https://aibooru.online/posts/4321")
        self.assertIn("moderation queue", result["message"])
        self.assertEqual(get.call_count, 0)
        step1, step2 = post.call_args_list
        self.assertEqual(step1.args[0], "https://aibooru.online/uploads.json")
        self.assertIn("upload[files][0]", step1.kwargs["files"])
        self.assertEqual(step1.kwargs["auth"], ("alice", KEY))
        self.assertFalse(step1.kwargs["allow_redirects"])
        self.assertEqual(step2.args[0], "https://aibooru.online/posts.json")
        self.assertEqual(step2.kwargs["data"]["upload_media_asset_id"], "55")
        self.assertFalse(step2.kwargs["allow_redirects"])
        self.assertIn("only the first was sent", result["warnings"][0])
        for call in post.call_args_list:
            self.assertNotIn(KEY, call.args[0])

    def test_polls_while_processing(self):
        result, _post, get = self.run_upload(
            [response(201, upload_body("processing", "processing")),
             response(201, {"id": 1})],
            [response(200, upload_body("processing", "processing")),
             response(200, upload_body())])
        self.assertEqual(result["status"], "success")
        self.assertEqual(get.call_count, 2)
        self.assertEqual(get.call_args.args[0], "https://aibooru.online/uploads/123.json")

    def test_polling_stops_when_the_site_stops_answering(self):
        for poll_answer in (requests.ConnectionError("down"), response(500, {})):
            result, post, get = self.run_upload(
                [response(201, upload_body("processing", "processing"))], [poll_answer])
            self.assertEqual(get.call_count, 1)  # no further polls
            self.assertEqual(post.call_count, 1)  # never created the post
            self.assertIn("still processing", result["message"])
            self.assertEqual(result["url"], "https://aibooru.online/uploads/123")

    def test_network_error_at_step_two_links_to_upload(self):
        result, post, _ = self.run_upload(
            [response(201, upload_body()), requests.Timeout(f"slow {KEY}")])
        self.assertEqual(post.call_count, 2)
        self.assertEqual(result["status"], "failure")
        self.assertIn("may or may not have gone through", result["message"])
        self.assertEqual(result["url"], "https://aibooru.online/uploads/123")
        self.assertNotIn(KEY, all_text(result))

    def test_still_processing_after_deadline_links_to_upload(self):
        with mock.patch.object(danbooru, "POLL_SECONDS", 0):
            result, post, _get = self.run_upload(
                [response(201, upload_body("processing", "processing"))])
        self.assertEqual(result["status"], "failure")
        self.assertEqual(result["url"], "https://aibooru.online/uploads/123")
        self.assertEqual(post.call_count, 1)  # never created the post

    def test_finished_upload_without_a_file_does_not_wait(self):
        body = upload_body()
        body["upload_media_assets"] = []
        result, post, get = self.run_upload([response(201, body)])
        self.assertEqual(get.call_count, 0)  # "completed" is final: no polling
        self.assertEqual(post.call_count, 1)
        self.assertEqual(result["status"], "failure")
        self.assertIn("didn't say which file", result["message"])
        self.assertEqual(result["url"], "https://aibooru.online/uploads/123")

    def test_upload_error(self):
        body = upload_body("error", "failed")
        body["upload_media_assets"][0]["error"] = f"bad file {KEY}"
        result, post, _ = self.run_upload([response(201, body)])
        self.assertEqual(result["status"], "failure")
        self.assertIn("rejected the file", result["message"])
        self.assertNotIn(KEY, all_text(result))
        self.assertEqual(post.call_count, 1)

    def test_existing_post_stops_before_step_two(self):
        result, post, _ = self.run_upload([response(201, upload_body(post={"id": 999}))])
        self.assertEqual(post.call_count, 1)
        self.assertTrue(result["on_site"])
        self.assertEqual(result["url"], "https://aibooru.online/posts/999")
        self.assertNotIn("merged", result["message"])

    def test_post_in_the_wrong_place_is_not_a_duplicate(self):
        body = upload_body()
        body["upload_media_assets"][0]["post"] = {"id": 999}  # not where Danbooru puts it
        result, post, _ = self.run_upload([response(201, body), response(201, {"id": 5})])
        self.assertEqual(post.call_count, 2)
        self.assertEqual(result["status"], "success")

    def test_redirect_at_step_two_is_duplicate(self):
        result, _post, _ = self.run_upload([
            response(201, upload_body()),
            response(302, headers={"Location": "https://aibooru.online/posts/77"}),
        ])
        self.assertEqual(result["status"], "failure")
        self.assertTrue(result["on_site"])
        self.assertIn("merged", result["message"])
        self.assertEqual(result["url"], "https://aibooru.online/posts/77")

    def test_redirect_to_other_site_not_linked(self):
        result, _post, _ = self.run_upload([
            response(201, upload_body()),
            response(302, headers={"Location": "https://evil.example/x"}),
        ])
        self.assertIsNone(result["url"])
        for location, expected in (("/posts/77", "https://aibooru.online/posts/77"),
                                   ("//evil.example/x", None)):
            result, _post, _ = self.run_upload([
                response(201, upload_body()), response(302, headers={"Location": location})])
            self.assertEqual(result["url"], expected, location)

    def test_step_two_failure_links_to_upload(self):
        result, _post, _ = self.run_upload([
            response(201, upload_body()),
            response(422, {"success": False, "message": f"Rating can't be blank {KEY}"}),
        ])
        self.assertEqual(result["status"], "failure")
        self.assertEqual(result["url"], "https://aibooru.online/uploads/123")
        self.assertIn("Rating can't be blank", result["message"])
        self.assertIn("finish the post", result["message"])
        self.assertNotIn(KEY, all_text(result))

    def test_step_one_auth_failure(self):
        result, post, _ = self.run_upload([response(401, {"message": "nope"})])
        self.assertIn("Login failed", result["message"])
        self.assertFalse(result["on_site"])
        self.assertEqual(post.call_count, 1)

    def test_step_one_timeout(self):
        result, _post, _ = self.run_upload(requests.Timeout(f"slow {KEY}"))
        self.assertIn("may or may not", result["message"])
        self.assertNotIn(KEY, all_text(result))

    def test_step_one_unexpected_body(self):
        result, _post, _ = self.run_upload([response(200, text="<html>")])
        self.assertEqual(result["status"], "failure")
        self.assertIn("unexpected response", result["message"])


class PreviewTests(unittest.TestCase):
    def assertNoSecret(self, preview):
        self.assertNotIn(KEY, json.dumps(preview))

    def test_e621ng_preview(self):
        md = {"sources": [], "description": "",
              "e621ng": {"tags": "a b c d", "rating": "s"}}
        p = e621ng.preview(BLEP, FILE, md, EXTRAS)
        self.assertNoSecret(p)
        (req,) = p["requests"]
        self.assertEqual(req["url"], "https://blep.art/uploads.json")
        self.assertEqual(req["fields"]["upload[tag_string]"], "a b c d")
        self.assertEqual(req["file"]["field"], "upload[file]")
        self.assertEqual(req["file"]["size"], len(FILE.data))

    def test_danbooru_preview(self):
        p = danbooru.preview(AIB, FILE, db_metadata(), EXTRAS)
        self.assertNoSecret(p)
        self.assertEqual([r["url"] for r in p["requests"]],
                         ["https://aibooru.online/uploads.json",
                          "https://aibooru.online/posts.json"])
        self.assertEqual(p["requests"][1]["fields"]["post[rating]"], "s")
        self.assertTrue(p["warnings"])

    def test_philomena_preview_masks_key(self):
        md = {"sources": [], "description": "",
              "philomena": {"tags": "safe, anthro, fox"}}
        p = philomena.preview(BEAST, FILE, md, dict(EXTRAS, anonymous=True))
        self.assertNoSecret(p)
        fields = p["requests"][0]["fields"]
        self.assertIn("hidden", fields["key"])
        self.assertEqual(fields["image[anonymous]"], "true")


class CheckLoginTests(unittest.TestCase):
    @mock.patch("platforms.e621ng.requests.get")
    def test_e621ng(self, get):
        get.return_value = response(200, [])
        r = e621ng.check_login(BLEP, EXTRAS)
        self.assertEqual(r["status"], "success")
        self.assertFalse(r["on_site"])
        self.assertEqual(get.call_args.kwargs["auth"], ("alice", KEY))
        self.assertNotIn(KEY, get.call_args.args[0])
        get.return_value = response(401)
        r = e621ng.check_login(BLEP, EXTRAS)
        self.assertEqual(r["status"], "failure")
        self.assertEqual(r["message"], "Login failed. Check the username and API key."
                                       + e621ng.KEYS_EXPIRE)

    @mock.patch("platforms.danbooru.requests.get")
    def test_danbooru(self, get):
        get.return_value = response(200, {"name": "alice", "id": 1})
        r = danbooru.check_login(AIB, EXTRAS)
        self.assertEqual(r["status"], "success")
        self.assertIn("alice", r["message"])
        self.assertEqual(get.call_args.args[0], "https://aibooru.online/profile.json")
        get.return_value = response(200, {})  # anonymous profile: not logged in
        self.assertEqual(danbooru.check_login(AIB, EXTRAS)["status"], "failure")
        get.return_value = response(401)
        self.assertEqual(danbooru.check_login(AIB, EXTRAS)["message"],
                         "Login failed. Check the username and API key.")

    @mock.patch("platforms.philomena.requests.get")
    def test_philomena(self, get):
        get.return_value = response(200, {"filters": []})
        self.assertEqual(philomena.check_login(BEAST, EXTRAS)["status"], "success")
        self.assertEqual(get.call_args.kwargs["params"], {"key": KEY})
        get.return_value = response(403)
        self.assertEqual(philomena.check_login(BEAST, EXTRAS)["message"],
                         "Login failed. Check the API key.")

    @mock.patch("platforms.philomena.requests.get")
    def test_network_error_redacted(self, get):
        get.side_effect = requests.ConnectionError(f"https://x.test/?key={KEY} failed")
        r = philomena.check_login(BEAST, EXTRAS)
        self.assertEqual(r["status"], "failure")
        self.assertNotIn(KEY, all_text(r))
        self.assertNotIn("may or may not", r["message"])



class CleanupTests(unittest.TestCase):
    def test_philomena_404_names_the_right_site(self):
        tanta = next(d for d in DESTINATIONS if d.id == "tantabus")
        r = philomena.interpret_response(tanta, response(404, text="Not Found"))
        self.assertIn("Tantabus may not support", r["message"])
        self.assertNotIn("BeastForge", r["message"])

    def test_upload_network_errors_use_shared_wording(self):
        for module, dest, extras in ((e621ng, BLEP, EXTRAS), (philomena, BEAST, EXTRAS)):
            md = {"sources": [], "description": "", "e621ng": {"tags": "a b c d", "rating": "s"},
                  "philomena": {"tags": "safe, a, b"}}
            with self.subTest(engine=module.__name__), \
                    mock.patch(f"{module.__name__}.requests.post",
                               side_effect=requests.ConnectionError(f"refused key={KEY}")):
                r = module.upload(dest, FILE, md, extras)
            self.assertTrue(r["message"].startswith("Could not connect: "))
            self.assertNotIn(KEY, all_text(r))


if __name__ == "__main__":
    unittest.main()
