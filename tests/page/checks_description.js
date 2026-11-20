// Page checks: description editor (DText buttons, Write / Preview, safe rendering).
const { load, ok } = require("./harness");
const { w, d, $ } = load();

const area = $("description");
const click = (title) => d.querySelector(`#desc-buttons button[title="${title}"]`).click();
const select = (start, end) => area.setSelectionRange(start, end);

ok(d.querySelectorAll("#desc-buttons button.fmt").length === 8, "8 formatting buttons");

// Wrap a selection.
area.value = "make this bold";
select(10, 14);
click("Bold");
ok(area.value === "make this [b]bold[/b]", "bold wraps selection: " + area.value);
ok(area.selectionStart === 13 && area.selectionEnd === 17, "selection kept on the wrapped text");

// No selection: cursor goes between the tags.
area.value = "x ";
select(2, 2);
click("Spoiler");
ok(area.value === "x [spoiler][/spoiler]" && area.selectionStart === 11, "empty spoiler, cursor inside");

// Heading starts its own line.
area.value = "Intro";
select(5, 5);
click("Heading");
ok(area.value === "Intro\nh2. ", "heading on a new line: " + JSON.stringify(area.value));
ok(/characters/.test($("description_status").textContent), "counter updated by a button");

// Preview renders the tags; Write returns to the text box.
area.value = "h2. Title\n[b]B[/b] [i]I[/i] [u]U[/u] [s]S[/s] [spoiler]secret[/spoiler]\n" +
             "[quote]quoted[/quote]\n[code][b]raw[/b][/code]";
$("desc-preview").click();
const out = $("desc-rendered");
ok(!out.hidden && area.hidden, "preview shown, text box hidden");
ok(out.querySelector("h2").textContent === "Title", "heading rendered");
ok(out.querySelector("strong").textContent === "B" && out.querySelector("em").textContent === "I" &&
   out.querySelector("u").textContent === "U" && out.querySelector("s").textContent === "S", "inline tags rendered");
ok(out.querySelector(".spoiler").textContent === "secret", "spoiler rendered");
ok(out.querySelector("blockquote").textContent === "quoted", "quote rendered");
ok(out.querySelector("code").textContent === "[b]raw[/b]", "code left raw");
ok(d.querySelector('#desc-buttons button[title="Bold"]').disabled, "buttons disabled while previewing");
ok($("desc-preview").getAttribute("aria-selected") === "true", "Preview tab selected");

// Nothing typed can become live HTML.
area.value = '<img src=x onerror=alert(1)> [b]<script>bad()</script>[/b] [i]"q"[/i]';
$("desc-preview").click();
ok(out.querySelectorAll("img, script").length === 0 && /<img src=x/.test(out.textContent), "HTML shown as text");

$("desc-write").click();
ok(!area.hidden && out.hidden && !d.querySelector('#desc-buttons button[title="Bold"]').disabled, "back to Write");

// Empty preview, and Clear form returns to Write.
area.value = "";
$("desc-preview").click();
ok(/Nothing to preview/.test(out.textContent), "empty preview message");
$("clear").click();
ok(!area.hidden && out.hidden, "Clear form returns to Write");

// The text sent is exactly what was typed (DText); conversion happens on the server.
area.value = "[b]x[/b]";
ok(new w.FormData($("upload-form")).get("description") === "[b]x[/b]", "form sends the DText as typed");
