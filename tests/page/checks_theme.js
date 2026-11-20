// Page checks: the light/dark switch (a sliding toggle, on = dark). The page starts on the browser's preference; a choice
// is remembered only when it differs from it, and choosing the preferred one forgets it, so
// the page follows the browser again. Start over leaves the theme alone.
const { load, ok } = require("./harness");

const theme = (d) => d.documentElement.dataset.theme;
// What the switch says: "dark" when on, "light" when off.
const pressed = (d) => (d.getElementById("theme-toggle").getAttribute("aria-checked") === "true" ? "dark" : "light");
// Choose a theme by clicking the switch (only if it isn't already on that theme).
const button = (d, which) => ({ click() { if (theme(d) !== which) d.getElementById("theme-toggle").click(); } });
const saved = (w) => w.localStorage.getItem("mbu.theme");

// The browser's preference, both ways.
{
  const { d } = load();
  ok(theme(d) === "light" && pressed(d) === "light", "light browser: light, Light pressed");
  const t = d.getElementById("theme-toggle");
  ok(t.getAttribute("role") === "switch" && t.getAttribute("aria-label") === "Dark theme", "a labelled switch");
  t.click(); t.click();
  ok(theme(d) === "light", "two clicks: back where it was");
}
{
  const { w, d, setColorScheme } = load({ colorScheme: "dark" });
  ok(theme(d) === "dark" && pressed(d) === "dark", "dark browser: dark, Dark pressed");
  // Nothing chosen: the page follows the browser when its preference changes.
  setColorScheme("light");
  ok(theme(d) === "light" && pressed(d) === "light", "follows the browser while nothing is chosen");
  // A choice that differs is remembered, and the browser no longer moves it.
  button(d, "dark").click();
  ok(theme(d) === "dark" && pressed(d) === "dark" && saved(w) === "dark", "Dark chosen and remembered");
  setColorScheme("dark"); setColorScheme("light");
  ok(theme(d) === "dark", "a chosen theme stays when the browser changes");
  // Choosing what the browser prefers forgets the choice: following again.
  button(d, "light").click();
  ok(theme(d) === "light" && saved(w) === null, "choosing the browser's theme forgets the choice");
  setColorScheme("dark");
  ok(theme(d) === "dark", "and the page follows the browser again");
  // Start over leaves the theme alone.
  button(d, "light").click();
  w.confirm = () => true;
  d.getElementById("clear").click();
  ok(theme(d) === "light" && saved(w) === "light", "Start over keeps the theme");
}

// A remembered choice is used on the next visit, whatever the browser prefers.
{
  const { d } = load({ storage: { "mbu.theme": "dark" } });
  ok(theme(d) === "dark" && pressed(d) === "dark", "remembered Dark on a light browser");
}
{
  const { d } = load({ colorScheme: "dark", storage: { "mbu.theme": "blue" } });
  ok(theme(d) === "dark", "an unknown saved value is ignored");
}

// Storage blocked: the switch still works, nothing is remembered.
{
  const { d } = load({ setup(w) {
    Object.defineProperty(w, "localStorage", { get() { throw new Error("blocked"); }, configurable: true });
  } });
  ok(theme(d) === "light", "starts on the browser's preference with storage blocked");
  button(d, "dark").click();
  ok(theme(d) === "dark" && pressed(d) === "dark", "the switch works with storage blocked");
}
