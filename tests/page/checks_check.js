// Page checks: "Check before posting" (the button's id is still "preview"). The summary names the
// selected sites, warnings and problems change it, the requests sit under a closed Technical
// details, form errors still show as before, and any change to the form hides an old result.
const { load, ok, wait, autotagStatus } = require("./harness");

const card = (id, platform, extra = {}) => ({
  id, platform, status: "success", message: "", warnings: [],
  requests: [{ method: "POST", url: "https://x.example/api", auth: "key", fields: { tags: "a b" } }], ...extra });
let answer = null;
let hold = null;  // a promise that delays the check's answer (a check still running)
let fileList = [];
const { w, d, $, tick, calls, confirms, setConfirm } = load({
  fetch: async (url, opts) => {
    calls.push({ url, body: opts.body });
    if (url === "/credentials/forget") return { status: 200, json: async () => ({ saved: false }) };
    if (hold) await hold;
    return { status: answer.errors ? 400 : 200, json: async () => answer };
  },
  autotagFetch: async (url) => ({ status: 200, ok: true, json: async () => (url === "/autotag/status"
    ? autotagStatus() : { tags: [{ name: "anthro", category: "general", score: 0.99 }] }) }),
  setup(w, d) {
    // jsdom has no DataTransfer and a read-only FileList; stub both.
    w.DataTransfer = class { constructor() { this._f = []; this.items = { add: (f) => this._f.push(f) }; } get files() { return this._f; } };
    Object.defineProperty(d.getElementById("file"), "files", { get: () => fileList, set: (v) => { fileList = v; }, configurable: true });
  },
});
const summary = () => $("check-summary");
const check = async (body) => { answer = body; $("preview").click(); await wait(); };

(async () => {
  ok($("preview").textContent === "Check before posting", "button label: " + $("preview").textContent);
  ok(/nothing is sent/.test(d.querySelector(".actions-hint").textContent), "hint says nothing is sent");

  tick("blep"); tick("beastforge");
  // BeastForge's creator rule is checked in checks_kinds.js.
  $("philomena_tags").value = "creator:someone";

  // Everything complete: the summary names the sites; the requests are folded away.
  await check({ previews: [card("blep", "blep.art"), card("beastforge", "BeastForge")] });
  ok(!$("previews").hidden, "result shown");
  ok(summary().classList.contains("ok"), "ok style");
  ok(/^✓ Everything's filled in\. You're ready to post to blep\.art and BeastForge\.$/.test(
    summary().querySelector(".check-title").textContent), "ok title: " + summary().querySelector(".check-title").textContent);
  ok(/doesn't contact the sites/.test(summary().textContent), "says the sites aren't contacted");
  ok(!$("check-details").open, "Technical details closed");
  ok($("check-details").querySelectorAll(".preview-card").length === 2, "request cards inside Technical details");
  ok(calls.every((c) => c.url !== "/upload"), "checking never posts");

  // Opening Technical details, then checking again: closed again.
  $("check-details").open = true;
  await check({ previews: [card("blep", "blep.art")] });
  ok(!$("check-details").open, "closed again after a new check");

  // Warnings: still ready, but listed first.
  await check({ previews: [card("blep", "blep.art"), card("beastforge", "BeastForge", { warnings: ["webp files are usually rejected."] })] });
  ok(summary().classList.contains("warn"), "warn style");
  ok(/^⚠ Ready to post to blep\.art and BeastForge, but check these first:$/.test(summary().querySelector(".check-title").textContent),
     "warn title: " + summary().querySelector(".check-title").textContent);
  ok([...summary().querySelectorAll("li")].map((li) => li.textContent).join() === "BeastForge: webp files are usually rejected.",
     "warning names its site");

  // A note about the post as a whole (ratings that disagree) comes first, with no site name.
  // The page works it out from the tag boxes; the confirmation before posting says it too.
  const mismatch = "The ratings disagree: safe for blep.art, explicit for BeastForge. Check that both are right.";
  const rate = (e621, philomena) => {
    d.querySelector(`input[name="e621ng_rating"][value="${e621}"]`).checked = true;
    $("philomena_tags").value = philomena ? `${philomena}, creator:someone` : "creator:someone";
  };
  rate("s", "explicit, anthro, fox");
  await check({ previews: [card("blep", "blep.art"), card("beastforge", "BeastForge")] });
  ok(summary().classList.contains("warn"), "a note makes it a warning");
  ok(summary().querySelector("li").textContent === mismatch, "note listed as is: " + summary().querySelector("li").textContent);
  setConfirm(false);
  $("upload-form").dispatchEvent(new w.Event("submit", { cancelable: true }));
  ok(confirms.at(-1).endsWith("\n\n" + mismatch), "the confirmation says it too: " + JSON.stringify(confirms.at(-1)));
  // Nearer ratings, or a box with only a dark rating, are left alone.
  for (const [e621, tags] of [["s", "suggestive, fox"], ["s", "grimdark, fox"], ["e", "questionable, fox"], ["e", "explicit, fox"]]) {
    rate(e621, tags);
    await check({ previews: [card("blep", "blep.art"), card("beastforge", "BeastForge")] });
    ok(summary().classList.contains("ok"), `no note for ${e621} and ${tags}`);
  }
  // Pawbooru's and AIBooru's rating choices count the same way (AIBooru's General is safe, its
  // Sensitive is suggestive).
  tick("pawbooru"); tick("aibooru");
  // AIBooru's and Pawbooru's artist rules are checked in checks_kinds.js.
  $("danbooru_tags").value = "artist:someone character:someone";
  $("shimmie_tags").value = "artist:someone character:someone";
  const radio = (family, value) => { d.querySelector(`input[name="${family}_rating"][value="${value}"]`).checked = true; };
  const noteNow = async () => {
    await check({ previews: [card("blep", "blep.art")] });
    const li = summary().querySelector("li");
    return li ? li.textContent : "";
  };
  rate("s", ""); radio("shimmie", "e"); radio("danbooru", "s");
  ok(await noteNow() === "The ratings disagree: safe for blep.art, explicit for Pawbooru. Check that both are right.",
     "Pawbooru's rating counts: " + summary().textContent);
  rate("e", ""); radio("danbooru", "g");
  ok(await noteNow() === "The ratings disagree: safe for AIBooru, explicit for blep.art and Pawbooru. Check that both are right.",
     "AIBooru's General counts as safe: " + summary().textContent);
  radio("danbooru", "s");
  ok(await noteNow() === "", "AIBooru's Sensitive is not safe: no note");
  tick("pawbooru", false); tick("aibooru", false);
  setConfirm(true);
  rate("s", "");

  // A site whose request couldn't be prepared.
  await check({ previews: [card("blep", "blep.art"), card("beastforge", "BeastForge", { status: "failure", message: "<b>bad</b>", requests: [] })] });
  ok(summary().classList.contains("problem"), "problem style");
  ok(/^✖ Not ready yet: the request for BeastForge couldn't be prepared\.$/.test(summary().querySelector(".check-title").textContent),
     "problem title: " + summary().querySelector(".check-title").textContent);
  ok(!summary().querySelector("b") && /BeastForge: <b>bad<\/b>/.test(summary().textContent), "messages shown as text");

  // Form errors: the red list as before, no result.
  await check({ errors: ["blep.art tags: at least 4 different tags are required (you entered 2)."], sections: ["e621ng"] });
  ok($("previews").hidden, "no result when the form has errors");
  ok(!$("form-errors").hidden && /at least 4/.test($("form-errors").textContent), "errors listed");

  // Any change hides an older result.
  const fresh = async () => { await check({ previews: [card("blep", "blep.art"), card("beastforge", "BeastForge")] }); ok(!$("previews").hidden, "result shown again"); };
  await fresh();
  $("e621ng_tags").value = "fox"; $("e621ng_tags").dispatchEvent(new w.Event("input", { bubbles: true }));
  ok($("previews").hidden, "typing hides the result");
  await fresh();
  $("dest-floofgens").click();  // a real click: its change event reaches the form
  ok($("previews").hidden, "selecting a site hides the result");
  await fresh();
  d.querySelector('#desc-buttons button.fmt').click();
  ok($("previews").hidden, "a formatting button hides the result");
  await fresh();
  $("e621ng_tags").value = "fox solo"; $("philomena_tags").value = "";
  d.querySelector('button.convert[data-from="e621ng"]').click();
  ok($("previews").hidden, "copying tags hides the result");
  await fresh();
  const img = new w.File(["x"], "fox.png", { type: "image/png", lastModified: 1 });
  const drop = new w.Event("drop", { bubbles: true, cancelable: true });
  drop.dataTransfer = { types: ["Files"], files: [img] };
  d.body.dispatchEvent(drop);
  ok($("file").files[0] === img && $("previews").hidden, "a new image hides the result");
  await fresh();
  d.querySelector('button.autotag[data-family="e621ng"]').click();
  await wait();
  ok(/anthro/.test($("e621ng_tags").value) && $("previews").hidden, "Auto-Tag adding tags hides the result");
  await fresh();
  [...$("e621ng_autotag").querySelectorAll("button")].find((b) => b.textContent === "Undo").click();
  ok(!/anthro/.test($("e621ng_tags").value) && $("previews").hidden, "Undo hides the result");
  await fresh();
  $("add-source").click();
  await fresh();
  d.querySelector("button.remove-source").click();
  ok($("previews").hidden, "removing a source hides the result");
  await fresh();
  d.querySelector('button.forget-login[data-dest="beastforge"]').click();
  await wait();
  ok($("previews").hidden, "Forget login hides the result");

  // A change while the check is still running: its answer is dropped.
  let release;
  hold = new Promise((r) => { release = r; });
  answer = { previews: [card("blep", "blep.art")] };
  $("preview").click();
  ok($("preview").disabled && $("preview").getAttribute("aria-busy") === "true", "busy while checking");
  $("e621ng_tags").value = "fox"; $("e621ng_tags").dispatchEvent(new w.Event("input", { bubbles: true }));
  release(); await wait(); hold = null;
  ok(!$("preview").hasAttribute("aria-busy"), "not busy afterwards");
  ok($("previews").hidden && !$("preview").disabled, "an answer for an older form isn't shown");
  await fresh();

  // Clear form also hides it.
  $("clear").click();
  ok($("previews").hidden, "Clear form hides the result");
})();
