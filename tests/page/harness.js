// Shared set-up for the page checks: loads the rendered page and static/app.js in jsdom.
// Usage from a check file: node checks_x.js <page.html> <app.js>
//
// load(options), where options is a fetch function or an object with:
//   fetch(url, opts)  replaces the default fetch (which records calls and answers {results: []})
//   storage           {key: value} put into localStorage before the script runs
//   setup(w, d)       anything else to prepare before the script runs (stubs, clipboard…)
//   updateFetch(url)  answers the update check (default: no newer version; not recorded)
//   colorScheme       the browser's preferred theme, "light" (default) or "dark"
// Returns { w, d, $, tick, confirms, setConfirm, calls, html, setColorScheme }.
// static/theme.js runs before static/app.js, as in the page's <head>.
const fs = require("fs");
const { JSDOM } = require("jsdom");

const [, , pagePath, jsPath] = process.argv;
const html = fs.readFileSync(pagePath, "utf8").replace(/<script src="[^"]*app\.js"><\/script>/, "");
const appJs = fs.readFileSync(jsPath, "utf8");
const themeJs = fs.readFileSync(require("path").join(require("path").dirname(jsPath), "theme.js"), "utf8");

function load(options = {}) {
  if (typeof options === "function") options = { fetch: options };
  const dom = new JSDOM(html, { runScripts: "outside-only", url: "http://127.0.0.1:5000/" });
  const w = dom.window;
  const d = w.document;
  // Browser features jsdom lacks.
  w.TextEncoder = TextEncoder;
  w.URL.createObjectURL = () => "blob:x";
  w.URL.revokeObjectURL = () => {};
  const confirms = [];
  let answer = true;
  w.confirm = (m) => { confirms.push(m); return answer; };
  const calls = [];
  const postFetch = options.fetch || (async (url, opts) => {
    calls.push({ url, body: opts.body });
    return { status: 200, json: async () => ({ results: [] }) };
  });
  // The page asks for Auto-Tag's status when it loads. Answered here (not recorded) unless a
  // check passes autotagFetch; by default both taggers are available and downloaded.
  w.fetch = (url, opts) => (String(url).startsWith("/autotag/")
    ? (options.autotagFetch || defaultAutotag)(url, opts)
    : String(url) === "/update/status"
      ? (options.updateFetch || (async () => ({ status: 200, json: async () => ({}) })))(url, opts)
      : postFetch(url, opts));
  for (const [key, value] of Object.entries(options.storage || {})) w.localStorage.setItem(key, value);
  // matchMedia, which jsdom lacks: only the dark-theme query, with change listeners.
  const scheme = { dark: options.colorScheme === "dark", listeners: [] };
  w.matchMedia = (query) => ({
    media: query,
    get matches() { return query === "(prefers-color-scheme: dark)" && scheme.dark; },
    addEventListener: (type, fn) => { if (type === "change") scheme.listeners.push(fn); },
  });
  const setColorScheme = (value) => { scheme.dark = value === "dark"; scheme.listeners.forEach((fn) => fn()); };
  // What highlighted tags need, which jsdom lacks (no layout: sizes are 0). A check passes
  // oldBrowser to load the page as a browser without them.
  if (!options.oldBrowser) {
    w.ResizeObserver = class { observe() {} disconnect() {} };
    w.CSS = { supports: () => true };
  }
  if (options.setup) options.setup(w, d);
  w.eval(themeJs);
  w.eval(appJs);
  const $ = (id) => d.getElementById(id);
  const tick = (id, on = true) => {
    const box = $("dest-" + id);
    box.checked = on;
    box.dispatchEvent(new w.Event("change"));
  };
  return { w, d, $, tick, confirms, calls, html, setConfirm: (v) => { answer = v; }, setColorScheme };
}

function autotagStatus(overrides = {}) {
  const kind = (name, size) => ({ available: true, reason: "", installed: true, space: "",
    model: { name, size }, download: { state: "idle", done: 0, total: 0, message: "" } });
  const body = { kinds: { furry: kind("Hydra 3.5", 2106857330),
                          anime: kind("WD EVA02-Large Tagger v3", 1260744467) },
                 busy: false, max_new_tags: 150,
                 libraries: { state: "ready", done: 0, total: 0, message: "",
                              download_size: 50000000, installed_size: 160000000 } };
  for (const [k, v] of Object.entries(overrides)) Object.assign(k === "libraries" ? body.libraries : body.kinds[k], v);
  return body;
}
async function defaultAutotag(url) {
  if (url === "/autotag/status") return { status: 200, ok: true, json: async () => autotagStatus() };
  return { status: 500, ok: false, json: async () => ({ errors: ["not expected in this check"] }) };
}

function ok(condition, message) {
  console.log((condition ? "PASS " : "FAIL ") + message);
  if (!condition) process.exitCode = 1;
}

const wait = () => new Promise((r) => setTimeout(r, 30));

// The "no keyboard shortcuts that post" rule: exactly two keydown handlers, the form's Enter
// blocker and the tag suggestion list's (arrows, Enter on a highlighted suggestion, Escape),
// no keyup or keypress, and the list's handler never submits, clicks or sends anything.
function keyboardRule(js) {
  const count = (js.match(/keydown/g) || []).length;
  const start = js.indexOf('area.addEventListener("keydown"');
  const end = start < 0 ? -1 : js.indexOf("\n    });", start);
  const listHandler = end < 0 ? "" : js.slice(start, end);
  return count === 2 && !/keyup|keypress/.test(js) && listHandler.length > 0 &&
    !/submit|\.click\(|postForm|fetch\(/.test(listHandler);
}

module.exports = { load, ok, wait, appJs, autotagStatus, keyboardRule };  // appJs: the script's source text
