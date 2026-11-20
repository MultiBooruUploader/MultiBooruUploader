// Page checks: the button row and Undo after Start over. Start over sits at the far end, after
// the Check hint; Undo brings back the image, every field, the Rating checkboxes, the selected
// sites and the source boxes, but not typed keys; it goes away at the next change, a new
// image, Check or Post.
const { load, ok, wait } = require("./harness");

let fileList = [];
const { w, d, $, tick, setConfirm } = load({
  fetch: async () => ({ status: 200, json: async () => ({ previews: [] }) }),
  setup(w, d) {
    // jsdom has no DataTransfer and a read-only FileList; stub both.
    w.DataTransfer = class { constructor() { this._f = []; this.items = { add: (f) => this._f.push(f) }; } get files() { return this._f; } };
    Object.defineProperty(d.getElementById("file"), "files", { get: () => fileList, set: (v) => { fileList = v; }, configurable: true });
    // As in a browser, emptying the value empties the file list.
    Object.defineProperty(d.getElementById("file"), "value", { get: () => (fileList.length ? "C:\\fakepath\\x" : ""),
      set: (v) => { if (v === "") fileList = []; }, configurable: true });
  },
});
const cleared = () => !$("cleared").hidden;
const drop = (name) => {
  const img = new w.File(["x"], name, { type: "image/png", lastModified: 1 });
  const e = new w.Event("drop", { bubbles: true, cancelable: true });
  e.dataTransfer = { types: ["Files"], files: [img] };
  d.body.dispatchEvent(e);
  return img;
};
const type = (el, text) => { el.value = text; el.dispatchEvent(new w.Event("input", { bubbles: true })); };

(async () => {
  // The row: Post, Check, the hint, then Start over at the end.
  const row = d.querySelector(".actions");
  const end = row.querySelector(".actions-end");
  ok(end && end.contains($("clear")) && end === row.lastElementChild, "Start over in the group at the end");
  ok(row.querySelector(".actions-hint").nextElementSibling === end, "the Check hint comes before it");
  ok(!cleared(), "no Undo at first");

  // Fill the form.
  tick("beastforge"); tick("pawbooru");
  const img = drop("fox.png");
  type($("description"), "A fox.");
  type($("philomena_tags"), "explicit, fox, solo, anthro");
  d.querySelector('input[name="shimmie_rating"][value="q"]').checked = true;
  type($("shimmie_tags"), "species:fox solo");
  type(d.querySelector("input.source"), "https://example.com/1");
  $("add-source").click();
  type(d.querySelectorAll("input.source")[1], "https://example.com/2");
  const key = d.querySelector("input[type=password]");
  type(key, "SECRET");

  // Start over clears, and offers Undo.
  $("clear").click();
  ok(cleared(), "Undo shown after Start over");
  ok($("cleared-said").textContent === "Cleared. Undo is next to Start over.", "said to screen readers");
  ok($("philomena_tags").value === "" && $("description").value === "" && !$("file").files.length, "form cleared");
  ok(d.querySelectorAll("input.source").length === 1, "one source box left");

  // Undo brings it all back, except the typed key.
  $("undo-clear").click();
  ok(!cleared(), "Undo gone after use");
  ok($("cleared-said").textContent === "", "and no longer said");
  ok($("file").files[0] === img, "image back");
  ok($("description").value === "A fox." && $("philomena_tags").value === "explicit, fox, solo, anthro", "text and tags back");
  ok(d.querySelector('input[data-rating-tag="explicit"]').checked, "Rating checkbox back");
  ok(d.querySelector('input[name="shimmie_rating"]:checked').value === "q", "rating radio back");
  ok([...d.querySelectorAll("input.source")].map((s) => s.value).join() === "https://example.com/1,https://example.com/2",
     "both sources back");
  ok($("dest-beastforge").checked && $("dest-pawbooru").checked, "sites back");
  ok(!d.querySelector('.dest-fields[data-dest="beastforge"]').hidden &&
     !d.querySelector('[data-family-fields="shimmie"]').hidden, "their sections shown");
  ok(key.value === "", "typed key not brought back");
  ok(d.activeElement === $("clear"), "focus on Start over");

  // Undo goes away at the next change …
  $("clear").click();
  type($("description"), "new");
  ok(!cleared(), "typing drops Undo");
  // … a new image …
  $("clear").click();
  drop("wolf.png");
  ok(!cleared(), "a new image drops Undo");
  // … Check before posting …
  $("clear").click();
  $("preview").click(); await wait();
  ok(!cleared(), "Check drops Undo");
  // … edits that send no input event (each calls hideCheck) …
  $("clear").click();
  d.querySelector("#desc-buttons button.fmt").click();
  ok(!cleared(), "a formatting button drops Undo");
  $("clear").click();
  tick("blep");
  $("e621ng_tags").value = "fox solo";
  d.querySelector('[data-convert-from="e621ng"] button').click();
  ok(!cleared(), "Copy these tags drops Undo");
  $("clear").click();
  $("add-source").click();
  d.querySelector("button.remove-source").click();
  ok(!cleared(), "removing a source drops Undo");
  // … and Post.
  $("clear").click();
  setConfirm(false);
  $("upload-form").dispatchEvent(new w.Event("submit", { cancelable: true }));
  ok(!cleared(), "Post drops Undo");
})();
