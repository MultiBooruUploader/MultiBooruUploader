#!/bin/sh
# Starts MultiBooruUploader and opens it in your browser (Linux and macOS).
# First run: creates the app's own Python environment (.venv) with the best Python found,
# or, if none is installed, offers to download one (python-download.txt; it asks first).
# Every run: installs any missing requirements. Other Python projects aren't affected.
# Press Ctrl+C (or close the terminal) to stop the app.
cd "$(dirname "$0")" || exit 1

# The Pythons to look for, best first (3.14 is recommended). 3.11 is the oldest the app
# runs on.
PYTHONS="python3.14 python3.13 python3.12 python3.11 python3"

version_ok() {
    "$1" -I -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' >/dev/null 2>&1
}

fail() {
    echo
    echo "Setup failed. The reason is shown above. If it stopped partway through the first"
    echo "setup, delete the .venv folder and try again. (On Debian and Ubuntu, the venv"
    echo "package for your Python is needed too, for example python3-venv.)"
    exit 1
}

# The per-user MultiBooruUploader folder (the same one the app uses, beside Auto-Tag's files).
data_dir() {
    if [ "$(uname -s)" = Darwin ]; then
        echo "$HOME/Library/Application Support/MultiBooruUploader"
    else
        case "${XDG_DATA_HOME:-}" in
            /*) echo "$XDG_DATA_HOME/MultiBooruUploader" ;;
            *) echo "$HOME/.local/share/MultiBooruUploader" ;;
        esac
    fi
}

# This computer's line in python-download.txt: the archive's address and SHA-256, and the
# folder it goes in.
pinned_python() {
    case "$(uname -s)" in Darwin) os=macos ;; Linux) os=linux ;; *) return 1 ;; esac
    case "$(uname -m)" in x86_64|amd64) arch=x86_64 ;; arm64|aarch64) arch=arm64 ;; *) return 1 ;; esac
    [ -f python-download.txt ] || return 1
    line=$(tr -d '\r' < python-download.txt |
           awk -v o="$os" -v a="$arch" '$1 == o && $2 == a { print; exit }')
    [ -n "$line" ] || return 1
    # shellcheck disable=SC2086  # the line's five columns, split on purpose
    set -- $line
    PIN_SIZE=$3
    PIN_SHA=$4
    PIN_URL=$5
    PIN_DIR="$(data_dir)/python/$(printf %s "$PIN_SHA" | cut -c1-12)"
    # Each start downloads into a folder of its own, so two terminals don't share one.
    PIN_PART="$PIN_DIR.partial.$$"
}

fetch_failed() {
    echo
    case "$1" in
        connection)
            echo "Python couldn't be downloaded. Check the internet connection and run start.sh"
            echo "again, or install Python yourself: README.md shows how." ;;
        contents)
            echo "The downloaded Python didn't match its expected contents, so it wasn't used and"
            echo "nothing was installed. Try again later or from another network, or install"
            echo "Python yourself: README.md shows how." ;;
        *)
            echo "The downloaded Python couldn't be set up, so it wasn't used. Run start.sh"
            echo "again, or install Python yourself: README.md shows how." ;;
    esac
    # Only this download's own folder is ever removed here.
    rm -rf "$PIN_PART"
    exit 1
}

# No suitable Python is installed: offer the one pinned in python-download.txt. It is
# checked against its SHA-256 before it's unpacked, and nothing outside its own folder
# changes (no administrator rights, no system files, no shell settings).
fetch_python() {
    pinned_python || return 1
    [ -t 0 ] || return 1    # only when someone can answer
    if ! command -v curl >/dev/null 2>&1 && ! command -v wget >/dev/null 2>&1; then
        echo
        echo "Neither curl nor wget is installed, so Python can't be downloaded."
        return 1
    fi
    echo
    echo "No Python 3.11 or newer was found on this computer."
    echo "The app can download its own copy of Python 3.14 (about $((PIN_SIZE / 1000000 + 1)) MB, from the"
    echo "python-build-standalone project's releases on GitHub) into your user's"
    echo "MultiBooruUploader folder. It is checked before it's used, needs no administrator"
    echo "rights, and doesn't change the system or your other programs."
    echo "Or press Enter and install Python yourself (README.md shows how)."
    printf "Download Python now? [y/N] "
    read -r answer || return 1
    case "$answer" in [yY]*) ;; *) return 1 ;; esac
    # Only this download's own folders are ever removed here (an unusable earlier copy).
    [ -x "$PIN_DIR/bin/python3" ] || rm -rf "$PIN_DIR"
    mkdir -p "$PIN_PART" || fetch_failed other
    echo "Downloading Python..."
    archive="$PIN_PART/python.tar.gz"
    if command -v curl >/dev/null 2>&1; then
        # The pinned size caps the download, so nothing larger is ever written.
        curl -fL -# --proto '=https' --proto-redir '=https' --retry 2 --connect-timeout 30 \
            --max-filesize "$PIN_SIZE" -o "$archive" "$PIN_URL"
        status=$?
        # curl's 63: larger than the pinned size, so not the expected file.
        [ "$status" -ne 63 ] || fetch_failed contents
        [ "$status" -eq 0 ] || fetch_failed connection
    elif command -v wget >/dev/null 2>&1; then
        wget -q --show-progress --https-only -O "$archive" "$PIN_URL" ||
            wget -q --https-only -O "$archive" "$PIN_URL" || fetch_failed connection
    fi
    [ "$(wc -c < "$archive" | tr -d ' ')" = "$PIN_SIZE" ] || fetch_failed contents
    if command -v sha256sum >/dev/null 2>&1; then
        got=$(sha256sum "$archive" | cut -d' ' -f1)
    else
        got=$(shasum -a 256 "$archive" | cut -d' ' -f1)
    fi
    [ "$got" = "$PIN_SHA" ] || fetch_failed contents
    tar -xzf "$archive" -C "$PIN_PART" || fetch_failed other
    version_ok "$PIN_PART/python/bin/python3" || fetch_failed other
    # Another terminal may have finished first.
    [ -x "$PIN_DIR/bin/python3" ] || mv "$PIN_PART/python" "$PIN_DIR" || fetch_failed other
    rm -rf "$PIN_PART"
    echo "Python is ready."
    PY="$PIN_DIR/bin/python3"
}

if [ -d .venv ]; then
    # An environment made earlier must use a supported Python that is still installed.
    # It is never deleted or replaced here: it's the user's to remove.
    if ! version_ok .venv/bin/python; then
        echo
        echo "The .venv folder here was made with a Python older than 3.11, or with a Python"
        echo "that is no longer installed, so the app can't use it. Nothing was changed."
        echo "To fix it: delete the .venv folder in this folder (or rename it, for example to"
        echo ".venv-old), then run start.sh again. Your saved logins are not in that folder."
        exit 1
    fi
else
    echo "Setting up for first use..."
    PY=""
    for candidate in $PYTHONS; do
        if command -v "$candidate" >/dev/null 2>&1 && version_ok "$candidate"; then
            PY=$candidate
            break
        fi
    done
    # Then a Python this script downloaded earlier, then offer to download one.
    if [ -z "$PY" ] && pinned_python && version_ok "$PIN_DIR/bin/python3"; then
        PY="$PIN_DIR/bin/python3"
    fi
    [ -n "$PY" ] || fetch_python
    if [ -z "$PY" ]; then
        echo
        echo "MultiBooruUploader needs Python 3.11 or newer; Python 3.14 is recommended."
        echo "Install it (README.md shows how), then run start.sh again. Other Python"
        echo "versions you have can stay installed."
        exit 1
    fi
    if [ "$PY" = "$PIN_DIR/bin/python3" ]; then
        echo "Using $("$PY" --version 2>&1) (downloaded by start.sh)."
    else
        echo "Using $("$PY" --version 2>&1) ($(command -v "$PY"))."
    fi
    "$PY" -m venv .venv || fail
fi
# Installs anything new in requirements.txt (quick when nothing is missing).
.venv/bin/python -m pip install -q --disable-pip-version-check -r requirements.txt || fail
# Auto-Tag's libraries aren't installed here: the app installs them into an environment of
# their own the first time someone uses Auto-Tag, after asking.

MBU_OPEN_BROWSER=1 exec .venv/bin/python app.py
