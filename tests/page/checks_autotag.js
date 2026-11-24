// Page checks: Auto-Tag buttons, the download approval and progress, merging into each box's
// format, reuse across furry boxes, Undo, the Post hold, errors and a new image.
const { load, ok, wait, autotagStatus } = require("./harness");

const FURRY_TAGS = [
  { name: "anthro", category: "general", score: 0.99 },
  { name: "red_fox", category: "species", score: 0.97 },
  { name: "solo", category: "general", score: 0.95 },
  { name: "nick_wilde", category: "character", score: 0.9 },
];

function setUp(state) {
  let fileList = [];
  const posts = [];
  const page = load({
    setup(w, d) {
      w.DataTransfer = class { constructor() { this._f = []; this.items = { add: (f) => this._f.push(f) }; } get files() { return this._f; } };
      Object.defineProperty(d.getElementById("file"), "files",
        { get: () => fileList, set: (v) => { fileList = v; }, configurable: true });
    },
    autotagFetch: async (url, opts) => {
      if (url === "/autotag/status") {
        const body = state.status();
        return { status: 200, ok: true, json: async () => body };
      }
      const form = {};
      for (const [k, v] of opts.body.entries()) form[k] = v;
      posts.push({ url, form });
      const answer = await state.answer(url, form);
      return { status: answer.errors ? 400 : 200, json: async () => answer };
    },
  });
  const { w, d, $ } = page;
  const setImage = (name = "fox.png", type = "image/png", stamp = 1) => {
    const f = new w.File(["x"], name, { type, lastModified: stamp });
    fileList = [f];
    $("file").dispatchEvent(new w.Event("change"));
    return f;
  };
  const btn = (family) => d.querySelector(`button.autotag[data-family="${family}"]`);
  const box = (family) => $(`${family}_autotag`);
  const boxButton = (family, label) => [...box(family).querySelectorAll("button")].find((b) => b.textContent === label);
  return { ...page, posts, setImage, btn, box, boxButton };
}

function deferred() {
  let resolve;
  const promise = new Promise((r) => { resolve = r; });
  return { promise, resolve };
}

(async () => {
  // ---------------------------------------------------------------- buttons and states
  {
    const state = { status: () => autotagStatus(), answer: async () => ({ tags: FURRY_TAGS }) };
    const { d, $, setImage, btn } = setUp(state);
    await wait();
    const kinds = Object.fromEntries([...d.querySelectorAll("button.autotag")].map((b) => [b.dataset.family, b.dataset.kind]));
    ok(JSON.stringify(kinds) === JSON.stringify({ e621ng: "furry", philomena: "furry", shimmie: "furry", danbooru: "anime" }),
       "one button per tag box, furry except AIBooru: " + JSON.stringify(kinds));
    const unavailable = (b) => b.getAttribute("aria-disabled") === "true" && !b.disabled;
    ok(unavailable(btn("e621ng")) && btn("e621ng").title === "Add an image first",
       "looks unavailable until an image is chosen, but stays clickable");
    ok(!btn("e621ng").hasAttribute("aria-busy"), "not busy: nothing is running");
    btn("e621ng").click(); await wait();
    ok(!$("e621ng_autotag").hidden && $("e621ng_autotag").textContent === "Add an image first, then Auto-Tag can suggest tags for it.",
       "a click explains: " + $("e621ng_autotag").textContent);
    setImage("clip.mp4", "video/mp4");
    ok($("e621ng_autotag").hidden, "the explanation goes when an image is added");
    ok(unavailable(btn("e621ng")) && /works with images/.test(btn("e621ng").title), "unavailable for a video: " + btn("e621ng").title);
    btn("e621ng").click(); await wait();
    ok(/works with images/.test($("e621ng_autotag").textContent), "a click says why: " + $("e621ng_autotag").textContent);
    setImage("fox.webp", "image/webp");
    ok(!btn("e621ng").hasAttribute("aria-disabled") && !btn("e621ng").disabled && btn("e621ng").title === "", "enabled for an image");
    ok(btn("e621ng").querySelector("svg.autotag-icon") && btn("e621ng").textContent === "Auto-Tag", "a sparkle and the label");
  }
  {
    const reason = "Auto-Tag isn't available on this kind of computer. Posting works as usual.";
    const state = { status: () => autotagStatus({ furry: { available: false, reason }, anime: { available: false, reason } }),
                    answer: async () => ({}) };
    const { $, setImage, btn } = setUp(state);
    await wait();
    setImage();
    ok(btn("e621ng").getAttribute("aria-disabled") === "true" && btn("e621ng").title === reason, "unavailable: greyed out with the reason");
    btn("e621ng").click(); await wait();
    ok($("e621ng_autotag").textContent === reason, "a click shows the reason");
  }

  // ---------------------------------------------------------------- tagging, merge, hold, reuse, Undo
  {
    let run = deferred();
    const state = { status: () => autotagStatus(), answer: async () => { await run.promise; return { tags: FURRY_TAGS, seconds: 5, model: "Hydra 3.5" }; } };
    const { d, $, tick, posts, setImage, btn, box, boxButton } = setUp(state);
    await wait();
    tick("blep");
    tick("tantabus");
    setImage();
    $("e621ng_tags").value = "Solo  my_tag ";
    d.querySelector('input[name="e621ng_rating"][value="s"]').checked = true;
    btn("e621ng").click();
    await wait();
    ok(posts.length === 1 && posts[0].url === "/autotag/tag" && posts[0].form.kind === "furry" && posts[0].form.file.name === "fox.png",
       "runs the furry tagger with the image");
    ok(btn("e621ng").disabled && btn("e621ng").getAttribute("aria-busy") === "true" &&
       btn("e621ng").textContent === "Auto-tagging…", "button says Auto-tagging…, busy");
    ok(/Auto-tagging… this can take up to a minute/.test(box("e621ng").textContent), "status: " + box("e621ng").textContent);
    ok($("submit").disabled && $("submit").textContent === "Waiting for Auto-Tag to finish…", "Post Image is held");
    run.resolve();
    await wait();
    ok($("e621ng_tags").value === "Solo  my_tag anthro red_fox nick_wilde", "added after the user's tags: " + $("e621ng_tags").value);
    ok(/Added 3 new tags; 1 was already there\. Your own tags were kept\. Auto-Tag can be wrong, so check tags before posting; the least certain are at the end\./.test(box("e621ng").textContent),
       "counts: " + box("e621ng").textContent);
    ok(d.querySelector('input[name="e621ng_rating"]:checked').value === "s", "the rating is never changed");
    ok(!$("submit").disabled && /^Post Image to/.test($("submit").textContent), "Post Image released");
    ok(/^5 tags/.test($("e621ng_tag_status").textContent), "tag counter updated: " + $("e621ng_tag_status").textContent);
    ok(box("e621ng").getAttribute("role") === "status", "result area announced to screen readers");

    // The Philomena box reuses the result, in its own format.
    $("philomena_tags").value = "safe, red fox,";
    btn("philomena").click();
    await wait();
    ok(posts.length === 1, "another furry box reuses the result (no second run)");
    ok($("philomena_tags").value === "safe, red fox, anthro, solo, nick wilde", "comma format: " + $("philomena_tags").value);

    // Undo keeps what was typed since and removes only what was added.
    $("e621ng_tags").value += " typed_later";
    boxButton("e621ng", "Undo").click();
    ok($("e621ng_tags").value === "Solo my_tag typed_later", "Undo: " + $("e621ng_tags").value);
    ok(box("e621ng").textContent === "Undone: removed 3 tags.", "Undo message: " + box("e621ng").textContent);

    // Nothing new.
    btn("e621ng").click();
    await wait();
    $("e621ng_tags").value = "anthro red_fox solo nick_wilde";
    btn("e621ng").click();
    await wait();
    ok(/No new tags found; your tags are unchanged/.test(box("e621ng").textContent) && !boxButton("e621ng", "Undo"),
       "nothing new: " + box("e621ng").textContent);

    // A new image forgets the result and the messages.
    setImage("other.png", "image/png", 2);
    ok(box("e621ng").hidden && box("philomena").hidden, "a new image clears the results");
    run = deferred();
    btn("e621ng").click();
    await wait();
    ok(posts.length === 2, "the new image runs the tagger again");
    // The image changes while it runs: nothing is merged.
    setImage("third.png", "image/png", 3);
    $("e621ng_tags").value = "";
    run.resolve();
    await wait();
    ok($("e621ng_tags").value === "" && /image changed/.test(box("e621ng").textContent),
       "result for an old image isn't merged: " + box("e621ng").textContent);
  }

  // ---------------------------------------------------------------- the cap
  {
    const many = Array.from({ length: 5 }, (_, i) => ({ name: `tag_${i}`, category: "general", score: 1 - i / 10 }));
    const state = { status: () => Object.assign(autotagStatus(), { max_new_tags: 2 }), answer: async () => ({ tags: many }) };
    const { $, tick, setImage, btn, box } = setUp(state);
    await wait();
    tick("aibooru");
    setImage();
    btn("danbooru").click();
    await wait();
    ok($("danbooru_tags").value === "tag_0 tag_1", "at most max_new_tags, highest scores first: " + $("danbooru_tags").value);
    ok(/The 3 least certain were left out \(the limit is 2\)\./.test(box("danbooru").textContent), "cap explained: " + box("danbooru").textContent);
    ok(/^Auto-tagging complete\.\s*Added 2 new tags\. Auto-Tag can be wrong/.test(box("danbooru").textContent.trim()) &&
       !/Your own tags/.test(box("danbooru").textContent), "an empty box: no word about your own tags: " + box("danbooru").textContent);
  }

  // ---------------------------------------------------------------- errors
  {
    const memory = "There wasn't enough free memory to run the tagger. Close other programs and try again.";
    const state = { status: () => autotagStatus(), answer: async () => ({ errors: [memory] }) };
    const { $, tick, setImage, btn, box } = setUp(state);
    await wait();
    tick("blep");
    setImage();
    btn("e621ng").click();
    await wait();
    ok(box("e621ng").textContent === memory && box("e621ng").classList.contains("error"), "error shown: " + box("e621ng").textContent);
    ok(!$("submit").disabled && !btn("e621ng").disabled, "Post and the button are released after an error");
  }

  // ---------------------------------------------------------------- the first download
  {
    let phase = "missing";
    let polls = 0;
    const state = {
      status: () => {
        if (phase === "missing") return autotagStatus({ furry: { installed: false } });
        if (phase === "running") {
          polls++;
          if (polls >= 3) phase = "done";
          return autotagStatus({ furry: { installed: false, download: { state: "running", done: 640e6, total: 2106857330, message: "" } } });
        }
        return autotagStatus({ furry: { download: { state: "done", done: 2106857330, total: 2106857330, message: "" } } });
      },
      answer: async (url) => {
        if (url === "/autotag/download") { phase = "running"; return { download: {} }; }
        return { tags: FURRY_TAGS };
      },
    };
    const { $, tick, posts, setImage, btn, box, boxButton } = setUp(state);
    await wait();
    tick("pawbooru");
    setImage();
    btn("shimmie").click();
    await wait();
    ok(/Auto-Tag needs a one-time download/.test(box("shimmie").textContent) &&
       /The furry tagger \(Hydra 3\.5\) is 2\.1 GB\.Everything is saved on this computer and works offline afterward\. Your images never leave this computer\./.test(box("shimmie").textContent) &&
       !/libraries/.test(box("shimmie").textContent),
       "approval: " + box("shimmie").textContent);
    ok(posts.length === 0, "nothing downloaded before approval");
    boxButton("shimmie", "Not now").click();
    ok(box("shimmie").hidden, "Not now closes it");
    btn("shimmie").click();
    await wait();
    boxButton("shimmie", "Download and Auto-Tag").click();
    await wait();
    ok(posts[0] && posts[0].url === "/autotag/download" && posts[0].form.kind === "furry", "download started");
    ok(/Downloading the furry tagger…/.test(box("shimmie").textContent) && /640 MB of 2\.1 GB/.test(box("shimmie").textContent) &&
       box("shimmie").querySelector("progress") && boxButton("shimmie", "Cancel"), "progress: " + box("shimmie").textContent);
    ok($("submit").disabled, "Post held during the download");
    await new Promise((r) => setTimeout(r, 3300));
    ok(posts.length === 2 && posts[1].url === "/autotag/tag", "tagging starts by itself after the download");
    ok(/anthro red_fox solo nick_wilde/.test($("shimmie_tags").value), "tags added: " + $("shimmie_tags").value);
  }

  // ---------------------------------------------------------------- not enough space
  {
    const space = "There isn't enough free space: the download needs 2.3 GB, and 1.1 GB is free on the drive that holds the models folder.";
    const state = { status: () => autotagStatus({ anime: { installed: false, space } }), answer: async () => ({}) };
    const { tick, setImage, btn, box, boxButton } = setUp(state);
    await wait();
    tick("aibooru");
    setImage();
    btn("danbooru").click();
    await wait();
    ok(box("danbooru").textContent === space && !boxButton("danbooru", "Download and Auto-Tag"), "no space: message, no download button");
  }

  // ---------------------------------------------------------------- a cancelled download
  {
    let cancelled = false;
    const state = {
      status: () => autotagStatus({ furry: { installed: false, download: cancelled
        ? { state: "failed", done: 1e8, total: 2106857330, message: "Download cancelled. It continues from here the next time." }
        : { state: "running", done: 1e8, total: 2106857330, message: "" } } }),
      answer: async (url) => { if (url === "/autotag/cancel") cancelled = true; return {}; },
    };
    const { $, tick, setImage, btn, box, boxButton } = setUp(state);
    await wait();
    tick("blep");
    setImage();
    btn("e621ng").click();  // a download is already running: it is followed
    await wait();
    boxButton("e621ng", "Cancel").click();
    await new Promise((r) => setTimeout(r, 1200));
    ok(/Download cancelled/.test(box("e621ng").textContent) && !box("e621ng").classList.contains("error"),
       "cancel: " + box("e621ng").textContent);
    ok(!$("submit").disabled, "Post released after Cancel");
  }

  // ---------------------------------------------------------------- fixes from the I6 review
  {
    let run = deferred();
    const state = { status: () => autotagStatus(), answer: async () => { await run.promise; return { tags: FURRY_TAGS }; } };
    const { $, tick, posts, setImage, btn, box } = setUp(state);
    await wait();
    tick("blep");
    tick("tantabus");
    setImage("fox.png", "image/png", 1);
    // A double-click starts one run.
    btn("e621ng").click();
    btn("e621ng").click();
    await wait();
    ok(posts.length === 1, "a double-click starts one run: " + posts.length);
    // Another box joining a run for an earlier image doesn't get that image's tags.
    setImage("wolf.png", "image/png", 2);
    $("philomena_tags").value = "";
    btn("philomena").click();
    await wait();
    run.resolve();
    await wait();
    ok($("philomena_tags").value === "" && /image changed/.test(box("philomena").textContent),
       "a run for an earlier image isn't merged into a box that joined it: " + box("philomena").textContent);
  }
  {
    let phase = "missing";
    const state = {
      status: () => phase === "missing"
        ? autotagStatus({ furry: { installed: false } })
        : autotagStatus({ furry: { download: { state: "done", done: 1, total: 1, message: "" } } }),
      answer: async (url) => {
        if (url === "/autotag/download") { phase = "done"; return { download: {} }; }
        return { tags: FURRY_TAGS };
      },
    };
    const { $, tick, posts, setImage, btn, boxButton } = setUp(state);
    await wait();
    tick("blep");
    setImage("first.png", "image/png", 1);
    btn("e621ng").click();
    await wait();
    boxButton("e621ng", "Download and Auto-Tag").click();
    setImage("second.png", "image/png", 2);  // changed while the download runs
    await new Promise((r) => setTimeout(r, 1200));
    const tagPost = posts.find((x) => x.url === "/autotag/tag");
    ok(tagPost && tagPost.form.file.name === "second.png", "after a download, the image there now is tagged");
    ok(/anthro/.test($("e621ng_tags").value), "and its tags are added: " + $("e621ng_tags").value);
  }

  // ---------------------------------------------------------------- the libraries (I9)
  // A fake server: the libraries install in `installPolls` status calls, then the model
  // downloads in one.
  function libraryServer({ libState = "missing", installed = false, installAnswer = null,
                           finish = "ready", installPolls = 2 } = {}) {
    const s = { lib: { state: libState, done: 0, total: 11, message: "" }, installed, polls: 0,
                download: { state: "idle", done: 0, total: 0, message: "" } };
    s.status = () => {
      if (s.lib.state === "installing" && ++s.polls >= installPolls) {
        s.lib = finish === "ready" ? { state: "ready", done: 11, total: 11, message: "" }
          : { state: "failed", done: 3, total: 11, message: finish };
      } else if (s.lib.state === "installing") {
        s.lib = Object.assign({}, s.lib, { done: 5 });
      }
      if (s.download.state === "running") {
        s.installed = true;
        s.download = { state: "done", done: 1, total: 1, message: "" };
      }
      return autotagStatus({ libraries: s.lib,
                             furry: { installed: s.installed, download: s.download } });
    };
    s.answer = async (url) => {
      if (url === "/autotag/install") {
        if (installAnswer) return installAnswer;
        s.lib = { state: "installing", done: 0, total: 11, message: "" };
        return { libraries: s.lib };
      }
      if (url === "/autotag/install/cancel") {
        s.lib = { state: "failed", done: 2, total: 11, message: "The installation was cancelled." };
        return { cancelled: true };
      }
      if (url === "/autotag/download") { s.download = { state: "running", done: 0, total: 1, message: "" }; return { download: s.download }; }
      return { tags: FURRY_TAGS };
    };
    return s;
  }
  const slow = () => new Promise((r) => setTimeout(r, 1300));

  {
    // First use: one approval names both, then libraries, model and run, in that order.
    const server = libraryServer();
    const { $, tick, posts, setImage, btn, box, boxButton } = setUp(server);
    await wait();
    tick("blep");
    setImage();
    btn("e621ng").click();
    await wait();
    const text = box("e621ng").textContent;
    ok(/Auto-Tag needs a one-time download/.test(text) &&
       /Auto-Tag's libraries are about 50 MB to download \(160 MB on disk\), shared by both taggers\./.test(text) &&
       /The furry tagger \(Hydra 3\.5\) is 2\.1 GB\./.test(text) && /never leave this computer/.test(text),
       "libraries and model in one approval: " + text);
    ok(posts.length === 0, "nothing starts before the approval");
    boxButton("e621ng", "Download and Auto-Tag").click();
    await wait();
    ok(/Installing Auto-Tag's libraries…/.test(box("e621ng").textContent) && box("e621ng").querySelector("progress"),
       "installing, with progress: " + box("e621ng").textContent);
    ok(boxButton("e621ng", "Cancel"), "and a Cancel button");
    ok($("submit").disabled, "Post held while installing");
    await slow(); await slow(); await wait();
    const order = posts.map((x) => x.url).join(" > ");
    ok(order === "/autotag/install > /autotag/download > /autotag/tag", "libraries, then model, then run: " + order);
    ok(/anthro/.test($("e621ng_tags").value), "tags added after the installation: " + $("e621ng_tags").value);
    ok(!$("submit").disabled, "Post released afterward");
  }
  {
    // An app update pinned other versions: only the update is asked for.
    const server = libraryServer({ libState: "outdated", installed: true });
    const { tick, posts, setImage, btn, box, boxButton } = setUp(server);
    await wait();
    tick("blep");
    setImage();
    btn("e621ng").click();
    await wait();
    const text = box("e621ng").textContent;
    ok(/Auto-Tag needs an update/.test(text) && /updated Auto-Tag libraries \(about 50 MB to download\)/.test(text) &&
       !/Hydra/.test(text), "an update asks only for the libraries: " + text);
    boxButton("e621ng", "Update and Auto-Tag").click();
    await slow(); await slow(); await wait();
    ok(posts.map((x) => x.url).join(" > ") === "/autotag/install > /autotag/tag", "updated, then run, no model download");
  }
  {
    // Another box (or tab) is installing: follow it without asking or starting another.
    const server = libraryServer({ libState: "installing", installed: true });
    const { $, tick, posts, setImage, btn } = setUp(server);
    await wait();
    tick("aibooru");
    setImage();
    btn("danbooru").click();
    await slow(); await slow(); await wait();
    ok(!posts.some((x) => x.url === "/autotag/install"), "an installation in progress is followed, not restarted");
    ok(posts.some((x) => x.url === "/autotag/tag") && $("danbooru_tags").value !== "", "and the run follows it");
  }
  {
    // The installation fails: its message, Try again, and no model download.
    const server = libraryServer({ finish: "Auto-Tag's libraries couldn't be downloaded. Check the internet connection and try again.", installPolls: 1 });
    const { tick, posts, setImage, btn, box, boxButton } = setUp(server);
    await wait();
    tick("blep");
    setImage();
    btn("e621ng").click();
    await wait();
    boxButton("e621ng", "Download and Auto-Tag").click();
    await slow(); await wait();
    ok(/couldn't be downloaded/.test(box("e621ng").textContent) && box("e621ng").classList.contains("error") &&
       boxButton("e621ng", "Try again"), "a failed installation is explained, with Try again: " + box("e621ng").textContent);
    ok(!posts.some((x) => x.url === "/autotag/download"), "no model download after a failed installation");
    // Try again shows the approval with the last failure.
    boxButton("e621ng", "Try again").click();
    await wait();
    ok(/one-time download/.test(box("e621ng").textContent) && /couldn't be downloaded/.test(box("e621ng").textContent),
       "the approval again, with what went wrong: " + box("e621ng").textContent);
  }
  {
    // Cancel while installing: not an error, no Try again.
    const server = libraryServer({ installPolls: 99 });
    const { tick, posts, setImage, btn, box, boxButton } = setUp(server);
    await wait();
    tick("blep");
    setImage();
    btn("e621ng").click();
    await wait();
    boxButton("e621ng", "Download and Auto-Tag").click();
    await wait();
    boxButton("e621ng", "Cancel").click();
    await slow(); await wait();
    ok(posts.some((x) => x.url === "/autotag/install/cancel"), "Cancel asks the app to stop");
    ok(/cancelled/.test(box("e621ng").textContent) && !box("e621ng").classList.contains("error") &&
       !boxButton("e621ng", "Try again"), "cancelled quietly: " + box("e621ng").textContent);
  }
  {
    // The app refuses (for example, no suitable Python): shown as is.
    const msg = "Auto-Tag needs Python 3.14 (or 3.11 to 3.13, 64-bit) on this computer. Install it (see README), then start the app again. Posting works as usual.";
    const server = libraryServer({ installAnswer: { errors: [msg] } });
    const { tick, setImage, btn, box, boxButton } = setUp(server);
    await wait();
    tick("blep");
    setImage();
    btn("e621ng").click();
    await wait();
    boxButton("e621ng", "Download and Auto-Tag").click();
    await wait(); await wait();
    ok(box("e621ng").textContent.startsWith(msg), "a refused installation shows the app's reason: " + box("e621ng").textContent);
  }
  {
    // A reply without "libraries" (the tagger runs on the app's own Python): nothing to install.
    const state = { status: () => { const b = autotagStatus(); delete b.libraries; return b; },
                    answer: async () => ({ tags: FURRY_TAGS }) };
    const { $, tick, posts, setImage, btn } = setUp(state);
    await wait();
    tick("blep");
    setImage();
    btn("e621ng").click();
    await wait(); await wait();
    ok(posts.map((x) => x.url).join() === "/autotag/tag" && /anthro/.test($("e621ng_tags").value),
       "no libraries field: runs straight away");
  }

  // ---------------------------------------------------------------- review fixes (2026-11-19)
  {
    // The status request fails: a click with no image still says why.
    const state = { status: () => { throw new Error("offline"); }, answer: async () => ({ tags: FURRY_TAGS }) };
    const { $, btn } = setUp(state);
    await wait();
    btn("e621ng").click(); await wait();
    ok(!$("e621ng_autotag").hidden && /Add an image first/.test($("e621ng_autotag").textContent),
       "no status answer: a click still explains: " + $("e621ng_autotag").textContent);
  }
  {
    // Nothing new, but Auto-Tag says what kind the tags already there are: counters and
    // highlighted tags take it in straight away.
    const state = { status: () => autotagStatus(), answer: async () => ({ tags: FURRY_TAGS }) };
    const { w, $, tick, setImage, btn } = setUp(state);
    await wait();
    tick("blep");
    setImage();
    $("e621ng_tags").value = "anthro red_fox solo nick_wilde";
    $("e621ng_tags").dispatchEvent(new w.Event("input", { bubbles: true }));
    const mark = (name) => [...$("e621ng_tags").closest(".tag-field").querySelectorAll("mark")].find((m) => m.textContent === name);
    ok(mark("nick_wilde").className === "", "before: not known");
    btn("e621ng").click();
    await wait(); await wait();
    ok(/No new tags found/.test($("e621ng_autotag").textContent), "nothing new: " + $("e621ng_autotag").textContent);
    ok(mark("nick_wilde").classList.contains("k-character") && mark("red_fox").classList.contains("k-species"),
       "kinds learned with nothing added are drawn: " + mark("nick_wilde").className);
  }
})();
