// Page checks: source boxes (Add another source, ×, paste split, Clear) and Enter never posts.
const { load, ok } = require("./harness");
const { w, d, $, tick, confirms, calls } = load();

const boxes = () => Array.from(d.querySelectorAll("#source-list input.source"));
const add = $("add-source");
const input = (el) => el.dispatchEvent(new w.Event("input", { bubbles: true }));

ok(boxes().length === 1 && !boxes()[0].parentElement.querySelector(".remove-source"), "one box, no ×");
ok(!add.disabled, "Add another source enabled");

add.click();
ok(boxes().length === 2 && d.activeElement === boxes()[1], "second box added and focused");
ok(boxes()[1].name === "sources" && boxes()[1].getAttribute("aria-label") === "Source 2", "named and labelled");
ok(!!boxes()[1].parentElement.querySelector(".remove-source"), "added box has ×");

// Live check marks the box and names it.
boxes()[0].value = "https://a.example/1";
boxes()[1].value = "https://a.example/1";
input(boxes()[1]);
ok(/source 2 is a duplicate/.test($("sources_status").textContent), "duplicate named: " + $("sources_status").textContent);
ok(boxes()[1].classList.contains("invalid") && !boxes()[0].classList.contains("invalid"), "only the bad box marked");
boxes()[1].value = "nope";
input(boxes()[1]);
ok(/source 2 isn't an http\(s\) link/.test($("sources_status").textContent), "bad link named");

// × removes the box and clears the warning.
boxes()[1].parentElement.querySelector(".remove-source").click();
ok(boxes().length === 1 && $("sources_status").textContent === "", "× removes the box");

// The limit disables the button.
for (let i = 0; i < 12; i++) add.click();
ok(boxes().length === 10 && add.disabled, "stops at 10, button disabled");
boxes()[9].parentElement.querySelector(".remove-source").click();
ok(!add.disabled, "button enabled again below 10");
$("clear").click();
ok(boxes().length === 1 && boxes()[0].value === "", "Clear form leaves one empty box");

// Pasting several lines splits them into boxes.
const first = boxes()[0];
first.focus();
const paste = new w.Event("paste", { bubbles: true, cancelable: true });
paste.clipboardData = { getData: () => "https://a.example/1\r\n\r\nhttps://b.example/2\nhttps://c.example/3\n", files: [], types: ["text/plain"] };
first.dispatchEvent(paste);
ok(paste.defaultPrevented, "multi-line paste handled");
ok(boxes().map((b) => b.value).join(" ") === "https://a.example/1 https://b.example/2 https://c.example/3",
   "split into boxes: " + boxes().map((b) => b.value).join(" "));
const one = new w.Event("paste", { bubbles: true, cancelable: true });
one.clipboardData = { getData: () => "https://d.example/4", files: [], types: ["text/plain"] };
boxes()[2].dispatchEvent(one);
ok(!one.defaultPrevented, "one-line paste left to the browser");

// Every box is sent as its own "sources" field.
ok(new w.FormData($("upload-form")).getAll("sources").length === 3, "three sources fields sent");

// Closing the tab warns when only a source is filled in.
$("clear").click();
boxes()[0].value = "https://a.example/1";
const leave = new w.Event("beforeunload", { cancelable: true });
w.dispatchEvent(leave);
ok(leave.defaultPrevented, "unsaved-content warning includes sources");
$("clear").click();

// Enter in a one-line box never submits; Enter in the description still types a new line.
tick("blep");
let submitted = 0;
$("upload-form").addEventListener("submit", () => submitted++);
for (const el of [boxes()[0], d.querySelector('input[name="blep_username"]'), $("blep_api_key")]) {
  const key = new w.KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true });
  el.dispatchEvent(key);
  ok(key.defaultPrevented, "Enter cancelled in " + (el.id || el.name));
}
const descKey = new w.KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true });
$("description").dispatchEvent(descKey);
ok(!descKey.defaultPrevented, "Enter allowed in the description");
ok(submitted === 0 && confirms.length === 0 && calls.length === 0, "nothing posted");
