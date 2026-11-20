"""The update notice (updates.py and /update/status). GitHub is never contacted: every answer
is faked."""

import unittest
from unittest import mock

import requests

import app as app_module
import updates

RELEASES = "https://github.com/MultiBooruUploader/MultiBooruUploader/releases/"
LATEST = "https://api.github.com/repos/MultiBooruUploader/MultiBooruUploader/releases/latest"


def release(tag, url=None):
    return {"tag_name": tag, "html_url": url or RELEASES + "tag/" + tag}


class Answer:
    def __init__(self, status=200, body=None, error=None):
        self.status_code, self._body, self._error = status, body, error

    def json(self):
        if self._error:
            raise self._error
        return self._body


class Fake:
    """A fake requests.get that records each call."""

    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, url, **kwargs):
        self.calls.append((url, kwargs))
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer


class VersionTests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(updates.parse_version("v1.2.3"), (1, 2, 3))
        self.assertEqual(updates.parse_version("1.10.0"), (1, 10, 0))
        self.assertEqual(updates.parse_version("0.1"), (0, 1, 0))
        for bad in ("", "v1", "1.0.0-beta", "latest", "v1.0.0.1", "1.2.x", None):
            with self.subTest(bad=bad):
                self.assertIsNone(updates.parse_version(bad))

    def test_newer_only(self):
        self.assertEqual(updates.newer_release(release("v1.1.0"), "1.0.0"),
                         {"version": "1.1.0", "url": RELEASES + "tag/v1.1.0"})
        self.assertEqual(updates.newer_release(release("v1.10.0"), "1.9.0")["version"], "1.10.0")
        self.assertEqual(updates.newer_release(release("v1.0.0"), "0.1")["version"], "1.0.0")
        self.assertEqual(updates.newer_release(release("v1.0.0"), "0.9.0")["version"], "1.0.0")
        for tag in ("v1.0.0", "v0.9.9", "v1.0"):
            with self.subTest(tag=tag):
                self.assertIsNone(updates.newer_release(release(tag), "1.0.0"))

    def test_odd_answers_ignored(self):
        for answer in (None, [], {}, {"tag_name": "v2.0.0"}, {"tag_name": 2, "html_url": RELEASES},
                       release("v2.0.0-beta"), release("nightly")):
            with self.subTest(answer=answer):
                self.assertIsNone(updates.newer_release(answer, "1.0.0"))

    def test_link_must_be_this_projects_release_page(self):
        for url in ("https://example.com/releases/tag/v2.0.0",
                    "https://gitlab.com/MultiBooruUploader/MultiBooruUploader/releases/tag/v2.0.0",
                    "https://github.com/MultiBooruUploader/MultiBooruUploader.evil/releases/x",
                    RELEASES + 'tag/v2"onclick="x', RELEASES + "tag/v2 <b>"):
            with self.subTest(url=url):
                self.assertIsNone(updates.newer_release(release("v2.0.0", url), "1.0.0"))

    def test_api_address(self):
        self.assertEqual(updates.API_URL, LATEST)
        # The same repository as the project address the app shows and sends.
        repo = updates.API_URL.split("/repos/", 1)[1].removesuffix("/releases/latest")
        self.assertTrue(updates.PROJECT_URL.endswith("/" + repo))


class CheckerTests(unittest.TestCase):
    def setUp(self):
        self.now = 1000.0

    def checker(self, fake):
        return updates.Checker(get=fake, clock=lambda: self.now)

    def test_request(self):
        fake = Fake(Answer(body=release("v99.0.0")))
        self.assertEqual(self.checker(fake).status()["version"], "99.0.0")
        url, kwargs = fake.calls[0]
        self.assertEqual(url, updates.API_URL)
        self.assertEqual(kwargs["headers"]["User-Agent"], updates.USER_AGENT)
        self.assertTrue(updates.USER_AGENT.startswith("MultiBooruUploader/"))
        self.assertEqual(kwargs["timeout"], updates.TIMEOUT)

    def test_no_system_logins_or_proxies(self):
        # A saved GitHub login in .netrc must never go with the check.
        session = updates.Checker()._get.__self__
        self.assertIsInstance(session, requests.Session)
        self.assertFalse(session.trust_env)

    def test_failures_give_nothing(self):
        for answer in (Answer(status=404), Answer(status=403), Answer(error=ValueError("bad")),
                       requests.Timeout(), requests.ConnectionError()):
            with self.subTest(answer=answer):
                self.assertIsNone(self.checker(Fake(answer)).status())

    def test_remembered_for_a_day(self):
        fake = Fake(Answer(status=404), Answer(body=release("v99.0.0")))
        checker = self.checker(fake)
        self.assertIsNone(checker.status())
        self.now += updates.REMEMBER - 1
        self.assertIsNone(checker.status())
        self.assertEqual(len(fake.calls), 1, "a failure is remembered too")
        self.now += 1
        self.assertEqual(checker.status()["version"], "99.0.0")
        self.assertEqual(len(fake.calls), 2)


class RouteTests(unittest.TestCase):
    def setUp(self):
        self.client = app_module.app.test_client()

    def test_newer(self):
        fake = Fake(Answer(body=release("v99.0.0")))
        with mock.patch.object(app_module, "UPDATE_CHECKER", updates.Checker(get=fake)):
            body = self.client.post("/update/status", base_url="http://127.0.0.1:5000", headers={"X-CSRF-Token": app_module.CSRF_TOKEN}).get_json()
        self.assertEqual(body, {"newer": {"version": "99.0.0", "url": RELEASES + "tag/v99.0.0"}})

    def test_nothing_new(self):
        fake = Fake(Answer(status=404))
        with mock.patch.object(app_module, "UPDATE_CHECKER", updates.Checker(get=fake)):
            self.assertEqual(self.client.post("/update/status", base_url="http://127.0.0.1:5000", headers={"X-CSRF-Token": app_module.CSRF_TOKEN}).get_json(), {})

    def test_turned_off_never_asks(self):
        fake = Fake(Answer(body=release("v99.0.0")))
        with mock.patch.object(app_module, "UPDATE_CHECKER", updates.Checker(get=fake)), \
                mock.patch.object(app_module, "CHECK_UPDATES", 0):
            self.assertEqual(self.client.post("/update/status", base_url="http://127.0.0.1:5000", headers={"X-CSRF-Token": app_module.CSRF_TOKEN}).get_json(), {})
        self.assertEqual(fake.calls, [])

    def test_setting(self):
        with mock.patch.dict("os.environ", {"MBU_CHECK_UPDATES": "0"}):
            self.assertEqual(app_module.env_number("MBU_CHECK_UPDATES", 1, 0, 1), 0)
        with mock.patch.dict("os.environ", {"MBU_CHECK_UPDATES": "no"}), \
                self.assertRaises(SystemExit):
            app_module.env_number("MBU_CHECK_UPDATES", 1, 0, 1)


if __name__ == "__main__":
    unittest.main()
