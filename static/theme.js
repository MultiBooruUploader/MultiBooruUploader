// Sets the page's theme before anything is drawn, so a dark page never flashes white: the
// choice made with the Light / Dark switch if one is remembered, otherwise the browser's
// preference. static/app.js runs the switch and explains when a choice is remembered.
(function () {
  let theme = null;
  try { theme = window.localStorage.getItem("mbu.theme"); } catch { /* storage blocked */ }
  if (theme !== "light" && theme !== "dark") {
    const dark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
    theme = dark ? "dark" : "light";
  }
  document.documentElement.dataset.theme = theme;
})();
