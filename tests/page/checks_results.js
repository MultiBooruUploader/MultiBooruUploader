// Page checks: AIBooru group, ratings, description counter, check login, preview, copy results.
const { load, ok, wait, appJs, keyboardRule } = require("./harness");
let calls = [];
let clipboard = null;
const { w, d, $, tick, confirms } = load({
  setup(w) {
    Object.defineProperty(w.navigator, "clipboard", { value: { writeText: async (t) => { clipboard = t; } } });
  },
  fetch: async (url, opts) => {
  calls.push({ url, body: opts.body });
  let json;
  if (url === "/check-login") json = { result: { status: "success", message: "Login OK for <b>alice</b>.", on_site: false } };
  else if (url === "/preview") json = { previews: [{ id: "aibooru", platform: "AIBooru", warnings: ["one source only"],
    requests: [{ method: "POST", url: "https://aibooru.online/posts.json", auth: "HTTP Basic (API key: hidden)",
      fields: { "post[rating]": "s", "evil": "<img src=x onerror=alert(1)>" },
      file: { field: "upload[files][0]", filename: "a.png", content_type: "image/png", size: 2048 }, note: "Step 2" }] }] };
  else json = { results: [
    { id: "aibooru", platform: "AIBooru", status: "success", message: "Uploaded.", url: "https://aibooru.online/posts/5", warnings: ["w"], on_site: true },
    { id: "tantabus", platform: "Tantabus", status: "failure", message: "Bad key", url: null, warnings: [], on_site: false }] };
  return { status: 200, json: async () => json };
},
});

(async () => {
  tick("aibooru");
  ok(!d.querySelector('[data-family-fields="danbooru"]').hidden, "AIBooru tag area shown");
  ok(d.querySelector('[data-family-fields="e621ng"]').hidden, "e621ng area still hidden");
  ok(!!d.querySelector('input[name="aibooru_parent_id"]'), "AIBooru has parent field");
  ok(!!d.querySelector('input[name="tantabus_anonymous"]') && !d.querySelector('input[name="blep_anonymous"]'), "anonymous only on Philomena cards");
  const db = $("danbooru_tags");
  db.value = "1girl solo"; db.dispatchEvent(new w.Event("input"));
  ok(/10\+ general tags expected/.test($("danbooru_tag_status").textContent), "AIBooru tag hint: " + $("danbooru_tag_status").textContent);

  // danbooru -> philomena: sensitive -> suggestive
  tick("tantabus");
  d.querySelector('input[name="danbooru_rating"][value="s"]').checked = true;
  db.value = "long_hair blue_eyes smile";
  d.querySelector('button.convert[data-from="danbooru"]').click();
  ok($("philomena_tags").value === "suggestive, long hair, blue eyes, smile", "db->pm: " + $("philomena_tags").value);

  // philomena -> danbooru: questionable tag sets Questionable
  $("philomena_tags").value = "questionable, red fox, safe";
  d.querySelector('button.convert[data-from="philomena"]').click();
  ok(db.value === "red_fox", "pm->db tags: " + db.value);
  ok(d.querySelector('input[name="danbooru_rating"]:checked').value === "q", "pm->db rating q");
  ok(confirms.length === 1, "confirm before replacing non-empty box");

  // danbooru -> e621ng: sensitive -> Questionable; general -> Safe
  tick("blep");
  d.querySelector('input[name="danbooru_rating"][value="s"]').checked = true;
  db.value = "a_b c";
  d.querySelector('button.convert[data-from="danbooru"]').click();
  ok($("e621ng_tags").value === "a_b c", "db->e6 tags copied straight");
  ok(d.querySelector('input[name="e621ng_rating"]:checked').value === "q", "Sensitive -> Questionable");
  d.querySelector('input[name="e621ng_rating"][value="s"]').checked = true;
  d.querySelector('button.convert[data-from="e621ng"]').click();
  ok(d.querySelector('input[name="danbooru_rating"]:checked').value === "g", "Safe -> General");

  // description counter: bytes, shown as characters; the note only when some count as more
  $("description").value = "é".repeat(10); $("description").dispatchEvent(new w.Event("input"));
  ok(/^20 \/ 50,000 characters · emoji and accented letters count as 2–4$/.test($("description_status").textContent), "desc counter: " + $("description_status").textContent);
  $("description").value = "plain text"; $("description").dispatchEvent(new w.Event("input"));
  ok($("description_status").textContent === "10 / 50,000 characters", "plain counter: " + $("description_status").textContent);
  $("description").value = "a".repeat(50001); $("description").dispatchEvent(new w.Event("input"));
  ok($("description_status").classList.contains("warn"), "desc over limit warns");
  $("description").value = "";

  // check login: only that site's creds; keys kept
  d.querySelector('input[name="aibooru_username"]').value = "alice";
  d.querySelector('input[name="aibooru_api_key"]').value = "KEY-A";
  d.querySelector('input[name="blep_api_key"]').value = "KEY-B";
  d.querySelector('button.check-login[data-dest="aibooru"]').click();
  await wait();
  const c = calls[calls.length - 1];
  ok(c.url === "/check-login" && c.body.get("dest") === "aibooru" && c.body.get("aibooru_api_key") === "KEY-A", "check sends that site's creds");
  ok(!c.body.has("blep_api_key"), "check doesn't send other sites' keys");
  const st = d.querySelector('[data-check-status="aibooru"]');
  ok(/Login OK for <b>alice<\/b>/.test(st.textContent) && !st.querySelector("b"), "check status rendered as text");
  ok(d.querySelector('input[name="aibooru_api_key"]').value === "KEY-A", "key kept after check");

  // preview: keys kept, rendered as text
  d.querySelector('input[name="floofgens_api_key"]').value = "NOT-SENT";
  $("preview").click();
  await wait();
  const p = calls[calls.length - 1];
  ok(p.url === "/preview" && !p.body.has("floofgens_api_key"), "preview strips unticked creds");
  ok(!$("previews").hidden && d.querySelectorAll(".preview-card table tr").length === 3, "preview table rendered");
  ok(d.querySelectorAll("#preview-list img").length === 0, "preview text not HTML");
  ok(d.querySelector('input[name="aibooru_api_key"]').value === "KEY-A", "key kept after preview");
  ok(calls.filter((x) => x.url === "/upload").length === 0, "preview never posts");

  // post: progress, keys cleared, results, copy
  $("upload-form").dispatchEvent(new w.Event("submit", { cancelable: true }));
  ok(/Posting to/.test($("progress").textContent), "progress text: " + $("progress").textContent);
  await wait();
  ok($("progress").textContent === "Done: 1 posted, 1 not posted. The results are below.", "progress replaced by a summary: " + $("progress").textContent);
  ok(d.querySelector('input[name="aibooru_api_key"]').value === "", "keys cleared after post");
  ok(st.textContent === "", "check status cleared after post");
  ok(!$("dest-aibooru").checked && $("dest-tantabus").checked, "AIBooru unticked, Tantabus kept");
  ok($("previews").hidden, "preview hidden after post");
  $("copy-results").click();
  await wait();
  ok(clipboard && /OK AIBooru: Uploaded\.\n  https:\/\/aibooru\.online\/posts\/5\n  warning: w\nFAILED Tantabus: Bad key/.test(clipboard), "copied: " + JSON.stringify(clipboard));
  ok(keyboardRule(appJs), "no keyboard shortcuts in script (the Enter blocker and the suggestion list only)");

  $("clear").click();
  ok($("previews").hidden && $("results").hidden && db.value === "", "clear resets everything");
})();
