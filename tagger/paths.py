"""Where auto-tagging keeps its files: one per-user folder, shared by every copy of the app and
kept across app updates.

- Windows: %LOCALAPPDATA%\\MultiBooruUploader
- macOS:   ~/Library/Application Support/MultiBooruUploader
- Linux:   $XDG_DATA_HOME/MultiBooruUploader (normally ~/.local/share/MultiBooruUploader)

Inside: models/<model id>/<revision>/<files>, autotag-libraries/ (Auto-Tag's own Python
environment, runtime.py) and the optional settings.toml. The folder lives
under the user's profile, so its path is never shown in messages or logs (it contains the
user's account name); messages say "the models folder" instead.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_FOLDER = "MultiBooruUploader"
SETTINGS_FILE = "settings.toml"


def data_dir(environ=None, platform: str | None = None, home: Path | None = None) -> Path:
    """The per-user folder for this system (it may not exist yet)."""
    environ = os.environ if environ is None else environ
    platform = sys.platform if platform is None else platform
    home = Path.home() if home is None else home
    if platform.startswith("win"):
        base = environ.get("LOCALAPPDATA") or str(home / "AppData" / "Local")
        return Path(base) / APP_FOLDER
    if platform == "darwin":
        return home / "Library" / "Application Support" / APP_FOLDER
    base = environ.get("XDG_DATA_HOME", "").strip()
    # The XDG spec says to ignore a relative value.
    if not base.startswith("/"):
        base = str(home / ".local" / "share")
    return Path(base) / APP_FOLDER


def settings_path(root: Path | None = None) -> Path:
    return (root or data_dir()) / SETTINGS_FILE


def runtime_dir(root: Path | None = None) -> Path:
    """Where Auto-Tag's own Python environment lives (runtime.py). Always in the per-user
    folder, apart from the models (which the models_folder setting can move)."""
    return (root or data_dir()) / "autotag-libraries"


def models_dir(models_folder: str | None = None, root: Path | None = None) -> Path:
    """The models folder: the models_folder setting if given, else <data dir>/models."""
    if models_folder:
        return Path(models_folder).expanduser()
    return (root or data_dir()) / "models"
