// Page checks: saved logins (BeastForge renders with a saved login "tester") and remembered sites.
const { load, ok, wait } = require("./harness");

// One page instance. presetSites: what localStorage holds before the script runs.
function makePage(presetSites, reply) {
  const calls = [];
  const page = load({
    storage: presetSites === undefined ? {} : { "mbu.sites": presetSites },
    fetch: async (url, opts) => {
      calls.push({ url, body: opts.body });
      return { status: 200, json: async () => reply(url, opts.body) };
    },
  });
  page.calls = calls;
  page.q = (sel) => page.d.querySelector(sel);
  page.stored = () => JSON.parse(page.w.localStorage.getItem("mbu.sites"));
  return page;
}

let saveReply = { saved: true, username: "alice", result: { status: "success", message: "Login works and is saved." } };
const reply = (url) => {
  if (url === "/credentials/save") return saveReply;
  if (url === "/credentials/forget") return { saved: false };
  if (url === "/check-login") return { result: { status: "success", message: "Login OK.", on_site: false } };
  return { results: [{ id: "blep", platform: "blep.art", status: "success", message: "Uploaded.",
                       url: "https://blep.art/posts/1", warnings: [], on_site: true }] };
};

(async () => {
  // ---- card states
  const p = makePage(undefined, reply);
  const { q } = p;
  ok(!p.html.includes("PAGE-CHECK-KEY"), "a saved key is never in the page");
  ok(!q('[data-saved-login="beastforge"]').hidden, "BeastForge shows its saved login");
  ok(q('[data-saved-login="beastforge"] [data-saved-name]').textContent === ": tester", "saved username shown");
  ok(q('[data-login-fields="beastforge"]').hidden, "BeastForge login fields hidden");
  ok(q('button.save-login[data-dest="beastforge"]').hidden, "no Save login while saved");
  ok(q('[data-save-help="beastforge"]').hidden && !q('[data-save-help="blep"]').hidden, "Save login sentence only where the button is");
  ok(q('[data-saved-login="blep"]').hidden && !q('[data-login-fields="blep"]').hidden, "blep.art shows the fields");
  ok(!q('button.save-login[data-dest="blep"]').hidden, "blep.art has Save login");

  // Check login with a saved login sends no key (the server uses the saved one).
  p.tick("beastforge");
  q('button.check-login[data-dest="beastforge"]').click();
  await wait();
  const check = p.calls.pop();
  ok(check.url === "/check-login" && check.body.get("beastforge_api_key") === "", "check login in saved state sends no key");

  // Change, then Cancel.
  q('button.change-login[data-dest="beastforge"]').click();
  ok(!q('[data-login-fields="beastforge"]').hidden && q('[data-saved-login="beastforge"]').hidden, "Change opens the fields");
  ok(!q('button.cancel-change[data-dest="beastforge"]').hidden && !q('button.save-login[data-dest="beastforge"]').hidden, "Change shows Save login and Cancel");
  ok(!q('[data-save-help="beastforge"]').hidden, "Change shows the Save login sentence");
  p.$("beastforge_api_key").value = "TYPED";
  q('button.cancel-change[data-dest="beastforge"]').click();
  ok(!q('[data-saved-login="beastforge"]').hidden && p.$("beastforge_api_key").value === "", "Cancel restores the saved state and clears the key");

  // Save login: success.
  p.tick("blep");
  q('input[name="blep_username"]').value = "alice";
  p.$("blep_api_key").value = "KEY-1";
  q('button.save-login[data-dest="blep"]').click();
  await wait();
  const save = p.calls.pop();
  ok(save.url === "/credentials/save" && save.body.get("blep_api_key") === "KEY-1" && save.body.get("dest") === "blep", "Save login sends the typed login");
  ok(!q('[data-saved-login="blep"]').hidden && q('[data-login-fields="blep"]').hidden, "saved state after Save login");
  ok(q('[data-save-help="blep"]').hidden, "Save login sentence hidden once saved");
  ok(q('[data-saved-login="blep"] [data-saved-name]').textContent === ": alice", "saved name updated");
  ok(p.$("blep_api_key").value === "", "typed key cleared after saving");
  ok(q('[data-check-status="blep"]').className.includes("ok"), "success shown");

  // Save login: the check fails, nothing changes.
  saveReply = { saved: false, result: { status: "failure", message: "Login failed." } };
  q('button.change-login[data-dest="beastforge"]').click();
  p.$("beastforge_api_key").value = "WRONG";
  q('button.save-login[data-dest="beastforge"]').click();
  await wait();
  ok(!q('[data-login-fields="beastforge"]').hidden, "fields stay open when the check fails");
  ok(q('[data-check-status="beastforge"]').textContent.includes("Not saved"), "says it was not saved");
  q('button.cancel-change[data-dest="beastforge"]').click();

  // Forget: cancelled, then confirmed.
  p.setConfirm(false);
  const before = p.calls.length;
  q('button.forget-login[data-dest="beastforge"]').click();
  await wait();
  ok(p.calls.length === before && !q('[data-saved-login="beastforge"]').hidden, "Forget asks first; No keeps the login");
  ok(p.confirms.pop().includes("BeastForge"), "confirmation names the site");
  p.setConfirm(true);
  q('button.forget-login[data-dest="beastforge"]').click();
  await wait();
  ok(p.calls.pop().url === "/credentials/forget", "Forget calls the server");
  ok(q('[data-saved-login="beastforge"]').hidden && !q('[data-login-fields="beastforge"]').hidden, "fields shown after Forget");
  ok(q('button.cancel-change[data-dest="beastforge"]').hidden, "no Cancel without a saved login");

  // ---- remembered sites
  ok(JSON.stringify(p.stored()) === JSON.stringify(["blep", "beastforge"]), "ticked sites remembered");
  p.tick("beastforge", false);
  ok(JSON.stringify(p.stored()) === JSON.stringify(["blep"]), "unticking is remembered");
  // A post unticks blep.art automatically; that is not remembered.
  p.$("upload-form").dispatchEvent(new p.w.Event("submit", { cancelable: true }));
  await wait();
  ok(!p.$("dest-blep").checked, "posted site unticked");
  ok(JSON.stringify(p.stored()) === JSON.stringify(["blep"]), "automatic untick not remembered");
  // Clear form brings back the remembered sites and keeps the saved login.
  p.$("clear").click();
  ok(p.$("dest-blep").checked, "Clear form re-ticks remembered sites");
  ok(!q('[data-saved-login="blep"]').hidden, "Clear form keeps the saved login");

  // A new page restores what was remembered; bad stored data is ignored.
  const p2 = makePage('["floofgens","aibooru"]', reply);
  ok(p2.$("dest-floofgens").checked && p2.$("dest-aibooru").checked && !p2.$("dest-blep").checked, "sites restored on load");
  ok(!p2.q('[data-dest="floofgens"].dest-fields').hidden, "restored site shows its card");
  ok(p2.$("submit").textContent === "Post Image to 2 sites", "Post button counts restored sites");
  const p3 = makePage("{broken", reply);
  ok(!p3.$("dest-blep").checked && p3.$("submit").disabled, "damaged storage ignored");
})();
