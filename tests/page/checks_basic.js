// Page checks: show/hide, tag hints, convert, file warnings, submit, results, XSS-safe output.
const { load, ok } = require("./harness");
let fetchBody = null;
const { w, d, $, tick, confirms } = load(async (url, opts) => { fetchBody = opts.body; return { status: 200, json: async () => ({ results: [
  { id: "blep", platform: "blep.art", status: "success", message: "Uploaded.", url: "https://blep.art/posts/1", warnings: [], on_site: true },
  { id: "floofgens", platform: "floofgens", status: "failure", message: "This image is already on this site.", url: "https://floofgens.net/posts/2", warnings: [], on_site: true },
  { id: "beastforge", platform: "BeastForge", status: "failure", message: "API key missing or invalid.", url: null, warnings: ["w1"], on_site: false },
  { id: "tantabus", platform: "Tantabus", status: "failure", message: "<img src=x onerror=alert(1)>", url: "javascript:alert(1)", warnings: [], on_site: false },
]})}; });

// initial state
ok($("dz-preview").hidden && !$("dz-prompt").hidden, "drop zone shows prompt initially");
ok(d.querySelector('[data-family-fields="e621ng"]').hidden, "e621ng tag area hidden before ticking");
tick("blep");
ok(!d.querySelector('[data-family-fields="e621ng"]').hidden, "e621ng tag area shown after ticking blep");
ok(!d.querySelector('.dest-fields[data-dest="blep"]').hidden, "blep credentials shown");
ok(d.querySelector('[data-family-fields="e621ng"] [data-convert-from="e621ng"]').hidden, "convert hidden while only one group ticked");
tick("beastforge");
ok(!d.querySelector('[data-family-fields="e621ng"] [data-convert-from="e621ng"]').hidden, "convert shown when both groups ticked");

// tag hints: BeastForge body-type rule appears only when BeastForge ticked
const pm = $("philomena_tags"); pm.value = "safe, pony, solo"; pm.dispatchEvent(new w.Event("input"));
ok(/missing body-type tag \(BeastForge\)/.test($("philomena_tag_status").textContent), "body-type warning for BeastForge: " + $("philomena_tag_status").textContent);

// convert e621ng -> philomena with rating
const e6 = $("e621ng_tags"); e6.value = "orange_fur fox solo smile Fox"; d.querySelector('input[name="e621ng_rating"][value="q"]').checked = true;
pm.value = "";
d.querySelector('button.convert[data-from="e621ng"]').click();
ok(pm.value === "questionable, orange fur, fox, solo, smile", "e6->pm: " + pm.value);
ok(confirms.length === 0, "no confirm when target empty");
// convert philomena -> e621ng (target non-empty => confirm)
pm.value = "explicit, red fox, creator:some name, anthro, safe";
d.querySelector('button.convert[data-from="philomena"]').click();
ok(e6.value === "red_fox some_name anthro", "pm->e6, creator: dropped for blep.art: " + e6.value);
ok(d.querySelector('input[name="e621ng_rating"]:checked').value === "e", "rating radio set to explicit");
ok(confirms.length === 1, "confirm asked when target not empty");

// file type warning: webp + BeastForge
const file = new w.File(["x"], "pic.webp", { type: "image/webp" });
const dt = { files: [file] };
Object.defineProperty($("file"), "files", { value: [file], configurable: true });
$("file").dispatchEvent(new w.Event("change"));
ok(!$("file-warnings").hidden && /BeastForge doesn't accept \.webp/.test($("file-warnings").textContent), "webp warning: " + $("file-warnings").textContent);
ok(!/blep/.test($("file-warnings").textContent), "no warning for blep (accepts webp)");
ok(!$("dz-preview").hidden && /pic\.webp/.test($("dz-name").textContent), "preview shows file name");

// submit: confirm for warnings, unselected creds stripped, results + untick
tick("tantabus");
d.querySelector('input[name="blep_api_key"]').value = "K1";
d.querySelector('input[name="floofgens_api_key"]').value = "SHOULD-NOT-BE-SENT";
$("upload-form").dispatchEvent(new w.Event("submit", { cancelable: true }));
setTimeout(() => {
  ok(confirms.length === 2, "confirm before posting with file-type warnings");
  ok(fetchBody && !fetchBody.has("floofgens_api_key"), "unticked site's API key not sent");
  ok(fetchBody.get("blep_api_key") === "K1", "ticked site's API key sent");
  ok(d.querySelector('input[name="blep_api_key"]').value === "", "API keys cleared after submit");
  ok(!$("dest-blep").checked, "blep unticked after success");
  ok(!$("dest-beastforge").checked === false, "BeastForge stays ticked after failure");
  ok(!$("untick-note").hidden, "untick note shown");
  const items = d.querySelectorAll("#result-list li");
  ok(items.length === 4, "4 result cards");
  ok(d.querySelectorAll("#result-list img").length === 0 && /<img/.test(items[3].textContent), "remote text rendered as text, not HTML");
  ok(items[3].querySelectorAll("a").length === 0, "javascript: link not rendered");
  ok(items[0].querySelector("a").href === "https://blep.art/posts/1", "https link rendered");
  // clear form
  $("clear").click();
  console.log("tags:", JSON.stringify(e6.value), "preview hidden:", $("dz-preview").hidden, "results hidden:", $("results").hidden, "bf checked:", $("dest-beastforge").checked, "files:", $("file").files.length);
}, 50);
