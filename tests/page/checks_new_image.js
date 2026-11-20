// Page checks: after a post, a different image ticks the remembered sites again (the same
// image doesn't); the summary next to the buttons; Start over; the intro and tag box notes.
const { load, ok, wait } = require("./harness");

let fileList = [];
let answer = null;
let copied = "";
const { w, d, $, tick } = load({
  fetch: async (url) => ({ status: 200, json: async () => (url === "/upload" ? answer : { results: [] }) }),
  setup(w, d) {
    Object.defineProperty(w.navigator, "clipboard", { value: { writeText: async (t) => { copied = t; } }, configurable: true });
    // jsdom has no DataTransfer and a read-only FileList; stub both.
    w.DataTransfer = class { constructor() { this._f = []; this.items = { add: (f) => this._f.push(f) }; } get files() { return this._f; } };
    Object.defineProperty(d.getElementById("file"), "files", { get: () => fileList, set: (v) => { fileList = v; }, configurable: true });
  },
});

const choose = (file) => { fileList = [file]; $("file").dispatchEvent(new w.Event("change")); };
const pic = (name, stamp) => new w.File(["x"], name, { type: "image/png", lastModified: stamp });
const fill = () => {
  $("danbooru_tags").value = "1girl solo smile";
  d.querySelector('input[name="danbooru_rating"][value="g"]').checked = true;
  d.querySelector('input[name="aibooru_username"]').value = "alice";
  d.querySelector('input[name="aibooru_api_key"]').value = "KEY-A";
  $("e621ng_tags").value = "fox solo smile anthro";
  d.querySelector('input[name="e621ng_rating"][value="s"]').checked = true;
  d.querySelector('input[name="blep_username"]').value = "bob";
  d.querySelector('input[name="blep_api_key"]').value = "KEY-B";
};
const post = async (results) => {
  answer = { results };
  fill();
  $("upload-form").dispatchEvent(new w.Event("submit", { cancelable: true }));
  await wait();
};
const BOTH_POSTED = [
  { id: "aibooru", platform: "AIBooru", status: "success", message: "Uploaded.", url: "https://aibooru.online/posts/5", warnings: [], on_site: true },
  { id: "blep", platform: "blep.art", status: "success", message: "Uploaded.", url: "https://blep.art/posts/7", warnings: [], on_site: true }];

(async () => {
  // ---- the intro and the tag boxes
  const intro = d.querySelector("header.intro").textContent;
  ok(/Runs only on this computer\. Logins are (saved only if you press Save login|never saved)\./.test(intro) &&
     !/Tag suggestions/.test(intro), "short intro: " + intro.replace(/\s+/g, " "));
  const helps = [...d.querySelectorAll("p.tag-help")];
  ok(helps.length === 4 && helps.every((p) => /Suggestions come from the selected sites as you type\.$/.test(p.textContent.trim())),
     "every tag box says where suggestions come from (" + helps.length + ")");
  ok($("clear").textContent === "Start over" && /usual sites stay selected/.test($("clear").title), "Start over, with what it does on hover");

  // ---- a post, then a different image
  tick("aibooru"); tick("blep");
  const first = pic("one.png", 1);
  choose(first);
  await post(BOTH_POSTED);
  ok(!$("dest-aibooru").checked && !$("dest-blep").checked && !$("untick-note").hidden, "posted sites unticked, with the note");
  ok($("progress").textContent === "Done: 2 posted. The results are below.", "summary: " + $("progress").textContent);
  choose(first);
  await wait();
  ok(!$("dest-aibooru").checked && !$("dest-blep").checked, "the same image again: still unticked");
  choose(pic("two.png", 2));
  await wait();
  ok($("dest-aibooru").checked && $("dest-blep").checked && $("untick-note").hidden, "a different image: remembered sites ticked again, note hidden");
  ok($("danbooru_tags").value === "1girl solo smile" && !$("results").hidden, "tags and results stay");

  // ---- your own changes are what's remembered
  await post([BOTH_POSTED[0], { id: "blep", platform: "blep.art", status: "failure", message: "Bad key", url: null, warnings: [], on_site: false }]);
  ok($("progress").textContent === "Done: 1 posted, 1 not posted. The results are below.", "mixed summary: " + $("progress").textContent);
  ok(!$("dest-aibooru").checked && $("dest-blep").checked, "only the posted site unticked");
  tick("blep", false);  // you untick blep yourself: now only AIBooru is remembered
  choose(pic("three.png", 3));
  await wait();
  ok($("dest-aibooru").checked && !$("dest-blep").checked, "ticked again as you last chose");

  // ---- no post since: a new image changes nothing
  $("dest-aibooru").checked = false;  // not your ticking (no change event), so not remembered
  choose(pic("four.png", 4));
  await wait();
  ok(!$("dest-aibooru").checked, "without a post, a new image leaves the ticks alone");

  // ---- Start over clears the summary, and forgets the post
  tick("aibooru");
  choose(pic("five.png", 5));
  await post([BOTH_POSTED[0]]);
  ok($("progress").textContent === "Done: 1 posted. The results are below.", "one posted");
  $("clear").click();
  ok($("progress").textContent === "" && $("dest-aibooru").checked, "Start over: summary gone, remembered sites ticked");
  $("dest-aibooru").checked = false;
  choose(pic("six.png", 6));
  await wait();
  ok(!$("dest-aibooru").checked, "after Start over, a new image doesn't re-tick");

  // ---- a post that's refused before any site is contacted: no summary
  tick("aibooru");
  answer = { errors: ["Something to fix"] };
  fill();
  $("upload-form").dispatchEvent(new w.Event("submit", { cancelable: true }));
  await wait();
  ok($("progress").textContent === "", "refused: no summary");

  // ---- a later post that unticks nothing keeps the earlier unticking
  const BLEP_FAILED = { id: "blep", platform: "blep.art", status: "failure", message: "Bad key", url: null, warnings: [], on_site: false };
  $("clear").click();
  tick("aibooru"); tick("blep");
  choose(pic("seven.png", 7));
  await post([BOTH_POSTED[0], BLEP_FAILED]);
  ok(!$("dest-aibooru").checked && $("dest-blep").checked, "AIBooru posted and unticked");
  await post([BLEP_FAILED]);
  choose(pic("eight.png", 8));
  await wait();
  ok($("dest-aibooru").checked, "a new image after a post that unticked nothing: AIBooru ticked again");

  // ---- the image changed while posting: the results are for the posted image, and the
  // results and ticks follow the image in the box
  $("clear").click();
  tick("aibooru"); tick("blep");
  const posted = pic("nine.png", 9);
  choose(posted);
  answer = { results: BOTH_POSTED };
  fill();
  $("upload-form").dispatchEvent(new w.Event("submit", { cancelable: true }));
  choose(pic("ten.png", 10));  // while the post is on its way
  await wait();
  const folded = () => !$("results-folded").hidden && $("results-body").hidden;
  ok($("results-name").title === "nine.png", "the results name the posted image, not the one in the box");
  ok(folded() && $("dest-aibooru").checked && $("dest-blep").checked,
     "replaced while posting: folded and ticked again once the post is done");
  choose(posted);
  await wait();
  ok(!folded() && !$("results-body").hidden && !$("dest-aibooru").checked && !$("dest-blep").checked && !$("untick-note").hidden,
     "back to the posted image: results open, its sites unticked again, with the note");
  ok($("progress").textContent === "Done: 2 posted. The results are below.", "summary back: " + $("progress").textContent);
  choose(new w.File(["a bigger file"], "eleven.png", { type: "image/png", lastModified: 11 }));
  await wait();
  ok($("dest-aibooru").checked && $("dest-blep").checked && folded(), "a different size: ticked again, folded");

  // ---- folding: the line, Show and Hide, the summary, a new post, Start over
  ok($("folded-name").title === "nine.png" && $("folded-counts").textContent === "2 posted" &&
     /^Previous post,\s*nine\.png:\s*2 posted$/.test($("results-folded").querySelector(".folded-line").textContent),
     "the folded line: " + $("results-folded").querySelector(".folded-line").textContent);
  ok($("progress").textContent === "Previous image: 2 posted.", "summary for a folded post: " + $("progress").textContent);
  const toggle = $("results-toggle");
  ok(toggle.textContent === "Show" && toggle.getAttribute("aria-expanded") === "false", "Show, collapsed");
  toggle.click();
  ok(!$("results-body").hidden && toggle.textContent === "Hide" && toggle.getAttribute("aria-expanded") === "true" &&
     !$("results-folded").hidden, "Show opens the results under the line, which stays");
  toggle.click();
  ok($("results-body").hidden && toggle.textContent === "Show", "Hide folds them again");
  choose(pic("twelve.png", 12));
  await wait();
  ok(folded(), "another different image: still folded");
  await post([BOTH_POSTED[0]]);
  ok(!folded() && $("results-name").title === "twelve.png" && $("progress").textContent === "Done: 1 posted. The results are below.",
     "a new post: open, for the new image");
  $("clear").click();
  ok($("results").hidden && $("results-folded").hidden && !$("results-body").hidden, "Start over: nothing folded left");

  // ---- the same image again doesn't fold; a post with every site failing still folds
  tick("aibooru");
  const failing = pic("thirteen.png", 13);
  choose(failing);
  await post([{ id: "aibooru", platform: "AIBooru", status: "failure", message: "Bad key", url: null, warnings: [], on_site: false }]);
  choose(failing);
  await wait();
  ok(!folded(), "the same image again: not folded");
  choose(pic("fourteen.png", 14));
  await wait();
  ok(folded() && $("progress").textContent === "Previous image: 1 not posted.", "nothing posted: still folded for a different image");

  // ---- long and odd names
  $("clear").click();
  tick("aibooru");
  const long = "commission_for_someone_red_fox_sitting_in_the_snow_at_night_final_v2.png";
  choose(new w.File(["x"], long, { type: "image/png", lastModified: 15 }));
  await post([BOTH_POSTED[0]]);
  const nameEl = $("results-name");
  ok(nameEl.title === long && nameEl.textContent === long, "the whole name is there (and read out)");
  ok(nameEl.querySelector(".fn-end").textContent === "final_v2.png" && nameEl.querySelector(".fn-start").textContent === long.slice(0, -12),
     "the last 12 characters stay; the start is what shortens");
  $("copy-results").click();
  await wait();
  ok(copied.startsWith(`Image: ${long}\nOK AIBooru: Uploaded.`), "Copy results starts with the image's name: " + JSON.stringify(copied.slice(0, 120)));
  choose(new w.File(["x"], "photo\u202Egnp.exe", { type: "image/png", lastModified: 16 }));
  await post([BOTH_POSTED[0]]);
  ok($("results-name").textContent === "photognp.exe" && $("results-name").title === "photognp.exe", "direction marks removed");
  choose(new w.File(["x"], "short.png", { type: "image/png", lastModified: 17 }));
  await post([BOTH_POSTED[0]]);
  ok(!$("results-name").querySelector(".fn-start") && $("results-name").textContent === "short.png", "a short name is shown whole");
})();
