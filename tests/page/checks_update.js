// Page checks: the update notice. A banner only for a newer version that wasn't dismissed;
// nothing when there's nothing new or the check fails; text from the answer is only text.
const { load, ok, wait } = require("./harness");

const newer = (version, url = "https://github.com/MultiBooruUploader/MultiBooruUploader/releases/tag/v" + version) =>
  async () => ({ status: 200, json: async () => ({ newer: { version, url } }) });

(async () => {
  // A newer version: the banner, its text and link.
  {
    const { $ } = load({ updateFetch: newer("1.1.0") });
    ok($("update-banner").hidden, "hidden until the answer arrives");
    await wait();
    ok(!$("update-banner").hidden, "shown for a newer version");
    ok($("update-text").textContent === "Version 1.1.0 is available.", "text: " + $("update-text").textContent);
    ok($("update-link").href === "https://github.com/MultiBooruUploader/MultiBooruUploader/releases/tag/v1.1.0", "link: " + $("update-link").href);
    ok($("update-link").target === "_blank" && /noopener/.test($("update-link").rel), "opens in a new tab, no opener");
  }

  // Dismiss: hidden and remembered for that version; a later version shows again.
  {
    const first = load({ updateFetch: newer("1.1.0") });
    await wait();
    first.$("update-dismiss").click();
    ok(first.$("update-banner").hidden, "Dismiss hides it");
    const stored = first.w.localStorage.getItem("mbu.update.dismissed");
    ok(stored === "1.1.0", "dismissed version remembered: " + stored);
    const again = load({ updateFetch: newer("1.1.0"), storage: { "mbu.update.dismissed": "1.1.0" } });
    await wait();
    ok(again.$("update-banner").hidden, "stays hidden for the dismissed version");
    const later = load({ updateFetch: newer("1.2.0"), storage: { "mbu.update.dismissed": "1.1.0" } });
    await wait();
    ok(!later.$("update-banner").hidden, "a later version shows again");
  }

  // Nothing new, a failed check, a broken answer: no banner.
  for (const [what, fetch] of [
    ["nothing new", async () => ({ status: 200, json: async () => ({}) })],
    ["the check fails", async () => { throw new Error("offline"); }],
    ["a broken answer", async () => ({ status: 200, json: async () => { throw new Error("bad json"); } })],
    ["an odd answer", async () => ({ status: 200, json: async () => ({ newer: { version: 2 } }) })],
  ]) {
    const { $ } = load({ updateFetch: fetch });
    await wait();
    ok($("update-banner").hidden, "no banner when " + what);
  }

  // Text from the answer is never page code.
  {
    const { $ } = load({ updateFetch: newer("<b>9</b>") });
    await wait();
    ok(!$("update-banner").querySelector("b") && /<b>9<\/b>/.test($("update-text").textContent), "version shown as text");
  }
})();
