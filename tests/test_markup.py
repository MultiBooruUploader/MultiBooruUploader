"""Description conversion for Philomena (Markdown) and Danbooru (platforms/markup.py)."""

import unittest

from platforms import DESTINATIONS, UploadFile, philomena
from platforms.markup import dtext_for_danbooru, dtext_to_markdown

BEAST = next(d for d in DESTINATIONS if d.id == "beastforge")


class DTextToMarkdownTests(unittest.TestCase):
    def test_each_toolbar_tag(self):
        cases = {
            "[b]bold[/b]": "**bold**",
            "[i]it[/i]": "*it*",
            "[u]under[/u]": "__under__",
            "[s]gone[/s]": "~~gone~~",
            "[spoiler]twist[/spoiler]": "||twist||",
            "[code]x = 1[/code]": "`x = 1`",
            "h2. Title": "## Title",
            "[quote]said[/quote]": "> said",
        }
        for dtext, md in cases.items():
            with self.subTest(dtext=dtext):
                self.assertEqual(dtext_to_markdown(dtext), md)

    def test_plain_text_and_markdown_pass_through(self):
        for text in ("", "Just words.\n\nTwo paragraphs.", "**already markdown** and ||spoiler||",
                     "a [b] without an end", "https://example.com/x_y"):
            with self.subTest(text=text):
                self.assertEqual(dtext_to_markdown(text), text)

    def test_case_nesting_and_lines(self):
        self.assertEqual(dtext_to_markdown("[B]big [I]and[/I] bold[/B]"), "**big *and* bold**")
        self.assertEqual(dtext_to_markdown("[b]two\nlines[/b]"), "**two\nlines**")
        self.assertEqual(dtext_to_markdown("intro\nh1. Top\nH6.small"), "intro\n# Top\n###### small")
        self.assertEqual(dtext_to_markdown("not h2. a heading"), "not h2. a heading")

    def test_multiline_quote_and_code(self):
        self.assertEqual(dtext_to_markdown("[quote]one\n\ntwo[/quote]"), "> one\n>\n> two")
        self.assertEqual(dtext_to_markdown("[code]\na\n[b]b[/b]\n[/code]"), "```\na\n[b]b[/b]\n```")
        self.assertEqual(dtext_to_markdown("[code][b]x[/b][/code] [b]y[/b]"), "`[b]x[/b]` **y**")

    def test_philomena_form_uses_markdown(self):
        md = {"sources": [], "description": "[b]Hi[/b]", "philomena": {"tags": "safe, a, b"}}
        data, _files = philomena.build_form(UploadFile(b"x", "a.png", "image/png"), md, "K")
        self.assertEqual(data["image[description]"], "**Hi**")
        preview = philomena.preview(BEAST, UploadFile(b"x", "a.png", "image/png"), md, {})
        self.assertEqual(preview["requests"][0]["fields"]["image[description]"], "**Hi**")

    def test_dtext_sites_get_text_unchanged(self):
        from platforms import danbooru, e621ng
        md = {"sources": [], "description": "[b]Hi[/b]",
              "e621ng": {"tags": "a b c d", "rating": "s"},
              "danbooru": {"tags": "a", "rating": "g"}}
        data, _ = e621ng.build_form(UploadFile(b"x", "a.png", "image/png"), md, {})
        self.assertEqual(data["upload[description]"], "[b]Hi[/b]")
        post = danbooru.build_post_form(md, {}, 1)
        self.assertEqual(post["post[artist_commentary][original_description]"], "[b]Hi[/b]")


SAMPLE = ("Intro [i]x[/i]\n\n[section=Tech Talk] Made locally.\nMore.[/section]\n\n"
          "[section]Untitled[/section]")


class SectionTests(unittest.TestCase):
    def test_markdown_sections(self):
        self.assertEqual(dtext_to_markdown(SAMPLE),
                         "Intro *x*\n\n**Tech Talk**\n\nMade locally.\nMore.\n\nUntitled")

    def test_danbooru_sections(self):
        self.assertEqual(dtext_for_danbooru(SAMPLE),
                         "Intro [i]x[/i]\n\n[expand=Tech Talk]\nMade locally.\nMore.\n[/expand]\n\n"
                         "[expand]\nUntitled\n[/expand]")

    def test_expanded_is_treated_as_a_normal_section(self):
        self.assertEqual(dtext_for_danbooru("[section,expanded=T]a[/section]"),
                         "[expand=T]\na\n[/expand]")
        self.assertEqual(dtext_to_markdown("[SECTION,EXPANDED=T]a[/SECTION]"), "**T**\n\na")

    def test_section_sharing_a_line_gets_its_own_lines(self):
        self.assertEqual(dtext_to_markdown("before [section=T]a[/section] after"),
                         "before\n\n**T**\n\na\n\nafter")
        self.assertEqual(dtext_for_danbooru("before [section=T]a[/section] after"),
                         "before\n[expand=T]\na\n[/expand]\nafter")

    def test_nested_sections(self):
        self.assertEqual(dtext_for_danbooru("[section=A]x [section=B]y[/section][/section]"),
                         "[expand=A]\nx\n[expand=B]\ny\n[/expand]\n[/expand]")
        self.assertEqual(dtext_to_markdown("[section=A]x [section=B]y[/section][/section]"),
                         "**A**\n\nx\n\n**B**\n\ny")

    def test_unclosed_and_code_left_as_typed(self):
        for text in ("[section=T]never closed", "[/section] stray", "[section=T"):
            with self.subTest(text=text):
                self.assertEqual(dtext_to_markdown(text), text)
                self.assertEqual(dtext_for_danbooru(text), text)
        code = "[code][section=T]a[/section][/code]"
        self.assertEqual(dtext_for_danbooru(code), code)
        self.assertEqual(dtext_to_markdown(code), "`[section=T]a[/section]`")


class BeastForgeSectionTests(unittest.TestCase):
    """BeastForge has [section] boxes (its Markdown syntax page, 2026-11): they're kept."""

    def kept(self, text):
        return dtext_to_markdown(text, sections=True)

    def test_sections_kept_with_their_body_converted(self):
        self.assertEqual(self.kept(SAMPLE),
                         "Intro *x*\n\n[section=Tech Talk]\nMade locally.\nMore.\n[/section]\n\n"
                         "[section]\nUntitled\n[/section]")
        self.assertEqual(self.kept("[section=T][b]bold[/b] h2. not a heading[/section]"),
                         "[section=T]\n**bold** h2. not a heading\n[/section]")

    def test_expanded_becomes_open(self):
        self.assertEqual(self.kept("[SECTION,EXPANDED=T]a[/SECTION]"), "[section,open=T]\na\n[/section]")
        # The page shows the open form only with a title: BeastForge's default header is used.
        self.assertEqual(self.kept("[section,expanded]a[/section]"), "[section,open=Details]\na\n[/section]")

    def test_own_lines_and_nesting(self):
        self.assertEqual(self.kept("before [section=T]a[/section] after"),
                         "before\n\n[section=T]\na\n[/section]\n\nafter")
        self.assertEqual(self.kept("[section=A]x [section=B]y[/section][/section]"),
                         "[section=A]\nx\n\n[section=B]\ny\n[/section]\n[/section]")

    def test_unclosed_and_code_left_as_typed(self):
        for text in ("[section=T]never closed", "[/section] stray", "[section=T"):
            with self.subTest(text=text):
                self.assertEqual(self.kept(text), text)
        self.assertEqual(self.kept("[code][section=T]a[/section][/code]"), "`[section=T]a[/section]`")

    def test_only_beastforge_keeps_sections(self):
        by_id = {d.id: d for d in DESTINATIONS}
        self.assertEqual({d.id for d in DESTINATIONS if d.markdown_sections}, {"beastforge"})
        md = {"sources": [], "description": "[section=T]a[/section]", "philomena": {"tags": "safe, a, b"}}
        image = UploadFile(b"x", "a.png", "image/png")
        sent = {dest: philomena.preview(by_id[dest], image, md, {})["requests"][0]["fields"]["image[description]"]
                for dest in ("beastforge", "tantabus")}
        self.assertEqual(sent, {"beastforge": "[section=T]\na\n[/section]", "tantabus": "**T**\n\na"})


class OtherConversionTests(unittest.TestCase):
    def test_markdown_extras(self):
        cases = {
            "x[sup]2[/sup] H[sub]2[/sub]O": "x^2^ H~2~O",
            '"Site":https://a.example/p.': "[Site](https://a.example/p).",
            '"Site":[https://a.example/p_(1)]': "[Site](https://a.example/p_(1))",
            '"Rel":/users stays': '"Rel":/users stays',
            "* one\n** two\n*** three": "* one\n  * two\n    * three",
            "[color=red]red[/color] and [color=#f00]hex[/color]": "red and hex",
            "`[b]kept[/b]` [b]bold[/b]": "`[b]kept[/b]` **bold**",
            "[b] spaced[/b] start": "** spaced** start",
        }
        for dtext, md in cases.items():
            with self.subTest(dtext=dtext):
                self.assertEqual(dtext_to_markdown(dtext), md)

    def test_danbooru_extras(self):
        cases = {
            "[color=red]red[/color]": "red",
            "x[sup]2[/sup] H[sub]2[/sub]O": "x2 H2O",
            "[b]b[/b] [spoiler]s[/spoiler] h2. t \"a\":https://a.example": "[b]b[/b] [spoiler]s[/spoiler] h2. t \"a\":https://a.example",
            "* one\n** two": "* one\n** two",
        }
        for dtext, out in cases.items():
            with self.subTest(dtext=dtext):
                self.assertEqual(dtext_for_danbooru(dtext), out)

    def test_null_characters_cannot_reach_placeholders(self):
        self.assertEqual(dtext_to_markdown("a\x000\x00b [code]c[/code]"), "a0b `c`")
        self.assertEqual(dtext_for_danbooru("a\x000\x00b"), "a0b")

    def test_markdown_section_is_its_own_paragraph(self):
        # One new line after [/section] is not enough in Markdown: the next text would join
        # the section's last paragraph.
        self.assertEqual(dtext_to_markdown("[section=T]body[/section]\nEnd"),
                         "**T**\n\nbody\n\nEnd")
        self.assertEqual(dtext_to_markdown("Start\n[section=T]body[/section]"),
                         "Start\n\n**T**\n\nbody")
        self.assertEqual(dtext_for_danbooru("[section=T]body[/section]\nEnd"),
                         "[expand=T]\nbody\n[/expand]\nEnd")

    def test_windows_line_endings(self):
        text = "Intro\r\n\r\n[section=T] a\r\nb [/section]\r\n\r\nEnd"
        self.assertEqual(dtext_to_markdown(text), "Intro\n\n**T**\n\na\nb\n\nEnd")
        self.assertEqual(dtext_for_danbooru(text), "Intro\n\n[expand=T]\na\nb\n[/expand]\n\nEnd")
        self.assertEqual(dtext_to_markdown("[quote]a\r\nb[/quote]"), "> a\n> b")

    def test_danbooru_commentary_is_converted(self):
        from platforms import danbooru
        md = {"sources": [], "description": "[section=T]a[/section]",
              "danbooru": {"tags": "a", "rating": "g"}}
        post = danbooru.build_post_form(md, {}, 1)
        self.assertEqual(post["post[artist_commentary][original_description]"],
                         "[expand=T]\na\n[/expand]")


if __name__ == "__main__":
    unittest.main()
