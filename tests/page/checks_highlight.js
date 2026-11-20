// Page checks: highlighted tags ([tag_boxes] highlight), the layer drawn behind each tag box.
// jsdom has no layout, so these check what is drawn, not where; the staged screenshots check
// that the boxes sit on the text.
const { load, ok } = require("./harness");

const page = load();
const { w, d, $, tick } = page;
const layer = (family) => $(`${family}_tags`).closest(".tag-field").querySelector(".tag-layer");
const marks = (family) => [...layer(family).querySelectorAll("mark")];
const names = (family) => marks(family).map((m) => m.textContent);
const markOf = (family, text) => marks(family).find((m) => m.textContent === text);
function type(family, text) {
  const area = $(`${family}_tags`);
  area.value = text;
  area.dispatchEvent(new w.Event("input", { bubbles: true }));
}
const status = (family) => $(`${family}_tag_status`).textContent;

tick("blep");
tick("beastforge");

// The layer: one per tag box, behind it, hidden from screen readers.
for (const family of ["e621ng", "philomena", "shimmie", "danbooru"]) {
  const area = $(`${family}_tags`);
  ok(area.parentNode.classList.contains("tag-field") && layer(family) &&
     layer(family).nextElementSibling === area, `${family}: the box sits in a field over its layer`);
  ok(layer(family).getAttribute("aria-hidden") === "true", `${family}: the layer is hidden from screen readers`);
}
ok(layer("e621ng").closest(".tag-field").nextElementSibling === $("e621ng_tag_status") ||
   layer("e621ng").closest(".tag-field").nextElementSibling.classList.contains("tag-suggest"),
   "the counter (or the suggestions row) still comes right after the box");

// Tag boundaries follow the counter: commas and any whitespace separate in a space box.
type("e621ng", "anthro  fox,solo\nsunset , ");
ok(JSON.stringify(names("e621ng")) === '["anthro","fox","solo","sunset"]', "space box tags: " + names("e621ng"));
ok(status("e621ng").startsWith("4 tags"), "the counter agrees: " + status("e621ng"));
ok(layer("e621ng").textContent === $("e621ng_tags").value, "the layer holds the same text, so it wraps the same");
// A comma box: only commas separate; the box covers the tag as written (inner spaces too).
type("philomena", "safe,  red  fox , oc:luna (gridanon),, creator:gridanon");
ok(JSON.stringify(names("philomena")) === '["safe","red  fox","oc:luna (gridanon)","creator:gridanon"]',
   "comma box tags: " + names("philomena"));
ok(status("philomena").startsWith("4 tags"), "the counter agrees: " + status("philomena"));
// A forgotten comma shows as one long box over two lines.
type("philomena", "safe, red fox\nsolo");
ok(JSON.stringify(names("philomena")) === '["safe","red fox\\nsolo"]', "one tag over a new line: " + JSON.stringify(names("philomena")));
type("e621ng", "fox\n");
ok(layer("e621ng").textContent === "fox\n ", "a last empty line takes a line in the layer too");

// Kinds and ratings.
type("e621ng", "artist:gridanon character:luna species:fox copyright:pokemon solo");
ok(markOf("e621ng", "artist:gridanon").classList.contains("k-artist"), "artist: is an artist");
ok(markOf("e621ng", "character:luna").classList.contains("k-character"), "character: is a character");
ok(markOf("e621ng", "species:fox").classList.contains("k-species"), "species: is a species");
ok(markOf("e621ng", "copyright:pokemon").classList.contains("k-copyright"), "copyright: is a copyright");
ok(markOf("e621ng", "solo").className === "", "an unknown kind gets the plain box: " + markOf("e621ng", "solo").className);
type("philomena", "safe, creator:gridanon, oc:luna (gridanon), artist needed, fox");
ok(markOf("philomena", "creator:gridanon").classList.contains("k-artist"), "creator: is an artist");
ok(markOf("philomena", "oc:luna (gridanon)").classList.contains("k-character"), "oc: is a character");
ok(markOf("philomena", "safe").classList.contains("is-rating") && markOf("philomena", "safe").classList.contains("r-s") &&
   !markOf("philomena", "safe").classList.contains("problem"), "safe: a rating, in Safe's colour");
// A rating selected with its checkbox is drawn too (the box is redrawn on every counter update).
const explicit = d.querySelector('input[data-rating-tag="explicit"][data-family="philomena"]');
explicit.click();
ok(markOf("philomena", "explicit") && markOf("philomena", "explicit").classList.contains("r-e"), "selected Explicit is drawn: " + names("philomena"));
type("philomena", "grimdark, fox");
ok(markOf("philomena", "grimdark").classList.contains("is-rating") &&
   ![...markOf("philomena", "grimdark").classList].some((c) => c.startsWith("r-")), "a dark rating: outlined, no colour of its own");

// Marks: only what the counter also says in words.
type("philomena", "safe, explicit, fox");
ok(markOf("philomena", "safe").classList.contains("problem") && markOf("philomena", "explicit").classList.contains("problem") &&
   !markOf("philomena", "fox").classList.contains("problem"), "safe with another rating: both marked");
ok(status("philomena").includes("safe can't go with other ratings"), "and the counter says why: " + status("philomena"));
type("philomena", "suggestive, questionable, grimdark, fox");
ok(markOf("philomena", "suggestive").classList.contains("problem") && markOf("philomena", "questionable").classList.contains("problem") &&
   !markOf("philomena", "grimdark").classList.contains("problem"), "two sexual ratings marked, the dark one not");
type("philomena", "suggestive, grimdark, fox");
ok(!marks("philomena").some((m) => m.classList.contains("problem")), "ratings that go together: no mark");
type("philomena", "fox, solo, fox");
ok(!marks("philomena").some((m) => m.classList.contains("problem")), "a repeated tag is sent once: no mark");
// A kind prefix with nothing after it, often from "artist: name".
type("e621ng", "artist: gridanon fox solo");
ok(markOf("e621ng", "artist:").classList.contains("problem"), "a bare artist: is marked");
ok(status("e621ng").includes(" · artist: needs a name right after the colon"), "the counter says so: " + status("e621ng"));
type("e621ng", "artist: character: fox");
ok(status("e621ng").includes(" · artist: and character: need a name right after the colon"), "two: " + status("e621ng"));
type("e621ng", "16:9 fox");
ok(!status("e621ng").includes("colon") && !markOf("e621ng", "16:9").classList.contains("problem"), "a tag with a colon that isn't a prefix: nothing");
type("e621ng", "commissioner: fox");
ok(!status("e621ng").includes("colon"), "only prefixes the box reads count: " + status("e621ng"));
type("philomena", "safe, creator:, fox");
ok(markOf("philomena", "creator:").classList.contains("problem") &&
   status("philomena").includes(" · creator: needs a name after the colon"), "the comma box: " + status("philomena"));

// The tag being typed stays unboxed until it's finished or the box is left.
const area = $("e621ng_tags");
area.focus();
type("e621ng", "fox sol");
ok(JSON.stringify(names("e621ng")) === '["fox"]' && layer("e621ng").textContent === "fox sol", "typing: the last tag is unboxed");
type("e621ng", "fox solo ");
ok(JSON.stringify(names("e621ng")) === '["fox","solo"]', "a space finishes it");
type("e621ng", "fox solo");
area.blur();
ok(JSON.stringify(names("e621ng")) === '["fox","solo"]', "leaving the box finishes it");
$("philomena_tags").focus();
type("philomena", "safe, red fox ");
ok(JSON.stringify(names("philomena")) === '["safe"]', "comma box: a space doesn't finish a tag");
type("philomena", "safe, red fox, ");
ok(JSON.stringify(names("philomena")) === '["safe","red fox"]', "a comma does");
$("philomena_tags").blur();
// The tag unboxed is the one at the cursor, not simply the last: editing an earlier tag.
const moveCursor = (id, at) => { $(id).setSelectionRange(at, at); d.dispatchEvent(new w.Event("selectionchange")); };
area.focus();
type("e621ng", "fox solo");
moveCursor("e621ng_tags", 3);
ok(JSON.stringify(names("e621ng")) === '["solo"]', "cursor at the end of fox: fox unboxed, solo boxed: " + names("e621ng"));
moveCursor("e621ng_tags", 0);
ok(JSON.stringify(names("e621ng")) === '["fox","solo"]', "cursor before every tag: all boxed");
moveCursor("e621ng_tags", 6);
ok(JSON.stringify(names("e621ng")) === '["fox"]', "cursor inside solo: solo unboxed");
area.blur();
$("philomena_tags").focus();
type("philomena", "safe, red fox , solo");
moveCursor("philomena_tags", 14);
ok(JSON.stringify(names("philomena")) === '["safe","solo"]', "comma box: the cursor after red fox's space still edits it: " + names("philomena"));
$("philomena_tags").blur();
// Only a layer whose drawing changes is rebuilt: typing in one box leaves the others' marks.
type("e621ng", "fox solo");
const before = marks("e621ng")[0];
type("philomena", "safe, fox, solo, sky");
ok(marks("e621ng")[0] === before, "typing in another box doesn't rebuild this one's layer");
type("e621ng", "fox solo sky");
ok(marks("e621ng")[0] !== before, "its own change does");

// Tag text is only ever text.
type("e621ng", "<b>x</b> <img src=x onerror=alert(1)>");
ok(!layer("e621ng").querySelector("b, img") && names("e621ng").includes("<b>x</b>"), "markup in a tag stays text");

// Redrawn when another feature changes the box: copying tags to the other box.
type("e621ng", "artist:gridanon anthro red_fox solo");
type("philomena", "");
d.querySelector('[data-convert-from="e621ng"] button').click();
ok(names("philomena").includes("red fox") && markOf("philomena", "creator:gridanon") &&
   markOf("philomena", "creator:gridanon").classList.contains("k-artist"), "after Copy: " + names("philomena"));

// Start over empties the layers.
$("clear").click();
ok(marks("e621ng").length === 0 && marks("philomena").length === 0, "Start over clears the boxes and layers");

// A kind learned from a suggestion colours a tag already in the box, with no change to its text.
(async () => {
  const sp = load({ fetch: async (url) => ({ status: 200, json: async () => (url === "/tags/suggest"
    ? { tags: [{ name: "red_fox", count: 98200, category: "species" }] } : { results: [] }) }) });
  sp.tick("blep");
  const a = sp.$("e621ng_tags");
  a.focus();
  a.value = "red_fox solo red_f";
  a.setSelectionRange(a.value.length, a.value.length);
  a.dispatchEvent(new sp.w.Event("input", { bubbles: true }));
  const first = () => a.closest(".tag-field").querySelector("mark");
  ok(first().textContent === "red_fox" && first().className === "", "not known yet: the plain box");
  await new Promise((r) => setTimeout(r, 400));
  ok(first().classList.contains("k-species"), "learned from the suggestions: species: " + first().className);
})();

// Colours off ([suggestions] colors = false): plain boxes, ratings still outlined, marks still shown.
{
  const { w: w2, $: $2, tick: tick2 } = load({ setup: (_w, doc) => { doc.getElementById("upload-form").dataset.suggestColors = "off"; } });
  tick2("beastforge");
  const a = $2("philomena_tags");
  a.value = "safe, explicit, creator:gridanon, fox";
  a.dispatchEvent(new w2.Event("input", { bubbles: true }));
  const ms = [...a.closest(".tag-field").querySelectorAll("mark")];
  ok(ms.length === 4 && !ms.some((m) => [...m.classList].some((c) => c.startsWith("k-") || c.startsWith("r-"))),
     "colours off: no kind or rating colours");
  ok(ms[0].classList.contains("is-rating") && ms[0].classList.contains("problem"), "colours off: the outline and the mark stay");
}
// Highlighting off ([tag_boxes] highlight = false), and a browser without what it needs: the plain box.
for (const [what, options] of [["highlight off", { setup: (_w, doc) => { doc.getElementById("upload-form").dataset.highlightTags = "off"; } }],
                               ["an older browser", { oldBrowser: true }]]) {
  const { w: w3, d: d3, $: $3, tick: tick3 } = load(options);
  tick3("blep");
  $3("e621ng_tags").value = "artist: fox";
  $3("e621ng_tags").dispatchEvent(new w3.Event("input", { bubbles: true }));
  ok(!d3.querySelector(".tag-field, .tag-layer"), `${what}: no layer`);
  ok($3("e621ng_tag_status").textContent.includes("artist: needs a name"), `${what}: the counter still says it`);
}
