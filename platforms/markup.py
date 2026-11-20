"""Description conversion: DText (as typed) → each site's format.

The description is written in DText, the same syntax as blep.art's own form. blep.art and
floofgens receive it unchanged. The other sites get a one-way conversion on the server, so
Check before posting shows exactly what each site will receive:

- AIBooru (Danbooru DText): `dtext_for_danbooru()`. Danbooru understands nearly the same
  DText, except sections (it calls them [expand]) and [color], [sup], [sub].
- Pawbooru (Shimmie BBCode): `dtext_to_bbcode()`. The inline tags are the same; links,
  headings and sections are rewritten.
- BeastForge and Tantabus (Philomena Markdown): `dtext_to_markdown()`. The Markdown forms
  come from the Philomena toolbar on the sites' own upload pages: **bold**, *italics*,
  __underline__, ~~strike~~, ||spoiler||, ^sup^, ~sub~, `code`, "> " quotes, [text](url).
  Sections: BeastForge added collapsible sections in 2026-11 (its Markdown syntax page:
  [section], [section=Title], [section,open=Title]), so it gets them as typed, with
  "expanded" renamed "open" (`sections=True`). Tantabus doesn't list sections, so each one
  becomes a bold title line and its text.

Only common constructs are converted; anything else is left as typed. Text inside code is
never converted. Unmatched tags are left as typed.
"""

from __future__ import annotations

import re

_FLAGS = re.IGNORECASE | re.DOTALL

_CODE = re.compile(r"\[code\](.*?)\[/code\]", _FLAGS)
_BACKTICK = re.compile(r"`[^`\n]+`")
_PLACEHOLDER = re.compile("\x00(\\d+)\x00")

# [section], [section=Title], [section,expanded=Title]. The body may not contain another
# opening [section…] tag, so nested sections are converted innermost first. Spaces around
# the tags are part of the match, since the replacement goes on its own lines.
_SECTION = re.compile(r"[ \t]*\[section(?P<expanded>,expanded)?(?:=(?P<title>[^\]\n]*))?\]"
                      r"(?P<body>(?:(?!\[section[\]=,]).)*?)\[/section\][ \t]*", _FLAGS)
_DEFAULT_SECTION_TITLE = "Details"  # BeastForge's header for a section without a title
_COLOR = re.compile(r"\[color=[^\]\n]*\](.*?)\[/color\]", _FLAGS)
_QUOTE = re.compile(r"\[quote\](.*?)\[/quote\]", _FLAGS)
_HEADING = re.compile(r"^h([1-6])\.[ \t]*", re.IGNORECASE | re.MULTILINE)
_NESTED_LIST = re.compile(r"^(\*{2,})[ \t]+", re.MULTILINE)
_LINK_BRACKETED = re.compile(r'"([^"\n]+)":\[(https?://[^\]\s]+)\]', re.IGNORECASE)
_LINK_PLAIN = re.compile(r'"([^"\n]+)":(https?://[^\s<>"\]]+)', re.IGNORECASE)
_TRAILING_PUNCTUATION = ".,!?;:"

_MARKDOWN_INLINE = [  # (DText tag, Markdown marker)
    ("b", "**"),
    ("i", "*"),
    ("u", "__"),
    ("s", "~~"),
    ("spoiler", "||"),
    ("sup", "^"),
    ("sub", "~"),
]


def _tag(tag: str):
    return re.compile(rf"\[{tag}\](.*?)\[/{tag}\]", _FLAGS)


_MARKDOWN_RULES = [(_tag(tag), marker) for tag, marker in _MARKDOWN_INLINE]
_SUP_SUB = [_tag("sup"), _tag("sub")]


class _Protected:
    """Sets code aside (replaced by \\x00N\\x00) so later rules can't touch it."""

    def __init__(self) -> None:
        self.saved: list[str] = []

    def stash(self, value: str) -> str:
        self.saved.append(value)
        return f"\x00{len(self.saved) - 1}\x00"

    def restore(self, text: str) -> str:
        return _PLACEHOLDER.sub(lambda m: self.saved[int(m.group(1))], text)


def _clean(text: str) -> str:
    """Plain \\n line endings, and no NUL characters (they would clash with the placeholders)."""
    return text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")


def _replace_sections(text: str, build, gap: str) -> str:
    """Replace every closed section, innermost first. build(title, body, expanded) →
    replacement.

    A section is a block, so the replacement is separated from any text before and after it by
    at least `gap` (new lines): only the missing new lines are added.
    """
    def replace(m) -> str:
        text_before, text_after = m.string[:m.start()], m.string[m.end():]
        before = after = ""
        if text_before:
            have = len(text_before) - len(text_before.rstrip("\n"))
            before = gap[min(have, len(gap)):]
        if text_after:
            have = len(text_after) - len(text_after.lstrip("\n"))
            after = gap[min(have, len(gap)):]
        return before + build((m["title"] or "").strip(), m["body"].strip(),
                              bool(m["expanded"])) + after

    for _ in range(50):  # nesting deeper than this is left as typed
        text, count = _SECTION.subn(replace, text)
        if not count:
            break
    return text


def _md_code(match) -> str:
    body = match.group(1)
    if "\n" in body:
        return "```\n" + body.strip("\n") + "\n```"
    return f"`{body}`"


def _md_quote(match) -> str:
    lines = match.group(1).strip("\n").split("\n")
    return "\n".join("> " + line if line else ">" for line in lines)


def _md_section(title: str, body: str, _expanded: bool = False) -> str:
    return f"**{title}**\n\n{body}" if title else body


def _kept_section(protected: _Protected):
    """BeastForge: the section stays a section, its tags on their own lines. The tags are set
    aside (like code) so the next round doesn't take them for sections again, and the body is
    still converted to Markdown."""
    def build(title: str, body: str, expanded: bool) -> str:
        if expanded:
            opening = f"[section,open={title or _DEFAULT_SECTION_TITLE}]"
        else:
            opening = f"[section={title}]" if title else "[section]"
        return protected.stash(opening) + "\n" + body + "\n" + protected.stash("[/section]")
    return build


def _md_link(text: str, url: str) -> str:
    return "[" + text.replace("[", "\\[").replace("]", "\\]") + f"]({url})"


def _plain_link(build):
    """A replacement for _LINK_PLAIN matches that uses build(text, url). Punctuation at the
    end of the address (a full stop ending the sentence) stays outside the link."""
    def replace(match) -> str:
        url = match.group(2)
        stripped = url.rstrip(_TRAILING_PUNCTUATION)
        return build(match.group(1), stripped) + url[len(stripped):]
    return replace


def dtext_to_markdown(text: str, sections: bool = False) -> str:
    """DText → Philomena Markdown (BeastForge, Tantabus). With sections=True (BeastForge),
    sections are kept as [section] tags; otherwise each becomes a bold title and its text."""
    if not text:
        return ""
    text = _clean(text)
    code = _Protected()
    text = _CODE.sub(lambda m: code.stash(_md_code(m)), text)
    text = _BACKTICK.sub(lambda m: code.stash(m.group(0)), text)

    text = _replace_sections(text, _kept_section(code) if sections else _md_section, "\n\n")
    text = _COLOR.sub(lambda m: m.group(1), text)
    # Nested list items before bold: a converted "**bold**" must not look like a list.
    text = _NESTED_LIST.sub(lambda m: "  " * (len(m.group(1)) - 1) + "* ", text)
    text = _LINK_BRACKETED.sub(lambda m: _md_link(m.group(1), m.group(2)), text)
    text = _LINK_PLAIN.sub(_plain_link(_md_link), text)
    for pattern, marker in _MARKDOWN_RULES:
        text = pattern.sub(lambda m, mk=marker: f"{mk}{m.group(1)}{mk}", text)
    text = _HEADING.sub(lambda m: "#" * int(m.group(1)) + " ", text)
    text = _QUOTE.sub(_md_quote, text)
    return code.restore(text)


def _danbooru_section(title: str, body: str, _expanded: bool = False) -> str:
    opening = f"[expand={title}]" if title else "[expand]"
    return f"{opening}\n{body}\n[/expand]"


def dtext_for_danbooru(text: str) -> str:
    """blep.art DText → Danbooru DText (AIBooru artist commentary)."""
    if not text:
        return ""
    text = _clean(text)
    code = _Protected()
    text = _CODE.sub(lambda m: code.stash(m.group(0)), text)

    text = _replace_sections(text, _danbooru_section, "\n")
    text = _COLOR.sub(lambda m: m.group(1), text)
    for pattern in _SUP_SUB:
        text = pattern.sub(lambda m: m.group(1), text)
    return code.restore(text)


# ---------------------------------------------------------------------------- Shimmie BBCode
# Pawbooru (Shimmie 2) formats descriptions with BBCode. Its formatting help lists [b], [i],
# [u], [s], [sup], [sub], [spoiler], [code], [quote], [h1]–[h4], [url=…]…[/url] and lists, so
# the DText inline tags pass through unchanged; links, headings and sections are rewritten.

def _bb_section(title: str, body: str, _expanded: bool = False) -> str:
    return f"[b]{title}[/b]\n{body}" if title else body


def _bb_link(text: str, url: str) -> str:
    return f"[url={url}]{text}[/url]"


_HEADING_LINE = re.compile(r"^h([1-6])\.[ \t]*(.*)$", re.IGNORECASE | re.MULTILINE)


def dtext_to_bbcode(text: str) -> str:
    """DText → Shimmie BBCode (Pawbooru)."""
    if not text:
        return ""
    text = _clean(text)
    code = _Protected()
    text = _CODE.sub(lambda m: code.stash(m.group(0)), text)

    text = _replace_sections(text, _bb_section, "\n")
    text = _COLOR.sub(lambda m: m.group(1), text)
    text = _LINK_BRACKETED.sub(lambda m: _bb_link(m.group(1), m.group(2)), text)
    text = _LINK_PLAIN.sub(_plain_link(_bb_link), text)
    # Shimmie has [h1]–[h4]; smaller DText headings become [h4].
    text = _HEADING_LINE.sub(
        lambda m: f"[h{min(int(m.group(1)), 4)}]{m.group(2).strip()}[/h{min(int(m.group(1)), 4)}]",
        text)
    return code.restore(text)
