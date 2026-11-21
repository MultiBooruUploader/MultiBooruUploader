"""Tag suggestions (suggest.py, the adapters' lookups and /tags/suggest). No site is ever
contacted: every answer is faked."""

import json
import logging
import threading
import time
import unittest
from unittest import mock

import requests

import app as app_module
import suggest
from platforms import DESTINATIONS, danbooru, e621ng, philomena, shimmie
from platforms.base import suggestion as base_suggestion

BY_ID = {d.id: d for d in DESTINATIONS}
BASE = "http://127.0.0.1:5000"


class AdapterTests(unittest.TestCase):
    """Addresses, headers and answers as seen from the real sites (2026-11-18), shortened."""

    def test_addresses(self):
        self.assertEqual(e621ng.suggest_url(BY_ID["blep"], "fox"),
                         "https://blep.art/tags/autocomplete.json?search[name_matches]=fox&expiry=7")
        self.assertEqual(philomena.suggest_url(BY_ID["beastforge"], "fox tail"),
                         "https://www.beastforge.org/autocomplete/tags?vsn=2&term=fox%20tail&limit=10")
        self.assertEqual(danbooru.suggest_url(BY_ID["aibooru"], "fox&x=1"),
                         "https://aibooru.online/autocomplete.json?search[query]=fox%26x%3D1"
                         "&search[type]=tag_query&limit=10")
        self.assertEqual(shimmie.suggest_url(BY_ID["pawbooru"], "species:fox"),
                         "https://pawbooru.org/api/internal/autocomplete?s=species%3Afox&limit=10")

    def test_philomena_does_not_ask_for_json_only(self):
        # The route answers 406 to "Accept: application/json".
        self.assertEqual(philomena.SUGGEST_ACCEPT, "*/*")
        for module in (e621ng, danbooru, shimmie):
            self.assertEqual(module.SUGGEST_ACCEPT, "application/json")

    def test_e621ng(self):
        answer = [{"id": 70, "name": "fox", "post_count": 17629, "category": 5, "antecedent_name": None},
                  {"id": 9, "name": "canine_penis", "post_count": 10482, "category": 0,
                   "antecedent_name": "foxcock"}]
        self.assertEqual(e621ng.parse_suggestions(answer), [
            {"name": "fox", "count": 17629, "alias": None, "why": None, "category": "species"},
            {"name": "canine_penis", "count": 10482, "alias": "foxcock", "why": "alias", "category": None}])

    def test_philomena(self):
        # As both sites answered on 2026-11-18, shortened; the alias as upstream's code gives it.
        answer = {"suggestions": [
            {"alias": None, "images": 18386, "canonical": "fox"},
            {"alias": None, "images": 969, "canonical": "creator:foxlover7796"},
            {"alias": "foxcock", "images": 120, "canonical": "canine penis"},
            {"alias": None, "canonical": "fox ears"}]}
        self.assertEqual(philomena.parse_suggestions(answer), [
            {"name": "fox", "count": 18386, "alias": None, "why": None, "category": None},
            {"name": "creator:foxlover7796", "count": 969, "alias": None, "why": None, "category": "artist"},
            {"name": "canine penis", "count": 120, "alias": "foxcock", "why": "alias", "category": None},
            {"name": "fox ears", "count": None, "alias": None, "why": None, "category": None}])

    def test_philomena_tag_found_itself_and_through_aliases_is_listed_once(self):
        answer = {"suggestions": [
            {"alias": "foxy", "images": 50, "canonical": "fox"},
            {"alias": "foxxo", "images": 50, "canonical": "Fox"},
            {"alias": None, "images": 50, "canonical": "fox"},
            {"alias": "vixen", "images": 9, "canonical": "female fox"},
            {"alias": "vixxen", "images": 9, "canonical": "female fox"}]}
        self.assertEqual(philomena.parse_suggestions(answer), [
            {"name": "fox", "count": 50, "alias": None, "why": None, "category": None},
            {"name": "female fox", "count": 9, "alias": "vixen", "why": "alias", "category": None}])

    def test_philomena_old_answer_is_still_read(self):
        # A site without vsn=2 ignores it and sends the old list.
        answer = [{"label": "fox (18386)", "value": "fox"},
                  {"label": "creator:foxlover7796 (969)", "value": "creator:foxlover7796"},
                  {"label": "no count here", "value": "fox ears"}]
        self.assertEqual(philomena.parse_suggestions(answer), [
            {"name": "fox", "count": 18386, "alias": None, "why": None, "category": None},
            {"name": "creator:foxlover7796", "count": 969, "alias": None, "why": None, "category": "artist"},
            {"name": "fox ears", "count": None, "alias": None, "why": None, "category": None}])

    def test_danbooru(self):
        answer = [{"type": "tag-word", "label": "fox", "value": "fox", "category": 0, "post_count": 154},
                  {"type": "tag-alias", "label": "hitodama", "value": "hitodama", "category": 0,
                   "post_count": 149, "antecedent": "fox_fire"}]
        self.assertEqual(danbooru.parse_suggestions(answer), [
            {"name": "fox", "count": 154, "alias": None, "why": None, "category": None},
            {"name": "hitodama", "count": 149, "alias": "fox_fire", "why": "alias", "category": None}])

    def test_danbooru_reasons(self):
        answer = [{"type": "tag-autocorrect", "value": "fox", "post_count": 154, "antecedent": "fxo"},
                  {"type": "tag-other-name", "value": "kitsune", "post_count": 40, "antecedent": "狐"},
                  {"type": "tag-abbreviation", "value": "fox_ears", "post_count": 30, "antecedent": "/fe"},
                  {"type": "tag-new-kind", "value": "fox_tail", "post_count": 20, "antecedent": "foxtail"},
                  {"type": "tag-other-name", "value": "fox_girl", "post_count": 10}]
        self.assertEqual([(t["name"], t["alias"], t["why"]) for t in danbooru.parse_suggestions(answer)], [
            ("fox", None, "spelling"),  # what was typed isn't repeated
            ("kitsune", "狐", "other_name"),
            ("fox_ears", "/fe", "abbreviation"),
            ("fox_tail", "foxtail", "alias"),  # an unknown type with another name: an alias
            ("fox_girl", None, None)])  # a reason that needs a name, without one: no note

    def test_shimmie_alias_is_the_name_and_newtag_the_real_tag(self):
        answer = {"species:fox": {"newtag": None, "count": 1168},
                  "foxxo": {"newtag": "species:fox_(character)", "count": 12}}
        self.assertEqual(shimmie.parse_suggestions(answer), [
            {"name": "species:fox", "count": 1168, "alias": None, "why": None, "category": "species"},
            {"name": "species:fox_(character)", "count": 12, "alias": "foxxo", "why": "alias", "category": "species"}])

    def test_categories(self):
        cat = lambda tags: [(t["name"], t["category"]) for t in tags]  # noqa: E731
        self.assertEqual(cat(e621ng.parse_suggestions(
            [{"name": n, "category": c} for n, c in (("a", 0), ("b", 1), ("c", 3), ("d", 4), ("e", 5),
                                                     ("f", 6), ("g", 7), ("h", 8), ("i", 99), ("j", True), ("k", "5"))])),
            [("a", None), ("b", "artist"), ("c", "copyright"), ("d", "character"), ("e", "species"),
             ("f", None), ("g", "meta"), ("h", "lore"), ("i", None), ("j", None), ("k", None)])
        self.assertEqual(cat(danbooru.parse_suggestions(
            [{"type": "tag", "value": n, "category": c}
             for n, c in (("a", 0), ("b", 1), ("c", 3), ("d", 4), ("e", 5), ("f", 2), ("g", 6))])),
            [("a", None), ("b", "artist"), ("c", "copyright"), ("d", "character"), ("e", "meta"), ("f", None),
             ("g", "model")])
        self.assertEqual(cat(shimmie.parse_suggestions(
            {"artist:someone": {"count": 1}, "Species:fox": {"count": 1}, "character:x": {"count": 1},
             "meta:hi_res": {"count": 1}, "spoiler:y": {"count": 1}, "fox": {"count": 1},
             "foxxo": {"newtag": "species:red_fox", "count": 1}})),
            [("artist:someone", "artist"), ("Species:fox", "species"), ("character:x", "character"),
             ("meta:hi_res", "meta"), ("spoiler:y", None), ("fox", None), ("species:red_fox", "species")])
        self.assertEqual(cat(philomena.parse_suggestions({"suggestions": [
            {"canonical": n, "images": 1} for n in ("creator:a", "artist:b", "prompter:c", "oc:d",
                                                     "series:e", "spoiler:f", "fox", "fox: the movie")]})),
            [("creator:a", "artist"), ("artist:b", "artist"), ("prompter:c", "artist"), ("oc:d", "character"),
             ("series:e", "copyright"), ("spoiler:f", None), ("fox", None), ("fox: the movie", None)])
        self.assertEqual(cat(philomena.parse_suggestions([{"label": "oc:d (3)", "value": "oc:d"}])), [("oc:d", "character")])
        self.assertIsNone(base_suggestion("x", category="<b>").get("category"))

    def test_kinds_match_page_and_styles(self):
        # The server's kinds, the page's own list and the stylesheet's rules must agree, or a
        # kind is silently dropped or drawn without a colour.
        import re
        from pathlib import Path

        from platforms.base import SUGGESTION_CATEGORIES
        root = Path(__file__).resolve().parent.parent
        js = (root / "static" / "app.js").read_text(encoding="utf-8")
        css = (root / "static" / "style.css").read_text(encoding="utf-8")
        page = set(re.findall(r'"(\w+)"', re.search(r"const SUGGEST_CATEGORIES = \[([^\]]*)\]", js)[1]))
        rules = set(re.findall(r"\.tag-suggest li\.cat-(\w+) \{ --cat: var\(--cat-(\w+)\); \}", css))
        self.assertEqual(page, set(SUGGESTION_CATEGORIES))
        self.assertEqual(rules, {(k, k) for k in SUGGESTION_CATEGORIES})
        light, dark = css.split(":root[data-theme=\"dark\"]", 1)
        for theme in (light, dark):
            self.assertEqual(set(re.findall(r"--cat-(\w+):", theme)), set(SUGGESTION_CATEGORIES))

    def test_hidden_always_wins_in_the_stylesheet(self):
        # The page hides things with the hidden attribute; a rule that sets display (the folded
        # results line is a grid) would otherwise show them anyway.
        from pathlib import Path
        css = (Path(__file__).resolve().parent.parent / "static" / "style.css").read_text(encoding="utf-8")
        self.assertIn("[hidden] { display: none !important; }", css)

    def test_odd_answers_give_nothing_usable(self):
        for module in (e621ng, philomena, danbooru, shimmie):
            for answer in (None, "fox", 3, {"error": "x"} if module is not shimmie else ["x"]):
                with self.subTest(module=module.__name__, answer=answer):
                    self.assertEqual(module.parse_suggestions(answer), [])
        self.assertEqual(e621ng.parse_suggestions([
            {"name": "", "post_count": 1}, {"name": "a\nb"}, {"name": 5}, {"name": "x" * 201},
            {"name": "ok", "post_count": "many", "antecedent_name": "OK"}, {"name": "OK"}, "junk"]),
            [{"name": "ok", "count": None, "alias": None, "why": None, "category": None}])


class FakeResponse:
    def __init__(self, status=200, body=b"[]"):
        self.status_code, self.body = status, body

    def iter_content(self, size):
        for i in range(0, len(self.body), size):
            yield self.body[i:i + size]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeSession:
    """Stands in for each site's requests.Session; records calls, answers per site."""

    def __init__(self, answers):
        self.answers, self.calls = answers, []
        self.lock = threading.Lock()

    def get(self, url, **kwargs):
        with self.lock:
            self.calls.append((url, kwargs))
        answer = self.answers(url)
        if isinstance(answer, Exception):
            raise answer
        return answer


def answer_for(tags_by_host):
    def answers(url):
        for host, tags in tags_by_host.items():
            if host in url:
                return tags if isinstance(tags, (Exception, FakeResponse)) else \
                    FakeResponse(body=json.dumps(tags).encode())
        return FakeResponse(404)
    return answers


def e621(*names):
    return [{"name": n, "post_count": 10 - i, "antecedent_name": None} for i, n in enumerate(names)]


class SuggesterTests(unittest.TestCase):
    def setUp(self):
        # The failures these tests cause are logged on purpose; keep the test output quiet.
        logger = logging.getLogger("mbu.suggest")
        level = logger.level
        logger.setLevel(logging.WARNING)
        self.addCleanup(logger.setLevel, level)

    def make(self, answers, interval=0.0, clock=time.monotonic):
        s = suggest.Suggester(clock=clock, interval=interval)
        fake = FakeSession(answers)
        original = s._site

        def site(dest_id):
            st = original(dest_id)
            st.session = fake
            return st
        s._site = site
        return s, fake

    def test_request_headers_and_no_redirects(self):
        s, fake = self.make(answer_for({"blep.art": e621("fox")}))
        self.assertEqual(s.box_suggestions([BY_ID["blep"]], "fox"),
                         {"tags": [{"name": "fox", "count": 10, "alias": None, "why": None, "category": None}]})
        url, kwargs = fake.calls[0]
        self.assertTrue(url.startswith("https://blep.art/tags/autocomplete.json"))
        self.assertEqual(kwargs["headers"]["Accept"], "application/json")
        ua = kwargs["headers"]["User-Agent"]
        self.assertTrue(ua.startswith("MultiBooruUploader/") and ua.endswith("for blep.art)"), ua)
        self.assertFalse(kwargs["allow_redirects"])
        self.assertEqual(kwargs["timeout"], suggest.TIMEOUT)
        self.assertNotIn("auth", kwargs)

    def test_sessions_ignore_system_proxy_logins(self):
        self.assertFalse(suggest._Site().session.trust_env)

    def test_a_trickling_answer_is_given_up(self):
        # Each chunk arrives within the read timeout, but the whole answer takes too long.
        now = [1000.0]

        class Slow(FakeResponse):
            def iter_content(self, size):
                for i in range(0, len(self.body), 4):
                    now[0] += suggest.DEADLINE / 3
                    yield self.body[i:i + 4]
        slow = Slow(body=json.dumps(e621("fox", "foxes", "fox_tail")).encode())
        s, fake = self.make(lambda url: slow, clock=lambda: now[0])
        self.assertEqual(s.box_suggestions([BY_ID["blep"]], "fox"), {"tags": []})
        self.assertEqual(len(fake.calls), 1)

    def test_remembered_for_ten_minutes_by_site_and_lower_case(self):
        now = [1000.0]
        s, fake = self.make(answer_for({"blep.art": e621("fox")}), clock=lambda: now[0])
        s.box_suggestions([BY_ID["blep"]], "fox")
        s.box_suggestions([BY_ID["blep"]], "FOX")
        self.assertEqual(len(fake.calls), 1)
        s.box_suggestions([BY_ID["floofgens"]], "fox")
        self.assertEqual(len(fake.calls), 2, "each site has its own answers")
        now[0] += suggest.REMEMBER
        s.box_suggestions([BY_ID["blep"]], "fox")
        self.assertEqual(len(fake.calls), 3)

    def test_failures_give_nothing_and_are_not_remembered(self):
        big = FakeResponse(body=b"[" + b" " * (suggest.MAX_ANSWER + 10) + b"]")
        for answer in (FakeResponse(429), FakeResponse(503), FakeResponse(301), FakeResponse(body=b"<html>"),
                       FakeResponse(body=b"\xff\xfe"), big, requests.Timeout(), requests.ConnectionError()):
            with self.subTest(answer=answer):
                s, fake = self.make(lambda url, a=answer: a)
                self.assertEqual(s.box_suggestions([BY_ID["blep"]], "fox"), {"tags": []})
                s.box_suggestions([BY_ID["blep"]], "fox")
                self.assertEqual(len(fake.calls), 2)

    def test_never_logs_the_text(self):
        s, _ = self.make(lambda url: requests.Timeout())
        with self.assertLogs("mbu.suggest", "INFO") as logs:
            s.box_suggestions([BY_ID["blep"]], "secretword")
        self.assertNotIn("secretword", "\n".join(logs.output))
        self.assertIn("blep.art", "\n".join(logs.output))

    def test_one_request_per_second_per_site(self):
        s, _ = self.make(answer_for({"blep.art": e621("fox"), "floofgens": e621("fox")}), interval=0.3)
        started = time.monotonic()
        s.box_suggestions([BY_ID["blep"]], "fox")
        s.box_suggestions([BY_ID["blep"]], "foxe")
        self.assertGreaterEqual(time.monotonic() - started, 0.28, "the second waited its turn")
        started = time.monotonic()
        s.box_suggestions([BY_ID["floofgens"]], "foxes")
        self.assertLess(time.monotonic() - started, 0.25, "another site doesn't wait")

    def test_newest_lookup_wins(self):
        s, fake = self.make(answer_for({"blep.art": e621("fox")}), interval=0.4)
        s.box_suggestions([BY_ID["blep"]], "fo1")  # starts the site's one-second turn
        results = {}
        older = threading.Thread(target=lambda: results.update(old=s.box_suggestions([BY_ID["blep"]], "fox")))
        older.start()
        time.sleep(0.1)
        results["new"] = s.box_suggestions([BY_ID["blep"]], "foxy")
        older.join()
        self.assertEqual(results["old"], {"stale": True})
        self.assertIn("tags", results["new"])
        sent = [url for url, _ in fake.calls]
        self.assertEqual(len(sent), 2, sent)
        self.assertFalse(any("=fox&" in u for u in sent), "the older lookup was never sent")

    def test_shared_box_combines_without_naming_sites(self):
        s, _ = self.make(answer_for({"blep.art": e621("fox", "fox_tail"),
                                     "floofgens": e621("Fox", "foxgirl")}))
        tags = s.box_suggestions([BY_ID["blep"], BY_ID["floofgens"]], "fox")["tags"]
        self.assertEqual([(t["name"], t["count"]) for t in tags], [
            ("fox", 10), ("fox_tail", 9), ("foxgirl", 9)])
        self.assertTrue(all(set(t) == {"name", "count", "alias", "why", "category"} for t in tags), tags)

    def test_shared_box_sites_take_turns(self):
        # BeastForge returning 10 doesn't fill every place: Tantabus gets its share.
        s, _ = self.make(answer_for({
            "beastforge": {"suggestions": [{"alias": None, "images": 100 - i, "canonical": f"bf{i}"}
                                           for i in range(10)]},
            "tantabus": {"suggestions": [{"alias": None, "images": 5, "canonical": "tb0"},
                                         {"alias": None, "images": 4, "canonical": "BF1"},
                                         {"alias": None, "images": 3, "canonical": "tb2"}]}}))
        tags = s.box_suggestions([BY_ID["beastforge"], BY_ID["tantabus"]], "fox")["tags"]
        self.assertEqual([(t["name"], t["count"]) for t in tags], [
            ("bf0", 100), ("tb0", 5), ("bf1", 99), ("bf2", 98), ("tb2", 3), ("bf3", 97),
            ("bf4", 96), ("bf5", 95), ("bf6", 94), ("bf7", 93)])

    def test_shared_box_with_a_site_failing(self):
        s, _ = self.make(answer_for({"blep.art": e621("fox", "fox_tail"), "floofgens": FakeResponse(503)}))
        tags = s.box_suggestions([BY_ID["blep"], BY_ID["floofgens"]], "fox")["tags"]
        self.assertEqual([t["name"] for t in tags], ["fox", "fox_tail"])

    def test_at_most_ten_from_each_site(self):
        # e621ng's lookup takes no limit: a site sending more still gets only its first 10.
        s, _ = self.make(answer_for({"blep.art": e621(*[f"fox{i}" for i in range(15)])}))
        names = [t["name"] for t in s.box_suggestions([BY_ID["blep"]], "fox", shown=20)["tags"]]
        self.assertEqual(names, [f"fox{i}" for i in range(10)])

    def test_at_most_ten_unless_set(self):
        s, _ = self.make(answer_for({"blep.art": e621(*[f"fox{i}" for i in range(10)]),
                                     "floofgens": e621(*[f"fur{i}" for i in range(10)])}))
        both = [BY_ID["blep"], BY_ID["floofgens"]]
        self.assertEqual(len(s.box_suggestions([BY_ID["blep"]], "fox")["tags"]), 10)
        self.assertEqual(len(s.box_suggestions(both, "fox")["tags"]), 10)
        self.assertEqual(len(s.box_suggestions(both, "foxe", shown=20)["tags"]), 20)
        self.assertEqual([t["name"] for t in s.box_suggestions(both, "foxes", shown=3)["tags"]],
                         ["fox0", "fur0", "fox1"])


class RouteTests(unittest.TestCase):
    def setUp(self):
        self.client = app_module.app.test_client()
        self.seen = []

        class Recorder:
            def box_suggestions(inner, dests, text, shown):
                self.seen.append(([d.id for d in dests], text))
                self.shown = shown
                return {"tags": [{"name": "fox", "count": 1, "alias": None, "why": None, "category": None}]}
        patcher = mock.patch.object(app_module, "SUGGESTER", Recorder())
        patcher.start()
        self.addCleanup(patcher.stop)

    def post(self, data, token=True):
        headers = {"X-CSRF-Token": app_module.CSRF_TOKEN} if token else {}
        return self.client.post("/tags/suggest", data=data, base_url=BASE, headers=headers)

    def test_box_lookup(self):
        body = self.post({"family": "e621ng", "site": ["floofgens", "blep"], "q": "fox"}).get_json()
        self.assertEqual(body["tags"][0]["name"], "fox")
        self.assertEqual(self.seen, [(["blep", "floofgens"], "fox")])

    def test_text_is_cleaned(self):
        self.post({"family": "e621ng", "site": "blep", "q": "  -fo*x*  "})
        self.assertEqual(self.seen, [(["blep"], "fox")])

    def test_unusable_requests_ask_no_site(self):
        for data in ({"family": "e621ng", "site": "blep", "q": "fo"},
                     {"family": "e621ng", "site": "blep", "q": "x" * 65},
                     {"family": "e621ng", "site": "blep", "q": "fox\nbar"},
                     {"family": "e621ng", "site": "beastforge", "q": "fox"},
                     {"family": "e621ng", "site": ["blep", "nowhere"], "q": "fox"},
                     {"family": "nope", "site": "blep", "q": "fox"},
                     {"family": "e621ng", "q": "fox"}):
            with self.subTest(data=data):
                self.assertEqual(self.post(data).get_json(), {"tags": []})
        self.assertEqual(self.seen, [])

    def test_how_many_comes_from_the_settings(self):
        self.post({"family": "e621ng", "site": "blep", "q": "fox"})
        self.assertEqual(self.shown, 10)
        with mock.patch.object(app_module, "SETTINGS", app_module.tagger_settings.Settings(suggestions_shown=4)):
            self.post({"family": "e621ng", "site": "blep", "q": "foxes"})
        self.assertEqual(self.shown, 4)

    def test_turned_off_in_settings_asks_no_site(self):
        off = app_module.tagger_settings.Settings(suggestions_enabled=False)
        with mock.patch.object(app_module, "SETTINGS", off):
            body = self.post({"family": "e621ng", "site": "blep", "q": "fox"}).get_json()
            page = self.client.get("/", base_url=BASE).get_data(as_text=True)
        self.assertEqual(body, {"tags": []})
        self.assertEqual(self.seen, [])
        self.assertIn('data-suggest="off"', page)
        self.assertIn('data-suggest-colors="on"', page)
        no_colors = app_module.tagger_settings.Settings(suggestions_colors=False)
        with mock.patch.object(app_module, "SETTINGS", no_colors):
            self.assertIn('data-suggest-colors="off"', self.client.get("/", base_url=BASE).get_data(as_text=True))
        self.assertIn('data-highlight-tags="on"', page)
        no_highlight = app_module.tagger_settings.Settings(highlight_tags=False)
        with mock.patch.object(app_module, "SETTINGS", no_highlight):
            self.assertIn('data-highlight-tags="off"', self.client.get("/", base_url=BASE).get_data(as_text=True))
        self.assertNotIn("Suggestions come from", page)
        self.assertIn('data-suggest="on"', self.client.get("/", base_url=BASE).get_data(as_text=True))

    def test_needs_the_page_token(self):
        response = self.post({"family": "e621ng", "site": "blep", "q": "fox"}, token=False)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.get("/tags/suggest?family=e621ng&site=blep&q=fox",
                                         base_url=BASE).status_code, 405)
        self.assertEqual(self.seen, [])


if __name__ == "__main__":
    unittest.main()


class BrowserCheckPauseTests(unittest.TestCase):
    setUp, make = SuggesterTests.setUp, SuggesterTests.make

    def test_a_browser_check_pauses_that_site_for_ten_minutes(self):
        now = [1000.0]

        checked = FakeResponse(403, b"Just a moment...")
        checked.headers = {"cf-mitigated": "challenge"}
        s, fake = self.make(answer_for({"pawbooru.org": checked,
                                        "blep.art": e621("fox")}), clock=lambda: now[0])
        paw, blep = BY_ID["pawbooru"], BY_ID["blep"]
        self.assertIsNone(s.site_suggestions(paw, "fox"))
        now[0] += 60
        self.assertIsNone(s.site_suggestions(paw, "foxes"))
        self.assertEqual(len(fake.calls), 1)  # not asked again while paused
        self.assertEqual([t["name"] for t in s.site_suggestions(blep, "fox")], ["fox"])
        now[0] += suggest.PAUSE
        self.assertIsNone(s.site_suggestions(paw, "fox"))
        self.assertEqual(len(fake.calls), 3)  # asked again once the pause is over
