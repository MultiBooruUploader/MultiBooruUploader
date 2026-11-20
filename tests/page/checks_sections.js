// Page checks: sections, sup/sub and colour in the description Preview; long values in
// Preview requests are collapsed.
const { load, ok } = require("./harness");

const LONG = "L".repeat(5000);
const { w, d, $ } = load(async () => ({
  status: 200,
  json: async () => ({ previews: [{ id: "beastforge", platform: "BeastForge", warnings: [],
    requests: [{ method: "POST", url: "https://x.example/api", auth: "key",
      fields: { short: "kept as is", "image[description]": LONG + "<img src=x onerror=alert(1)>" } }] }] }),
}));
const wait = () => new Promise((r) => setTimeout(r, 30));

(async () => {
  const area = $("description");
  const out = $("desc-rendered");
  const show = (text) => { area.value = text; $("desc-preview").click(); };

  show("Intro\n[section=Tech Talk] Made locally.\nMore.[/section]\nAfter");
  const box = out.querySelector("details.dtext-section");
  ok(!!box && box.querySelector("summary").textContent === "Tech Talk", "titled section rendered");
  ok(/^Made locally\./.test(box.textContent.replace("Tech Talk", "")) && !box.open, "section body, collapsed");
  ok(!/\[section|\[\/section/.test(out.textContent), "no section tags left");

  show("[section]Untitled[/section] [section,expanded=E]x[/section]");
  const boxes = out.querySelectorAll("details.dtext-section");
  ok(boxes.length === 2 && boxes[0].querySelector("summary").textContent === "", "untitled section");
  ok(boxes[1].querySelector("summary").textContent === "E" && !boxes[1].open, "expanded treated as normal");

  show("[section=A]x [section=B]y[/section][/section]");
  ok(out.querySelectorAll("details details").length === 1, "nested sections");

  show("[section=T]never closed");
  ok(!out.querySelector("details") && /\[section=T\]never closed/.test(out.textContent), "unclosed left as typed");

  show('[section=<img src=x onerror=alert(1)>]<script>bad()</script>[/section]');
  ok(out.querySelectorAll("img, script").length === 0 && /<img src=x/.test(out.textContent), "section title and body stay text");

  show("x[sup]2[/sup] H[sub]2[/sub]O [color=red]red[/color]");
  ok(out.querySelector("sup").textContent === "2" && out.querySelector("sub").textContent === "2", "sup and sub");
  ok(/red/.test(out.textContent) && !/\[color/.test(out.textContent), "colour tag removed");

  show("[code][section=T]raw[/section][/code]");
  ok(!out.querySelector("details") && out.querySelector("code").textContent === "[section=T]raw[/section]", "code left raw");
  $("desc-write").click();

  // Long values collapsed in Preview requests.
  $("preview").click();
  await wait();
  const cells = Array.from(d.querySelectorAll(".preview-card td"));
  ok(cells[0].textContent === "kept as is" && !cells[0].querySelector("details"), "short value shown in full");
  const long = cells[1];
  const details = long.querySelector("details");
  const start = long.firstElementChild;
  ok(!!details && /Show all \(5,028 characters\)/.test(details.querySelector("summary").textContent), "long value collapsed: " + (details && details.querySelector("summary").textContent));
  ok(start.textContent.length < 210 && !start.hidden, "start of the value shown");
  ok(details.lastElementChild.textContent.length === 5028, "full value inside");
  ok(long.querySelectorAll("img, script").length === 0, "long value stays text");
  details.open = true;
  details.dispatchEvent(new w.Event("toggle"));
  ok(start.hidden, "start hidden when opened");
})();
