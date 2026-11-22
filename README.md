<div align="center">

<img src="static/favicon.svg" alt="" width="72" height="72">

# MultiBooruUploader

**Upload an image to multiple booru sites at once.**

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Windows, macOS, Linux](https://img.shields.io/badge/runs%20on-Windows%20%7C%20macOS%20%7C%20Linux-555.svg)
[![Tests](https://github.com/MultiBooruUploader/MultiBooruUploader/actions/workflows/tests.yml/badge.svg)](https://github.com/MultiBooruUploader/MultiBooruUploader/actions/workflows/tests.yml)

</div>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/images/hero-dark.png">
    <img src=".github/images/hero.png" width="820"
         alt="The whole app on one page: a short intro, then the Image section with a sample landscape picture, a source link and a short description; below it the six sites in four groups, none selected yet; and at the bottom the Post Image, Check before posting and Start over buttons.">
  </picture>
</p>

Fill in one form, choose your sites, and press **Post Image**. MultiBooruUploader sends the
image, tags, rating, sources and description to each site in the format that site expects, and
shows you a link to every new post. It's a small app that runs on your own computer.

**Quick start**

1. Download the ZIP from the [Releases page](https://github.com/MultiBooruUploader/MultiBooruUploader/releases)
   and extract it ([details](#download-and-install)).
2. Start `start.bat` (Windows) or `start.sh` (macOS, Linux); the app opens in your browser.
3. Add an image, select your sites, add tags and press **Post Image** ([details](#using-it)).

## Contents

[Features](#features) · [Supported sites](#supported-sites) ·
[Download and install](#download-and-install) · [Using it](#using-it) · [Auto-Tag](#auto-tag) ·
[Saved logins and privacy](#saved-logins-and-privacy) · [Troubleshooting](#troubleshooting) ·
[Advanced settings](#advanced-settings) · [For developers](#for-developers) ·
[Reporting problems](#reporting-problems) · [License](#license)

## Features

- **One form, six sites.** Drag, paste or choose an image, then pick the sites to post to.
- **Each site gets its own format.** Tags, ratings and the description are converted for each
  site; one button copies your tags between the furry sites' tag boxes.
- **Duplicate checks.** If a site already has the image, you get a link to the existing post
  instead of a second copy, and sites you've posted to are deselected so you don't post twice by accident.
- **Tag suggestions as you type.** Matching tags from the sites you selected, with how often
  each is used and a colored dot for its kind (artist, character, species…), so you pick the
  names those sites actually use.
- **Highlighted tags.** Each finished tag gets a light box in its tag box, colored by its kind
  when the app knows it, so you can see where one tag ends and the next begins. Editing stays
  plain text.
- **Each site's tag rules, checked as you type.** The counter under each tag box says when
  there are too few tags, or when a tag a site asks for is missing, such as an artist or
  creator tag.
- **Auto-Tag (optional).** Suggests tags for your image with a tagger that runs on your own
  computer, and adds them after yours.
- **Check before posting.** Finds missing fields before anything is sent, and shows
  exactly what each site will receive.
- **Saved logins, kept safe.** Logins are saved only if you ask, in your computer's secure
  credential storage.
- **Runs only on your computer.** Your images and logins go nowhere except to the sites you
  select.
- **Light or dark.** Starts in your browser's theme; the sun and moon switch at the top
  changes it.
- **Simple setup.** No installer: extract the ZIP and start it. If your computer doesn't
  have Python (which the app needs), the app offers to download its own copy.

## Supported sites

| | Site | Content | Site software |
|---|---|---|---|
| <img src="static/icons/blep.svg" alt="" width="20"> | [blep.art](https://blep.art) | Furry & Pony | e621ng |
| <img src="static/icons/floofgens.svg" alt="" width="20"> | [floofgens](https://floofgens.net) | Furry & Pony | e621ng |
| <img src="static/icons/beastforge.png" alt="" width="20"> | [BeastForge](https://www.beastforge.org) | Furry & Pony | Philomena |
| <img src="static/icons/tantabus.svg" alt="" width="20"> | [Tantabus](https://tantabus.ai) | Pony Only | Philomena |
| <img src="static/icons/pawbooru.png" alt="" width="20"> | [Pawbooru](https://pawbooru.org) | Furry, Pony & Some Anime | Shimmie 2 |
| <img src="static/icons/aibooru.png" alt="" width="20"> | [AIBooru](https://aibooru.online) | Anime, Anime Furries & Anime Ponies | Danbooru |

All six sites have been tested with real uploads.

## Download and install

**What you need:** Windows, macOS or Linux · an account on each site you post to · 4 GB free
for Auto-Tag.

**1. Download.** Get the latest ZIP from the
[Releases page](https://github.com/MultiBooruUploader/MultiBooruUploader/releases).

- **Windows:** right-click the ZIP, choose **Properties**, check **Unblock** at the bottom (if
  it's there) and click **OK**, so Windows doesn't warn about or block the app. Then
  right-click the ZIP and choose **Extract All**.
- **macOS and Linux:** open the ZIP to extract it.

**2. Start the app.**

- **Windows:** double-click **`start.bat`** in the extracted folder.
- **macOS and Linux:** open Terminal, type `sh ` (with a space after it), drag `start.sh` from
  the extracted folder into the Terminal window, and press Enter.

The first start takes a minute and needs an internet connection. If your computer doesn't
have Python (the language the app is written in), the app offers to download a private copy
(about 25–40 MB): press **Y**. It needs no administrator rights and changes nothing else on
your computer.

Then the app opens in your browser. Keep the black command window open while you use it;
close it to stop the app.

**Updating.** When there's a new version, a notice at the top of the app's page links to it.
Download and extract the new ZIP the same way, then start the app from the new folder; you can delete
the old one. Your saved logins, settings and Auto-Tag's taggers carry over.

<details>
<summary><b>Installing Python yourself instead (optional)</b></summary>

If you'd rather use a Python installed the usual way, install Python 3.14 (it's free; 3.11 to
3.13 work too) before starting the app the first time. You can keep any other Python versions
you have: several can be installed side by side, and the app picks the best one itself.

- **Windows:** check whether it's installed: press the Windows key, type `cmd`, press Enter,
  then type `py --list` and press Enter. If a line shows `3.14`, you're done. Otherwise go to
  [python.org/downloads/windows](https://www.python.org/downloads/windows/), find the newest
  **Python 3.14** release (for example "Python 3.14.10"), click **Download Windows installer
  (64-bit)** under it, and open it. On its first screen, **check "Add python.exe to PATH"**
  at the bottom, then click **Install Now**. When it says the setup was successful, close it
  and any open Command Prompt windows.
- **macOS:** check by running `python3.14 --version` in Terminal. If it doesn't show
  `Python 3.14`, go to [python.org/downloads/macos](https://www.python.org/downloads/macos/),
  download the newest **Python 3.14** macOS installer, open it, and follow the steps. (Macs
  often come with an older `python3`; it can stay.)
- **Linux:** most current systems already have a Python the app can use: check with
  `python3 --version` (3.11 or newer is needed). On Debian and Ubuntu, also install the venv
  package: `sudo apt install python3 python3-venv`. If your system's Python is older, install
  a newer one from your system's packages (for example `python3.12`); the app looks for
  `python3.14` down to `python3.11` before `python3`.

The Python the app offers to download is a standard build of Python from the
[python-build-standalone](https://docs.astral.sh/python-build-standalone/) project. It's
checked against its exact expected contents before it's used.

</details>

<details>
<summary><b>Where the app keeps its files, and removing them</b></summary>

The app keeps the libraries it needs in the `.venv` folder inside its own folder, so your
other Python programs aren't affected. Everything else it downloads is in one folder for your
user, outside the app's folder, so it survives updates:

- **Windows:** `%LOCALAPPDATA%\MultiBooruUploader` (paste it into File Explorer's address bar)
- **macOS:** `~/Library/Application Support/MultiBooruUploader`
- **Linux:** `~/.local/share/MultiBooruUploader` (or `$XDG_DATA_HOME/MultiBooruUploader`)

In there:

- `python`: the Python the app downloaded, if it did (about 70 MB on disk). To remove it,
  close the app and delete this folder and the `.venv` folder in the app's folder; the next
  start sets up again.
- `models` and `autotag-libraries`: Auto-Tag's taggers and libraries (see
  [Auto-Tag](#auto-tag)).
- `settings.toml`: the app's settings, written with every default the first time the app
  starts (see [Settings file](#settings-file)).

To remove the app completely, first press **Forget** on each site card with a saved login
(saved logins are in your system's credential store, not in a folder; see
[Saved logins and privacy](#saved-logins-and-privacy)). Then delete the app's folder and this
folder.

</details>

## Using it

Posting takes five short steps; the sections below show each one in detail, for when you need
it.

1. [Add the image](#1-add-the-image-and-its-details): drag it onto the page, and add sources and
   a description if you like.
2. [Select the sites and log in](#2-select-the-sites-and-log-in): press **Save login** once, and
   it's there next time.
3. [Add tags and a rating](#3-add-tags-and-a-rating): one tag box for sites that share a tag
   format, with suggestions as you type. Optional: press **Auto-Tag** to have tags suggested
   for the image.
4. [Check before posting](#4-check-before-posting-optional) (optional): lists anything missing,
   without sending anything.
5. [Post](#5-post-and-read-the-results): press **Post Image** and confirm; each result links to
   the new post.

### 1. Add the image and its details

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/images/image-dark.png">
    <img src=".github/images/image.png" width="820"
         alt="The Image section: a sample landscape picture in the drop area with its file name, size and pixel size; a source link; and a two-line description with its formatting buttons and a 58 / 50,000 characters counter.">
  </picture>
</p>

Drag an image anywhere onto the page, paste one with **Ctrl+V** (**Cmd+V** on a Mac), or
click the drop area. You can add **sources** (links to where the image is from) and a
**description**, formatted with the buttons above the box.

<details>
<summary>More about the file, sources and description</summary>

- A preview shows the file size and pixel size. If a selected site doesn't accept that file
  type (for example webp on BeastForge or Tantabus), a warning appears.
- **Sources:** one box per link. **Add another source** adds a box (up to 10) and × removes
  one; pasting several lines fills several boxes. AIBooru and Pawbooru keep only the first
  source.
- **Description:** up to about 50,000 characters, with a counter (emoji and accented letters
  count as 2 to 4). The buttons add bold, italic, underline, strikethrough, headings,
  spoilers, code and quotes. **Preview** shows roughly how it will look; **Write** goes back
  to editing.
- The app converts the formatting for each site (blep.art, floofgens and AIBooru use DText,
  BeastForge and Tantabus Markdown, and Pawbooru BBCode). On AIBooru the description
  becomes the post's artist commentary.

</details>

### 2. Select the sites and log in

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/images/sites-dark.png">
    <img src=".github/images/sites.png" width="820"
         alt="The blep.art and floofgens group: blep.art is selected and shows its Username (example_user), a hidden API key, Parent Post ID, and the Check login and Save login buttons; floofgens is not selected. Below it, the empty tag box for both sites with its Auto-Tag button, the rating choices and the links to the sites' guides.">
  </picture>
</p>

Select each site to post to; its card asks for your login. Most sites use an **API key**: a
password-like code the site gives you for apps like this.

| Site | What to enter |
|---|---|
| blep.art, floofgens | Username and API key, created on the site's API keys page. |
| AIBooru | Username and API key, from your profile page. |
| BeastForge, Tantabus | API key, from your account settings. The username is optional. |
| Pawbooru | Username and **account password** (Pawbooru has no API keys yet). |

**Open page ↗** on each card opens the page that shows your API key. **Check login** tests the
login without uploading anything, and **Save login** keeps it for next time (see
[Saved logins and privacy](#saved-logins-and-privacy)).

<details>
<summary>More about the site cards</summary>

- The ↗ next to a site's name opens that site.
- **Show** next to an API key reveals it, so you can check a pasted key.
- blep.art, floofgens, Pawbooru and AIBooru have an optional **Parent Post ID**, for an image
  that's a variant or edit of an existing post on that site.
- BeastForge and Tantabus have **Post anonymously**, which hides your name (staff can still
  see it).
- On blep.art and floofgens, an API key given an expiration date stops working when it expires.
- The sites you select are remembered in this browser. After a post, adding a different
  image selects them again (see [step 5](#5-post-and-read-the-results)).

</details>

### 3. Add tags and a rating

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/images/tags-dark.png">
    <img src=".github/images/tags.png" width="820"
         alt="The tag box for blep.art and floofgens with an Auto-Tag button above it. Each finished tag inside has a light box around it: artist_name in orange as an artist, fox, mammal and canine in red as species, and the general tags in plain boxes. The last word, red, is still being typed and has no box yet. Under it, a row of ten suggestions with post counts, such as red_fox 98.2K and red_panda 12.1K, some with a colored dot for their kind; then Auto-tagging complete, 11 new tags added and 2 already there, with an Undo button; the rating choices with Safe selected; the site guides; and, as BeastForge is selected too, the Copy these tags to the BeastForge & Tantabus box button.">
  </picture>
</p>

Sites that use the same tag format share one tag box. Under each box you'll find:

- **Counter:** counts your tags as you type, and says when a tag a site asks for is missing
  (such as AIBooru's and Pawbooru's artist tag, or BeastForge's and Tantabus's creator tag).
- **Tagging help:** short notes on each site's tagging rules.
- **Site guides:** links to the sites' own pages about tags and ratings.

**Tag suggestions.** As you type a tag, matching tags from the selected sites appear under
the box (up to 10, from the third letter on), with how many posts use each and a colored dot
for its kind (general tags have none). Click one, or use the arrow keys and Enter, to replace
what you typed; Escape closes the row. Nothing is added unless you pick it.

**Highlighted tags.** Each finished tag in a tag box gets a light box drawn around it, so you
can see where one tag ends and the next begins. A tag split in two by a forgotten underscore,
or two tags run together by a forgotten comma, stands out right away. You still type, paste
and edit plain text as usual.

**What the colors mean.** The suggestions' dots and the tag boxes use the same colors:

- **Orange:** an artist (or creator). **Green:** a character. **Red:** a species.
  **Purple:** a copyright (a series or franchise).
- **No color:** a general tag, or a tag whose kind the app doesn't know yet.
- **Amber with a wavy underline:** check this tag. The counter under the box says why, for
  example `artist:` or `creator:` with no name after it.

<details>
<summary>More about tag suggestions</summary>

- **Other dots:** meta tags are gray and lore tags teal; AIBooru's AI-model tags get a gray
  ring. Hover over a suggestion to see its kind and exact post count. BeastForge and Tantabus
  don't say a tag's kind, so there only tags with a prefix such as `creator:` or `oc:` get a
  dot.
- **Notes:** a short note says why a tag matched when its name doesn't start with what you
  typed. *alias: …* means what you typed is another name for that tag; the site uses the tag
  shown. *close spelling*, *other name: …* and *short for: …* come from AIBooru.
- **Shared boxes:** in a box two sites share, the sites take turns.
- **Settings:** suggestions need an internet connection. To turn them off, show more or
  fewer, or turn off the dots, see [Settings file](#settings-file).

</details>

<details>
<summary>More about highlighted tags</summary>

- **When a tag gets its color:** once the app knows its kind, from a prefix, or from a
  suggestion or Auto-Tag since you opened the page. A name you paste that the app hasn't
  seen yet stays in a plain box. Colored tags are the ones **Copy these tags** rewrites for
  the other boxes.
- **The tag you're typing** gets its box once you finish it: with a space, or with a comma
  in the BeastForge & Tantabus box.
- **Rating tags** in the BeastForge & Tantabus box get an outline in their rating's color.
- **Settings:** to turn the boxes off, set `highlight = false` under `[tag_boxes]` in the
  [settings file](#settings-file). `colors = false` under `[suggestions]` keeps the boxes
  but drops the colors.

</details>

| Sites | Tag format | Rating |
|---|---|---|
| blep.art, floofgens | Space-separated, `multi_word_tags` with underscores; at least 4, and 10+ general tags expected | Safe, Questionable or Explicit |
| AIBooru | Space-separated, Danbooru style (`1girl`, `solo`); 10+ general tags, an artist tag, characters (or `original`) and the AI model used | General, Sensitive, Questionable or Explicit |
| Pawbooru | Space-separated; categories are part of the tag (`artist:name` for every artist, `character:name`, `species:fox`) | Safe, Questionable or Explicit |
| BeastForge, Tantabus | Comma-separated, spaces allowed; at least 3, and a `creator:name` tag (or `creator needed` / `artist needed`) | A rating tag: `safe`, `suggestive`, `questionable`, `explicit`, `semi-grimdark`, `grimdark` or `grotesque` |

For BeastForge and Tantabus, the **Rating** checkboxes under the tag box add the rating tags
for you and won't let you pick a mix the sites reject. If you type rating tags that can't go
together, such as `safe` and `explicit`, the counter says so and marks them in amber.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/images/tags-beastforge-dark.png">
    <img src=".github/images/tags-beastforge.png" width="820"
         alt="The tag box for BeastForge and Tantabus with comma-separated tags, each in its own light box: safe outlined in green as the rating, creator:artist name in orange, oc:sunny in green as a character, and the other tags in plain boxes. Under it, the counter says 9 tags; then each site's tagging rules, and the rating checkboxes with Safe selected.">
  </picture>
</p>

When you post to furry sites with different tag formats, the **Copy these tags to …** button
under the rating converts your tags and rating into the other boxes' formats. It appears once
you've selected furry sites with different tag boxes. AIBooru uses anime-style tags, which differ
from the furry sites', so tags aren't copied to or from its box; its **Auto-Tag** suggests
anime-style tags instead.

> [!TIP]
> When the app knows a tag's kind, **Copy these tags to …** gives it the other site's prefix
> (for example, `creator:name` becomes `artist:name`). Check site-specific tags afterward.
> Tags you paste yourself stay as they are.

The **Auto-Tag** button above each tag box, at the right, suggests tags for the image; see
[Auto-Tag](#auto-tag).

### 4. Check before posting (optional)

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/images/check-dark.png">
    <img src=".github/images/check.png" width="820"
         alt="Two moments. First, a red box listing what to fix: choose a rating for blep.art, blep.art needs at least 4 tags, and BeastForge needs its API key; under it the Post Image to 2 sites, Check before posting and Start over buttons. Then, after fixing them and pressing Check before posting again, a green box: Everything's filled in. You're ready to post to blep.art and BeastForge. Under it, a closed Technical details section.">
  </picture>
</p>

**Check before posting** checks every field without sending anything:

- **Anything missing**, such as too few tags or an API key, is listed, and those sections
  are outlined in red.
- **When everything's filled in,** it says you're ready and names the sites. It also notes
  anything worth a second look, such as a file type a site may reject, a missing artist,
  creator or body-type tag where a site asks for one, or a character another tag box has
  that Pawbooru's or AIBooru's box lacks.
- **Technical details** shows exactly what each site would receive, with your keys hidden.

**Post Image** runs the same check first.

### 5. Post and read the results

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/images/results-dark.png">
    <img src=".github/images/results.png" width="820"
         alt="Results for sample.png, with a Copy results button: blep.art, BeastForge and AIBooru each marked as uploaded, with a link to the new post; AIBooru's says it's waiting in the moderation queue. Below, a note that the sites where the image is now posted have been deselected, so pressing Post Image again won't create duplicates.">
  </picture>
</p>

Press **Post Image** (it shows the number of sites, such as *Post Image to 2 sites*) and
confirm the list. Each result links to the new post or says what went wrong, and a summary
such as *Done: 2 posted* appears next to the button.

- One site failing never stops the others.
- Uploads are never retried automatically. After a timeout, check the site before posting
  again.

<details>
<summary>More about results</summary>

- Sites where the image is now posted (including "already on this site") are deselected
  automatically, so pressing Post again only retries the rest.
- A long image name is shortened in the middle, keeping its ending; hover over it to see all
  of it.
- When you add a different image after a post, the results fold to one line ("Previous
  post, fox.png: 2 posted"); **Show** opens them. Your tags, description and sources stay,
  as images in a series often share them. Adding the same image again changes nothing, and going back to the posted image
  opens its results and deselects its sites again.
- **Copy results** copies the results as text, starting with the image's name. **Start over**
  clears the image, text, tags and results; your usual sites stay selected and saved logins
  are kept. **Undo** beside it brings them back until you change something.
- Some sites check new posts before they appear, so a new post may not show right away.

</details>

**That's it: your image is posted.** To post another, add the next image (your usual sites are
selected again), or press **Start over** to clear everything first.

## Auto-Tag

**Auto-Tag** suggests tags for your image with a tagger that runs on your computer. It adds
them after the tags you've typed, in the tag box's format, and never changes your tags or the
rating. Your images never leave your computer.

| Sites | Tagger | Download |
|---|---|---|
| blep.art, floofgens, BeastForge, Tantabus, Pawbooru | Furry: [Hydra 3.5](https://huggingface.co/RedRocket/Hydra) | 2.1 GB |
| AIBooru | Anime: [WD EVA02-Large Tagger v3](https://huggingface.co/SmilingWolf/wd-eva02-large-tagger-v3) | 1.3 GB |

- **The first time,** Auto-Tag asks before a one-time download: the tagger, plus about 50 MB
  of libraries shared by both. Then it works offline.
- **Auto-Tag can be wrong, so check tags before posting.** The message under the box says how
  many tags were added and how many were already there. **Undo** removes the added tags but
  keeps what you've typed since. At most 200 are added, most certain first, so the least
  certain are at the end. For fewer, more certain tags from the furry tagger, see
  `furry_threshold` in the [settings file](#settings-file).
- **Only the box you choose.** A run adds tags only to the box whose Auto-Tag you pressed.
  Pressing Auto-Tag on another selected furry box for the same image adds the same suggestions
  straight away, in that box's format.
- **Post Image waits** while Auto-Tag runs, so a post never goes out just before its tags
  arrive.
- **Speed and memory.** A run takes a few seconds. The furry tagger needs about 3.5 GB of free
  memory; the anime one, 2 GB.
- **Which computers.** Auto-Tag works on most Windows PCs, Macs with an M1 chip or newer (macOS
  14 or newer), and Linux from about 2019. Elsewhere the button is grayed out and says why; posting works as
  usual.

<details>
<summary><b>Technical details</b></summary>

- **Downloads:** the libraries (about 50 MB, 160 MB on disk) come from PyPI, each file checked
  against the exact version the app expects. The taggers come from Hugging Face (the furry
  one as a [ready-to-run version](https://huggingface.co/AstralFemboy/hydra-3.5-onnx) of
  Hydra 3.5), are checked when they finish, and resume where they stopped if interrupted.
  When an app update needs newer libraries, Auto-Tag asks again first.
- **Speed and memory:** about a second (anime) to several seconds (furry) on a recent desktop
  computer, plus a few seconds the first time while the tagger loads. A tagger is unloaded
  after 10 minutes without use. It runs in a separate process at low priority, using at most
  half of the computer's processors and 8 GB of memory, so the rest of the computer stays
  responsive.
- **Which computers:** 64-bit Windows; Macs with Apple silicon running macOS 14 or newer;
  64-bit Linux (x86-64 or ARM) with glibc 2.28 or newer (for example Ubuntu 20.04, Debian 10,
  Fedora 29). It needs a 64-bit Python 3.11 to 3.14; the one the app downloads is 3.14. If the
  app itself runs on a newer Python, such as 3.15, Auto-Tag uses an installed or downloaded
  3.11–3.14 for its own libraries. Not supported: Intel Macs, macOS 13, Alpine Linux.

</details>

<details>
<summary><b>Where the taggers are kept, and removing them</b></summary>

The taggers, Auto-Tag's libraries and the settings file are in your user's
MultiBooruUploader folder (see *Where the app keeps its files* under
[Download and install](#download-and-install)).

To remove the taggers, close the app and delete the `models` folder in there. To remove
Auto-Tag's libraries (about 160 MB), delete the `autotag-libraries` folder; Auto-Tag asks to
install them again the next time you use it. Deleting the whole folder removes both and the
settings file. To keep the taggers on another drive, see
[Settings file](#settings-file) (the libraries always stay here).

</details>

## Saved logins and privacy

- **Where logins are kept.** A login is saved only when you press **Save login**, and only after
  it's checked. It goes into your computer's secure credential storage: Windows Credential
  Manager, the macOS Keychain, or your Linux keyring (GNOME Keyring or KDE Wallet). Never into a
  file, the browser or a log.
- **Using a saved login.** The card then shows "Saved login: *name*." **Change** replaces it and
  **Forget** removes it. A key typed on a card with a saved login is used for that post only.
  Saved keys are never shown on the page, and typed keys are cleared from the form after each
  post.
- **What's sent where.** Your login goes only to its own site, and only for the sites you
  select.
- **Pawbooru** has no API keys, so the app logs in with your password for each check and post.
  The password goes only to pawbooru.org, over a secure connection, and the app doesn't stay
  logged in between posts.
- **Other connections.** As you type a tag, the letters typed so far go to the selected sites
  to find matching tags. When you open the app, it asks GitHub whether there's a new version;
  while the app keeps running, it asks at most once a day. Each of these sends only that,
  with the app's name and version, and nothing about you.
- **On this computer only.** The app only accepts requests from your own browser on this
  computer. It isn't meant to be put on a server or shared over a network.
- **No accidental posts.** Pressing Enter in a field never posts; only the Post button does,
  after you confirm.

## Troubleshooting

Each item starts with what you see, then what to do. Messages not listed here say what to do
themselves.

<details>
<summary><b>Starting the app</b></summary>

- **The window flashes and closes, or nothing happens when you double-click `start.bat`:** the
  files may still be inside the ZIP. Right-click the ZIP, choose **Extract All**, and start
  `start.bat` from the extracted folder.
- **The browser didn't open:** open **http://127.0.0.1:5000** yourself while the app's window is
  open.
- **"This site can't be reached" at 127.0.0.1:5000, or "Could not reach the local app. Is it
  still running?":** the app's window was closed, so the app stopped. Start it again; what you
  typed stays until you reload the page.
- **"Port 5000 is already in use":** the app is already running, probably in another window;
  use that one, or close it first. If another program uses port 5000, set `MBU_PORT` (see
  [Advanced settings](#advanced-settings)).
- **Windows: "Open File – Security Warning", "Windows protected your PC", or "Smart App
  Control blocked" when you start `start.bat`:** Windows checks files that came from the
  internet. Choose **Run** (or **More info**, then **Run anyway**). To avoid it, delete the
  extracted folder, unblock the ZIP before extracting it (see
  [Download and install](#download-and-install), step 1), and extract it again; Smart App
  Control needs that. Starting `start.bat` from a Command Prompt also avoids it.
- **"MultiBooruUploader needs Python 3.11 or newer; Python 3.14 is recommended":** no Python
  the app can use was found, and none was downloaded: you answered **N**, or there's no
  download for this computer (for example 32-bit Windows). Start the app again and answer
  **Y**, or install Python yourself (see *Installing Python yourself instead* under
  [Download and install](#download-and-install)).
- **"This version of Windows can't download Python by itself":** Windows 10 before version
  1803 lacks the tools the download needs. Install Python yourself (see above), or update
  Windows.
- **Linux: "Neither curl nor wget is installed":** install `curl` with your package manager,
  or install Python yourself.
- **"The .venv folder here was made with a Python older than 3.11, or with a Python that is no
  longer installed":** delete the `.venv` folder in the app's folder, then start the app
  again; it sets itself up from scratch in a minute. Your saved logins aren't in that folder,
  so they're kept.
- **"Setup failed":** the reason is shown just above it; often there's no internet connection
  for downloading the libraries. If the first setup stopped partway, delete the `.venv` folder
  in the app's folder and start the app again.
- **Linux: "ensurepip is not available" or "No module named venv"** (when using your system's
  own Python): install your system's `python3-venv` package (Debian, Ubuntu), delete the
  `.venv` folder, and start again.

</details>

<details>
<summary><b>Logging in</b></summary>

- **"Login failed":** check the username and API key (for Pawbooru, your password). Copy the
  key again from the site, without spaces. On blep.art and floofgens a key can expire; if it has,
  make a new one.
- **Save login isn't offered:** this computer has no secure credential store (for example a
  Linux system without GNOME Keyring or KDE Wallet). Type the API key each time instead; it's
  never saved anywhere else.
- **Saved logins after updating the app or moving its folder:** they're kept, because they're in
  your system's credential store, not in the app's folder.

</details>

<details>
<summary><b>Posting</b></summary>

- **"No response from the site in time" or "Couldn't connect to the site":** the site may be
  busy or down. If the message says the upload may or may not have gone through, check your
  uploads on the site before posting again, so you don't post twice.
- **"The site is limiting requests right now":** you've posted or checked a lot in a short
  time. Wait a few minutes, then try again.
- **A "Verify you are human" check (Cloudflare):** the site has turned
  on a check that only a web browser can pass. Nothing was uploaded, and your login isn't at
  fault. You can post on the site in your browser as usual: the result links to its upload
  page. Tag suggestions from that site pause for 10 minutes at a time meanwhile.

  Sites often turn this on for a while when they're dealing with bots. If it lasts more than a
  few days, you could mention to the site's staff, politely, that apps like this one can't
  reach it.
- **"This image is already on this site":** someone (maybe you) has already posted it; the link
  opens that post.
- **"The upload is too large":** the limit is set by `MBU_MAX_UPLOAD_MB` (see
  [Advanced settings](#advanced-settings)). The sites themselves accept files up to about
  100 MB.
- **The post was made but shows no image, or others can't see it yet:** some sites check new
  posts before they appear. It shows once the site's moderators approve it.
- **The page looks wrong after updating the app:** reload it with **Ctrl+F5** (on macOS,
  **Cmd+Shift+R**).

</details>

<details>
<summary><b>Tags and suggestions</b></summary>

- **No suggestions appear:** type at least 3 letters of a tag and pause briefly. Suggestions
  come only from the selected sites that use that tag box, and need an internet connection.
  Check that `enabled = true` is under `[suggestions]` in the [settings file](#settings-file).
- **One site's suggestions are missing:** that site may be slow or down; its suggestions are
  skipped and the others still show. Posting works as usual.
- **No colored dots:** general tags never have one, and on BeastForge and Tantabus only tags
  with a prefix such as `creator:` do. Check that `colors = true` is under `[suggestions]` in
  the settings file.
- **A tag isn't colored in its box:** the app colors a tag only when it knows its kind, from a
  prefix, or from a suggestion or Auto-Tag since the page was opened. A pasted name it hasn't
  seen stays in the plain box. No boxes at all: check that `highlight = true` is under
  `[tag_boxes]` in the settings file (and an older browser shows plain boxes).

</details>

<details>
<summary><b>Auto-Tag</b></summary>

- **"Auto-Tag isn't available on this kind of computer":** see *Which computers* in
  [Auto-Tag](#auto-tag). Posting still works.
- **"Auto-Tag's libraries aren't available for this version of the operating system":** the
  libraries have no download for this system (usually an older macOS or Linux than *Which
  computers* lists). Posting works as usual.
- **"Auto-Tag's libraries couldn't be installed. Try again later.":** close the app, delete
  the `autotag-libraries` folder (see *Where the taggers are kept*), start the app and try
  again.
- **"Auto-Tag needs Python 3.14 (or 3.11 to 3.13, 64-bit) on this computer":** the app runs on
  a Python that Auto-Tag's libraries don't support yet (for example 3.15). Install Python 3.14
  (see *Installing Python yourself instead* under [Download and install](#download-and-install))
  next to the one you have, then start the app again.
- **"Auto-Tag needs the Microsoft Visual C++ Redistributable" (Windows):** the tagger engine
  needs this free Microsoft component, which many computers already have. Download it from
  Microsoft's [Visual C++ Redistributable page](https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist)
  (the X64 version; ARM64 on an ARM computer), install it, and start the app again.
- **"There isn't enough free space":** free some space on the drive named, or keep the
  taggers on another drive (`models_folder` in the [settings file](#settings-file)).
- **"This image couldn't be read for Auto-Tag":** the file may be damaged, or in a format the
  tagger can't read. It works with PNG, JPEG, WebP and the first frame of a GIF.
- **Auto-Tag adds tags that don't fit, or more tags than you want:** Auto-Tag can be wrong, so
  check its tags before posting. It adds the least certain ones last, so check those most
  closely; **Undo** removes everything it added. For fewer, more certain tags from the furry
  tagger, change `furry_threshold` in the [settings file](#settings-file) from `"balanced"` to
  `"careful"`, `"moderate"` or `"strict"`, then start the app again. Tags you never want added
  can go in `exclude_tags`.

</details>

## Advanced settings

Most people never need these.

### App settings

<details>
<summary>Upload size, port and the update check</summary>

Set these as environment variables before starting the app:

| Variable | Default | Meaning |
|---|---|---|
| `MBU_MAX_UPLOAD_MB` | `105` | Largest upload, in MB (1 to 10,000). The sites accept files up to about 100 MB. |
| `MBU_PORT` | `5000` | The local port the app uses (1 to 65535). |
| `MBU_CHECK_UPDATES` | `1` | `0` turns off the daily check for a new version. |

Examples: in PowerShell, `$env:MBU_PORT = "5050"; .\start.bat`; on macOS or Linux,
`MBU_PORT=5050 sh start.sh`.

</details>

### Settings file

<details>
<summary>Tag suggestions, highlighted tags, Auto-Tag's thresholds and limits, excluded tags and the taggers' folder</summary>

The first time the app starts, it writes a text file named `settings.toml` in your user's
MultiBooruUploader folder, with every setting and its default. Open it in any text editor,
change a value, save, and start the app again.

**Finding the file.** It's in a folder your system hides, so it doesn't show up when you
browse. To open the folder:

- **Windows:** press Win+R, paste `%LOCALAPPDATA%\MultiBooruUploader` and press Enter.
- **macOS:** in Finder, choose **Go → Go to Folder…** (Shift+Cmd+G), paste
  `~/Library/Application Support/MultiBooruUploader` and press Return.
- **Linux:** in your file manager, press Ctrl+L, type `~/.local/share/MultiBooruUploader`
  and press Enter (if you set `XDG_DATA_HOME`, it's the MultiBooruUploader folder in there).

The file holds these lines (the values shown are the defaults):

```toml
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
```

`max_shown` is how many suggestions a tag box shows at most. Each site sends up to 10, so
more than 10 only matters in a box two sites share.

`furry_threshold` sets how sure the furry tagger must be before it adds a tag. `"balanced"`
(the default) adds the most correct tags. `"careful"`, `"moderate"` and `"strict"` add about
15%, 35% and 55% fewer tags: fewer mistakes, but some correct tags are left out too. They're
Hydra's own presets, each with its own threshold for every tag; a number instead uses that one
threshold for every tag. `exclude_tags` lists tags Auto-Tag never adds, if there are some you
always remove. `max_new_tags` is the most tags one run adds; the least certain are left out.

The file is read when the app starts; if a value is wrong, the app
says which one and stops, so you can fix it. A missing line means its default; delete the
file to go back to the defaults (the app writes it again). The app never changes a file
that's already there, so a file from an older version doesn't list newer settings; add them
by hand from the lines above.

</details>

## For developers

<details>
<summary><b>Starting it by hand</b></summary>

In a terminal opened in the app's folder:

```powershell
py -3.14 -m venv .venv               # first time only
.venv\Scripts\activate               # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt      # first time only
python app.py
```

Auto-Tag installs its own libraries into its own environment when first used, as for
everyone. Auto-Tag's tests need them in `.venv` too; install them there once with:

```powershell
pip install --only-binary :all: -r requirements-tagger.txt
```

On macOS and Linux, use `python3.14 -m venv .venv` for the first command. Python 3.11 or newer
is needed; 3.14 is recommended. Then open **http://127.0.0.1:5000**, and press **Ctrl+C** in
the terminal to stop.

The app is Flask, served by Waitress on `127.0.0.1` only, with debug mode off. Each site engine
has its own adapter in `platforms/`. Auto-Tag is in `tagger/`: the taggers run with ONNX
Runtime in a separate worker process under limits (`tagger/limits.py`), and the app's own
process never loads them.

**Test runs against another Danbooru site:** set `MBU_AIBOORU_URL` (default
`https://aibooru.online`; https only) to point the AIBooru card elsewhere, for example
`https://testbooru.donmai.us`, Danbooru's public test site.

</details>

<details>
<summary><b>Tests</b></summary>

The tests use fake sites and mocked network requests; they never contact the real sites.
Auto-Tag's tests use a stand-in worker and no real taggers; a few are skipped if Auto-Tag's
libraries aren't installed.

```powershell
.venv\Scripts\python -m unittest discover -s tests -t .
```

On macOS and Linux, use `.venv/bin/python`.

Optional page checks exercise `static/app.js` in jsdom and need Node.js. Set them up once with
`npm install` in `tests/page`, then run:

```powershell
.venv\Scripts\python tests\page\run_page_checks.py
```

</details>

## Reporting problems

This is a personal project. Bug reports and suggestions are welcome, but replies
and updates aren't guaranteed.

[Open an issue](https://github.com/MultiBooruUploader/MultiBooruUploader/issues): say which
site, what you did, and the message the app showed (**Copy results** helps; it starts with the
image's file name, so remove that if it's private). Never include your API key or password.

For a security problem, use **Report a vulnerability** on the
[Security tab](https://github.com/MultiBooruUploader/MultiBooruUploader/security) instead, so it
stays private until it's fixed.

## License

MIT; see [`LICENSE`](LICENSE). You may use, change and share the app, including in other
projects, as long as the license text goes with it. It comes with no warranty.

- The site logos in `static/icons/` belong to their sites and aren't covered by the MIT license.
- The app isn't affiliated with any of the sites. You're responsible for following each site's
  rules.

<details>
<summary><b>Third-party parts</b></summary>

- The download contains only this project's own files. The libraries the app installs (listed
  in `requirements.txt` and `requirements-tagger.txt`) come from PyPI and keep their own
  licenses.
- The Python the start scripts can download isn't part of the download either: it's
  [python-build-standalone](https://docs.astral.sh/python-build-standalone/)'s build of
  CPython (pinned in `python-download.txt`), under the Python Software Foundation License and
  the licenses of the components it includes.
- `tagger/vendor/pyvips` is an unchanged copy of the Python code of
  [pyvips](https://pypi.org/project/pyvips/) 3.2.0 by John Cupitt and others, under the MIT
  License (its text is in `tagger/vendor/pyvips/LICENSE.txt`). It's included because PyPI
  has it only as a source archive, which pip would have to build on your computer; its
  compiled half, `pyvips-binary`, is installed from PyPI as usual.
- Part of `tagger/preprocess.py` is adapted from RedRocket's
  [Hydra](https://huggingface.co/RedRocket/Hydra) code and stays under the Apache License 2.0
  (marked in the file; the license text is in `tagger/LICENSE-Apache-2.0.txt`).
- `tagger/hydra_presets.json` holds the furry tagger's presets: thresholds computed from
  Hydra 3.5's own calibration data (RedRocket), under the Apache License 2.0 like the model.
- The Auto-Tag taggers aren't part of the download: the app downloads them from Hugging Face
  when you ask. Both are under the Apache License 2.0: Hydra 3.5 (in its ONNX version) and
  WD EVA02-Large Tagger v3.

</details>
