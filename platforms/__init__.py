"""Configured destinations, in upload order.

To add another site on a supported engine, add one Destination entry.
"""

import os
from urllib.parse import urlparse

from . import danbooru, e621ng, philomena, shimmie
from .base import Destination, KindRule, UploadFile, make_result

FURRY_AND_PONY = "Furry & Pony"

# MBU_AIBOORU_URL can point the AIBooru adapter at another Danbooru site, for example
# https://testbooru.donmai.us (Danbooru's public test site), for a dry run. Only https is
# accepted.
AIBOORU_DEFAULT = "https://aibooru.online"
_aibooru_url = os.environ.get("MBU_AIBOORU_URL", AIBOORU_DEFAULT).strip().rstrip("/")
if urlparse(_aibooru_url).scheme != "https" or not urlparse(_aibooru_url).netloc:
    _aibooru_url = AIBOORU_DEFAULT
_aibooru_name = ("AIBooru" if _aibooru_url == AIBOORU_DEFAULT
                 else f"AIBooru (test: {urlparse(_aibooru_url).netloc})")


def _hooks(module):
    """upload / preview / check_login callables from an adapter module."""
    return {"upload": module.upload, "preview": module.preview,
            "check_login": module.check_login}


DESTINATIONS = [
    Destination(id="blep", name="blep.art", base_url="https://blep.art",
                family="e621ng", needs_username=True,
                **_hooks(e621ng),
                description=FURRY_AND_PONY, icon="blep.svg",
                api_key_help="Create one on your API keys page.",
                api_key_url="https://blep.art/api_keys",
                tag_guide_url="https://blep.art/help/tags",
                rating_guide_url="https://blep.art/help/ratings",
                file_types=e621ng.FILE_TYPES, **e621ng.FILE_LIMITS, supports_parent=True),
    Destination(id="floofgens", name="floofgens", base_url="https://floofgens.net",
                family="e621ng", needs_username=True,
                **_hooks(e621ng),
                description=FURRY_AND_PONY, icon="floofgens.svg",
                api_key_help="Create one on your API keys page.",
                api_key_url="https://floofgens.net/api_keys",
                tag_guide_url="https://floofgens.net/help/tags",
                rating_guide_url="https://floofgens.net/help/ratings",
                file_types=e621ng.FILE_TYPES, **e621ng.FILE_LIMITS, supports_parent=True),
    Destination(id="beastforge", name="BeastForge", base_url="https://www.beastforge.org",
                family="philomena", needs_username=False,
                **_hooks(philomena),
                description=FURRY_AND_PONY, icon="beastforge.png",
                api_key_help="Shown in your account settings.",
                api_key_url="https://www.beastforge.org/registrations/edit",
                tag_help="Needs a body-type tag (anthro, feral, human, humanoid, "
                         "semi-anthro, taur, zero pictured) and creator:name (or creator "
                         "needed). OCs: oc:name (owner).",
                tag_warnings=(("body-type", philomena.BODY_TYPE_TAGS),),
                # Its Tag Help lists creator:name, or creator needed, among the tags to add.
                required_kinds=(KindRule(
                    "artist", "creator",
                    "no creator tag. Add creator:name, or creator needed if unknown.",
                    tags=("creator needed",), prefixed=True),),
                tag_guide_url="https://www.beastforge.org/pages/tags",
                rating_guide_url="https://www.beastforge.org/pages/tags",
                file_types=philomena.FILE_TYPES, supports_anonymous=True,
                markdown_sections=True),
    Destination(id="tantabus", name="Tantabus", base_url="https://tantabus.ai",
                family="philomena", needs_username=False,
                **_hooks(philomena),
                description="Pony Only", icon="tantabus.svg",
                api_key_help="Shown in your account settings.",
                api_key_url="https://tantabus.ai/registrations/edit",
                tag_help="Pony content only. Add creator:name (the AI image's creator) "
                         "and one of ai generated, ai composition or ai assisted.",
                # Its Tag Guidelines: creator:name for an AI image's creator, artist:name for an
                # original non-AI artist, artist needed when unknown; "whenever known/possible".
                required_kinds=(KindRule(
                    "artist", "creator",
                    "no creator or artist tag. Add creator:name for the AI image's creator, "
                    "artist:name for an original artist, or artist needed if unknown.",
                    tags=("artist needed",), prefixed=True),),
                tag_guide_url="https://tantabus.ai/pages/tags",
                rating_guide_url="https://tantabus.ai/pages/tags",
                file_types=philomena.FILE_TYPES, supports_anonymous=True),
    Destination(id="pawbooru", name="Pawbooru", base_url="https://pawbooru.org",
                family="shimmie", needs_username=True,
                **_hooks(shimmie),
                description="Furry, Pony & Some Anime", icon="pawbooru.png",
                uses_password=True,
                api_key_help="Pawbooru has no API keys, so this is your account password.",
                tag_help="Categories are part of the tag: artist:name (every artist), "
                         "character:name, species:fox, copyright:name. Include any contentious "
                         "content. Humans and demi-humans (anything not furry) need the human "
                         "tag.",
                # Its Tagging Guidelines: "All artists/directors must be tagged with
                # artist:name"; no tag for an unknown artist.
                required_kinds=(
                    KindRule("artist", "artist",
                             "no artist tag. The site asks for artist:name for every artist.",
                             prefixed=True),
                    # "All characters must be identified if possible and tagged with
                    # character:name" (Tagging Guidelines).
                    KindRule("character", "character",
                             "no character tag. If the image shows a known character, add "
                             "character:name.",
                             prefixed=True, clues=True),
                ),
                # One wiki page; its rating section is unfinished (2026-11-19), so it is linked
                # as the tagging guidelines only.
                tag_guide_url="https://pawbooru.org/wiki/Tagging%20Guidelines",
                file_types=shimmie.FILE_TYPES, supports_parent=True),
    # Last: the slowest site (two requests plus polling), so it never delays the others.
    Destination(id="aibooru", name=_aibooru_name, base_url=_aibooru_url,
                family="danbooru", needs_username=True,
                **_hooks(danbooru),
                description="Anime, Anime Furries & Anime Ponies", icon="aibooru.png",
                api_key_help="Generate it on your profile page (Generate API key).",
                api_key_url=_aibooru_url + "/profile",
                tag_help="Anime style only. Include an artist tag (your own generations: "
                         "self-upload and artist:<your AIBooru name>), characters (or "
                         "original), copyright, hair, eye and outfit tags, and the AI model "
                         "(novelai). About 20 general tags is usual. A source is required "
                         "unless it's your own image.",
                required_kinds=(
                    KindRule("artist", "artist",
                             "no artist tag, which the site requires. Add artist:name, or for "
                             "your own generations, self-upload and artist:<your AIBooru name>."),
                    # howto:tag: "All featured characters must be positively identified";
                    # original for art not based on established works. original only quiets
                    # the gentle note: a character another box names is still asked for.
                    KindRule("character", "character",
                             "no character tag. If the image shows a known character, add it, "
                             "or original if it's your own.",
                             tags=("original",), clues=True),
                ),
                tag_guide_url=_aibooru_url + "/wiki_pages/howto:tag",
                rating_guide_url=_aibooru_url + "/wiki_pages/howto:rate",
                file_types=danbooru.FILE_TYPES, supports_parent=True),
]

# Display and validation order of the engine groups.
FAMILY_MODULES = {"e621ng": e621ng, "philomena": philomena, "shimmie": shimmie,
                  "danbooru": danbooru}

__all__ = ["DESTINATIONS", "FAMILY_MODULES", "Destination", "UploadFile", "danbooru",
           "e621ng", "make_result", "philomena", "shimmie"]
