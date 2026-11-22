"""The app's settings file, settings.toml in the per-user folder (paths.py): Auto-Tag's
settings ([auto_tag]), tag suggestions ([suggestions]: on or off, how many, colours) and
the tag boxes ([tag_boxes]: highlighted tags on or off).

The app writes the file with every default (TEMPLATE) when it starts and there is none, so
there is always a file to edit. A missing file, a missing section or a missing line means the
defaults. A mistake (unknown setting, wrong type, out of range, not valid TOML) stops the app
at startup with one line naming the setting, as a bad MBU_PORT does. Messages name the file,
never its full path (it contains the user's account name).
"""
from __future__ import annotations

import logging
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from tagger import paths

_AGAIN = "Change or remove it, then start the app again."
# The furry tagger's presets, most tags first (tagger/hydra_presets.json; balanced is tags.json).
FURRY_PRESETS = ("balanced", "careful", "moderate", "strict")
log = logging.getLogger("mbu.settings")


class SettingsError(Exception):
    """A settings.toml problem; the message is one line, safe to print."""


@dataclass(frozen=True)
class Settings:
    furry_threshold: str | float = "balanced"
    anime_general_threshold: float = 0.35
    anime_character_threshold: float = 0.85
    max_new_tags: int = 200
    exclude_tags: tuple[str, ...] = field(default_factory=tuple)
    unload_after_minutes: int = 10
    models_folder: str | None = None
    suggestions_enabled: bool = True
    suggestions_shown: int = 10
    suggestions_colors: bool = True
    highlight_tags: bool = True


# What the app writes when there's no settings file. Every value is the default, so the file
# changes nothing until it's edited. The README shows the same lines (tests check both).
TEMPLATE = """# MultiBooruUploader settings. Change a value, save this file, then start the app again.
# The values shown are the defaults. If a value is wrong, the app says which one and stops,
# so you can fix it. Delete this file to go back to the defaults; the app writes it again.

[auto_tag]
furry_threshold = "balanced"       # or "careful", "moderate", "strict": fewer tags, each
                                   # more certain; or one number for every tag, 0.05 to 0.95
anime_general_threshold = 0.35     # 0.05 to 0.95; lower adds more, less certain tags
anime_character_threshold = 0.85   # 0.05 to 0.95
max_new_tags = 200                 # 1 to 300
exclude_tags = []                  # tags never to add, e.g. ["simple_background"]
unload_after_minutes = 10          # 1 to 1440
# models_folder = "D:/MultiBooruUploader models"   # keep the taggers somewhere else

[suggestions]
enabled = true                     # false: no tag suggestions as you type, nothing is sent
max_shown = 10                     # 1 to 20 per tag box (each site sends up to 10)
colors = true                      # false: no colors for the kind of tag (suggestions' dots,
                                   # highlighted tags)

[tag_boxes]
highlight = true                   # false: plain tag boxes, no box drawn around each tag
"""


def _number(key: str, value, low: float, high: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
        raise SettingsError(f"{paths.SETTINGS_FILE}: {key} must be a number from {low:g} to "
                            f"{high:g} (it is {_show(value)}). {_AGAIN}")
    return float(value)


def _whole(key: str, value, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise SettingsError(f"{paths.SETTINGS_FILE}: {key} must be a whole number from {low} "
                            f"to {high} (it is {_show(value)}). {_AGAIN}")
    return value


def _show(value) -> str:
    text = repr(value)
    return text if len(text) <= 30 else text[:27] + "..."


def _furry_threshold(value) -> str | float:
    if isinstance(value, str):
        name = value.strip().lower()
        if name in FURRY_PRESETS:
            return name
        raise SettingsError(f'{paths.SETTINGS_FILE}: furry_threshold must be "balanced", '
                            f'"careful", "moderate" or "strict", or a number from 0.05 to 0.95 '
                            f"(it is {_show(value)}). {_AGAIN}")
    return _number("furry_threshold", value, 0.05, 0.95)


def _exclude_tags(value) -> tuple[str, ...]:
    if (not isinstance(value, list) or len(value) > 1000
            or not all(isinstance(t, str) and t.strip() and len(t) <= 200 for t in value)):
        raise SettingsError(f"{paths.SETTINGS_FILE}: exclude_tags must be a list of tags in "
                            f'quotes, for example ["simple_background"]. {_AGAIN}')
    # Compared like the page compares tags: case and underscores/spaces don't matter.
    return tuple(dict.fromkeys(t.strip().lower().replace(" ", "_") for t in value))


def _models_folder(value) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SettingsError(f"{paths.SETTINGS_FILE}: models_folder must be a folder path in "
                            f"quotes. {_AGAIN}")
    return value.strip()


def _yes_no(key: str, value) -> bool:
    if not isinstance(value, bool):
        raise SettingsError(f"{paths.SETTINGS_FILE}: {key} must be true or false, without "
                            f"quotes (it is {_show(value)}). {_AGAIN}")
    return value


_AUTO_TAG = {
    "furry_threshold": _furry_threshold,
    "anime_general_threshold": lambda v: _number("anime_general_threshold", v, 0.05, 0.95),
    "anime_character_threshold": lambda v: _number("anime_character_threshold", v, 0.05, 0.95),
    "max_new_tags": lambda v: _whole("max_new_tags", v, 1, 300),
    "exclude_tags": _exclude_tags,
    "unload_after_minutes": lambda v: _whole("unload_after_minutes", v, 1, 1440),
    "models_folder": _models_folder,
}
# Each section: its settings, as {name in the file: (field of Settings, check)}.
_SECTIONS = {
    "auto_tag": {key: (key, check) for key, check in _AUTO_TAG.items()},
    "suggestions": {
        "enabled": ("suggestions_enabled", lambda v: _yes_no("enabled", v)),
        "max_shown": ("suggestions_shown", lambda v: _whole("max_shown", v, 1, 20)),
        "colors": ("suggestions_colors", lambda v: _yes_no("colors", v)),
    },
    "tag_boxes": {
        "highlight": ("highlight_tags", lambda v: _yes_no("highlight", v)),
    },
}
_SECTION_NAMES = " or ".join(f"[{name}]" for name in _SECTIONS)


def parse(text: str) -> Settings:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        # The decoder's message gives the line and column, never a path.
        raise SettingsError(f"{paths.SETTINGS_FILE} isn't valid TOML ({exc}). {_AGAIN}") from None
    values = {}
    for name, section in data.items():
        known = _SECTIONS.get(name)
        if known is None:
            raise SettingsError(f"{paths.SETTINGS_FILE}: unknown section or setting {_show(name)}"
                                f" (settings go under {_SECTION_NAMES}). {_AGAIN}")
        if not isinstance(section, dict):
            raise SettingsError(f"{paths.SETTINGS_FILE}: [{name}] must be a section. {_AGAIN}")
        for key, value in section.items():
            if key not in known:
                raise SettingsError(f"{paths.SETTINGS_FILE}: unknown setting {_show(key)} in "
                                    f"[{name}]. {_AGAIN}")
            field_name, check = known[key]
            values[field_name] = check(value)
    return Settings(**values)


def load(path: Path | None = None) -> Settings:
    """The settings, or the defaults when there's no file."""
    path = path or paths.settings_path()
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return Settings()
    except OSError:
        raise SettingsError(f"{paths.SETTINGS_FILE} couldn't be read. {_AGAIN}") from None
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise SettingsError(f"{paths.SETTINGS_FILE} isn't saved as UTF-8 text. {_AGAIN}") from None
    return parse(text)


def ensure_file(path: Path | None = None) -> bool:
    """Write TEMPLATE when there's no settings file, so there is one to edit. Never replaces a
    file. True if it wrote one; a folder or file that can't be written is left as it is (the
    defaults apply), since the app works without it."""
    path = path or paths.settings_path()
    if path.exists():
        return False
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8") as f:  # this system's line endings
            f.write(TEMPLATE)
    except OSError:  # includes a file appearing meanwhile, or a file where the folder goes
        log.warning("%s couldn't be written in your MultiBooruUploader folder; the defaults "
                    "apply.", paths.SETTINGS_FILE)  # no path: it contains the account name
        return False
    return True
