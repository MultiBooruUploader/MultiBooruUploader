// Page checks: per-site size limits come from the page (data-file-limits).
const { load, ok, appJs } = require("./harness");
let fileList = [];
const { w, d, $, tick } = load({
  setup(w, d) {
    Object.defineProperty(d.getElementById("file"), "files",
      { get: () => fileList, set: (v) => { fileList = v; }, configurable: true });
  },
});

{ const code = appJs.split(/\r?\n/).filter((l) => !l.trim().startsWith("//")).join(" ");
  ok(!/e621ng|philomena|danbooru|shimmie/i.test(code), "the page script's code names no site group"); }
ok(JSON.parse($("dest-blep").dataset.fileLimits).max_gif_mb === 20, "blep.art GIF limit on the page");
ok(JSON.parse($("dest-pawbooru").dataset.fileLimits).max_gif_mb === undefined, "Pawbooru has no GIF limit");

tick("blep");
tick("pawbooru");
const gif = new w.File(["x"], "big.gif", { type: "image/gif" });
Object.defineProperty(gif, "size", { value: 21 * 1024 * 1024 });
fileList = [gif];
$("file").dispatchEvent(new w.Event("change"));
const text = $("file-warnings").textContent;
ok(/blep\.art limits GIFs to 20 MB\./.test(text), "GIF warning for blep.art: " + text);
ok(!/Pawbooru limits/.test(text), "no GIF warning for Pawbooru");
