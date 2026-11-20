// Page checks: paste/drop, image size, key show/hide, post confirmation, errors, tab title.
const { load, ok, wait, appJs, keyboardRule } = require("./harness");
let fileList = [];
let calls = [];
let nextResponse = null;
const { w, d, $, tick, confirms, setConfirm } = load({
  setup(w, d) {
    // jsdom has no DataTransfer and a read-only FileList; stub both.
    w.DataTransfer = class { constructor() { this._f = []; this.items = { add: (f) => this._f.push(f) }; } get files() { return this._f; } };
    Object.defineProperty(d.getElementById("file"), "files", { get: () => fileList, set: (v) => { fileList = v; }, configurable: true });
  },
  fetch: async (url, opts) => {
    calls.push({ url, body: opts.body });
    const json = nextResponse || { results: [
      { id: "blep", platform: "blep.art", status: "success", message: "Uploaded.", url: "https://blep.art/posts/1", warnings: [], on_site: true },
      { id: "tantabus", platform: "Tantabus", status: "failure", message: "Bad", url: null, warnings: [], on_site: false }] };
    nextResponse = null;
    return { status: json.errors ? 400 : 200, json: async () => json };
  },
});

(async () => {
  // Label and disabled state
  ok($("submit").disabled && $("submit").textContent === "Post Image", "Post disabled with no site ticked");
  tick("blep");
  ok(!$("submit").disabled && $("submit").textContent === "Post Image to 1 site", "label: " + $("submit").textContent);
  tick("tantabus");
  ok($("submit").textContent === "Post Image to 2 sites", "label: " + $("submit").textContent);

  // Drop anywhere on the page
  const img = new w.File(["x"], "big.png", { type: "image/png" });
  const drop = new w.Event("drop", { bubbles: true, cancelable: true });
  drop.dataTransfer = { types: ["Files"], files: [img] };
  d.querySelector("legend").dispatchEvent(drop);
  ok(drop.defaultPrevented && $("file").files[0] === img, "file dropped outside the zone is used");
  // text dropped into a textarea is left alone
  const tdrop = new w.Event("drop", { bubbles: true, cancelable: true });
  tdrop.dataTransfer = { types: ["text/plain"], files: [] };
  $("description").dispatchEvent(tdrop);
  ok(!tdrop.defaultPrevented, "text drop not intercepted");

  // Dimensions + e621ng limit
  Object.defineProperty($("dz-image"), "naturalWidth", { value: 16000, configurable: true });
  Object.defineProperty($("dz-image"), "naturalHeight", { value: 900, configurable: true });
  $("dz-image").dispatchEvent(new w.Event("load"));
  ok(/16000 × 900 px/.test($("dz-name").textContent), "dimensions shown: " + $("dz-name").textContent);
  ok(/blep\.art limits images to 15,000 px/.test($("file-warnings").textContent), "15,000 px warning");
  ok(!/Tantabus limits/.test($("file-warnings").textContent), "no px warning for Tantabus");

  // Paste an image (not into a text box)
  const pasted = new w.File(["y"], "image.png", { type: "image/png" });
  const paste = new w.Event("paste", { bubbles: true, cancelable: true });
  paste.clipboardData = { files: [pasted], types: ["Files"] };
  d.body.dispatchEvent(paste);
  ok(paste.defaultPrevented && $("file").files[0] === pasted, "pasted image used");
  ok(!/16000/.test($("dz-name").textContent), "old dimensions dropped after new file");
  // paste text+image into a textarea: left alone
  $("description").focus();
  const paste2 = new w.Event("paste", { bubbles: true, cancelable: true });
  paste2.clipboardData = { files: [img], types: ["text/plain", "Files"] };
  $("description").dispatchEvent(paste2);
  ok(!paste2.defaultPrevented && $("file").files[0] === pasted, "text paste into a text box not taken");

  // Live source check
  const src = $("source-1");
  src.value = "not a link"; src.dispatchEvent(new w.Event("input", { bubbles: true }));
  const st = $("sources_status").textContent;
  ok(/source 1 isn't/.test(st), "source hint: " + st);
  src.value = "https://a.example/1"; src.dispatchEvent(new w.Event("input", { bubbles: true }));
  ok(!$("sources_status").classList.contains("warn"), "no warning for good source");

  // Show / hide key
  const key = d.querySelector('input[name="blep_api_key"]');
  const reveal = d.querySelector('button.reveal[data-for="blep_api_key"]');
  key.value = "SECRET";
  reveal.click();
  ok(key.type === "text" && reveal.textContent === "Hide" && reveal.getAttribute("aria-pressed") === "true", "key shown");
  reveal.click();
  ok(key.type === "password", "key hidden again");
  reveal.click();

  // Leave warning with content
  const bu = new w.Event("beforeunload", { cancelable: true });
  w.dispatchEvent(bu);
  ok(bu.defaultPrevented, "leave warning with a filled form");

  // Cancel confirm => nothing sent
  setConfirm(false);
  $("upload-form").dispatchEvent(new w.Event("submit", { cancelable: true }));
  await wait();
  ok(calls.length === 0, "cancelled confirm sends nothing");
  ok(/^Post this image to blep\.art and Tantabus\?/.test(confirms[0]), "confirm names sites: " + JSON.stringify(confirms[0]));
  ok(key.value === "SECRET", "keys kept when cancelled");

  // Server errors highlight sections and focus the box
  setConfirm(true);
  nextResponse = { errors: ["Fake"], error_sections: ["image", "philomena", "dest:blep"] };
  $("upload-form").dispatchEvent(new w.Event("submit", { cancelable: true }));
  await wait();
  ok(d.querySelector('fieldset[data-section="image"]').classList.contains("has-error"), "image section highlighted");
  ok(d.querySelector('fieldset.family[data-family="philomena"]').classList.contains("has-error"), "Philomena group highlighted");
  ok(d.querySelector('.site-card[data-section="dest:blep"]').classList.contains("has-error"), "blep card highlighted");
  ok(!d.querySelector('fieldset.family[data-family="e621ng"]').classList.contains("has-error"), "e621ng group not highlighted");
  ok(d.activeElement === $("form-errors"), "error box focused");
  ok(d.title === "MultiBooruUploader", "title reset after errors");
  ok(key.value === "SECRET", "typed key kept when the form is refused (nothing was sent)");

  // Title during and after posting; highlights cleared
  key.value = "SECRET";
  $("upload-form").dispatchEvent(new w.Event("submit", { cancelable: true }));
  ok(d.title === "Posting… – MultiBooruUploader", "title while posting: " + d.title);
  const bu2 = new w.Event("beforeunload", { cancelable: true });
  w.dispatchEvent(bu2);
  ok(bu2.defaultPrevented, "leave warning while posting");
  ok($("submit").textContent === "Posting…" && $("submit").disabled, "button shows Posting…");
  await wait();
  ok(d.title === "✔ 1 posted · ✖ 1 not posted – MultiBooruUploader", "title after: " + d.title);
  ok(d.querySelectorAll(".has-error").length === 0, "highlights cleared on success");
  ok(key.value === "" && key.type === "password", "key cleared and hidden after post");
  ok($("submit").textContent === "Post Image to 1 site", "label after blep unticked: " + $("submit").textContent);

  // Clear form resets title, and the leave warning goes away with an empty form
  $("clear").click(); fileList = [];  // a real browser empties files when value = ""
  // The remembered sites come back ticked (Phase C), including the one unticked after posting.
  ok(d.title === "MultiBooruUploader" && !$("submit").disabled && $("dest-blep").checked,
     "clear resets the title and re-ticks remembered sites");
  const bu3 = new w.Event("beforeunload", { cancelable: true });
  w.dispatchEvent(bu3);
  ok(!bu3.defaultPrevented, "no leave warning with an empty form");
  ok(keyboardRule(appJs), "still no keyboard shortcuts (the Enter blocker and the suggestion list only)");
})();
