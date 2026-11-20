// Page checks: the BeastForge & Tantabus Rating checkboxes. The tag box keeps the rating tags;
// selecting one adds its tag at the start, deselecting removes it, and rating tags typed in the
// box select the boxes. Safe goes alone; one sexual and one dark rating at most, as the sites
// require; a short note says what was deselected.
const { load, ok } = require("./harness");
const { w, d, $, tick } = load();

const box = $("philomena_tags");
const check = (tag) => d.querySelector(`input[data-rating-tag="${tag}"]`);
const selected = () => [...d.querySelectorAll("input[data-rating-tag]")].filter((c) => c.checked)
  .map((c) => c.dataset.ratingTag).join(",");
const note = () => $("philomena_rating_note").textContent;
const status = () => $("philomena_tag_status").textContent;
const type = (text) => { box.value = text; box.dispatchEvent(new w.Event("input", { bubbles: true })); };

ok(d.querySelectorAll("input[data-rating-tag]").length === 7, "seven rating checkboxes");
ok([...d.querySelectorAll("input[data-rating-tag]")].every((c) => !c.name), "no name: only the box is sent");
ok(selected() === "", "nothing selected at first");
tick("beastforge");

// Selecting writes the tag at the start of the box.
type("anthro, fox");
check("explicit").click();
ok(box.value === "explicit, anthro, fox", "explicit added first: " + box.value);
check("grimdark").click();
check("grotesque").click();
ok(box.value === "explicit, grimdark, grotesque, anthro, fox", "a mix the sites allow: " + box.value);
ok(note() === "", "no note when nothing was deselected");
ok(!/sexual|dark|safe can't/.test(status()), "counter is happy: " + status());

// One per group: the other one in the group is deselected, with a note.
check("questionable").click();
ok(selected() === "questionable,grimdark,grotesque", "explicit deselected: " + selected());
ok(box.value === "questionable, grimdark, grotesque, anthro, fox", "box follows: " + box.value);
ok(note() === "Deselected explicit (one sexual rating at most).", "note: " + note());
check("semi-grimdark").click();
ok(note() === "Deselected grimdark (one dark rating at most).", "dark note: " + note());

// Safe goes alone, both ways.
check("safe").click();
ok(selected() === "safe" && box.value === "safe, anthro, fox", "safe clears the rest: " + box.value);
ok(note() === "Deselected questionable, semi-grimdark and grotesque (safe can't go with other ratings).", "safe note: " + note());
check("suggestive").click();
ok(selected() === "suggestive" && box.value === "suggestive, anthro, fox", "a rating clears safe: " + box.value);
ok(note() === "Deselected safe (safe can't go with other ratings).", "note: " + note());

// Deselecting removes the tag; typing clears the note.
check("suggestive").click();
ok(box.value === "anthro, fox" && selected() === "", "deselected and removed: " + box.value);
type("anthro, fox, Grimdark");
ok(note() === "", "typing clears the note");

// Typed or pasted rating tags select the boxes; the counter flags what the sites refuse.
ok(selected() === "grimdark", "typed tag selects its box (any case): " + selected());
type("safe, explicit, suggestive, semi-grimdark, grimdark, fox");
ok(/safe can't go with other ratings/.test(status()) && /one sexual rating at most/.test(status()) &&
   /one dark rating at most/.test(status()), "counter: " + status());
ok(selected() === "safe,suggestive,explicit,semi-grimdark,grimdark", "boxes show what's typed: " + selected());

// Copy these tags from another box fills the checkboxes too.
tick("blep");
$("e621ng_tags").value = "fox solo smile wolf";
d.querySelector('input[name="e621ng_rating"][value="e"]').checked = true;
w.confirm = () => true;
d.querySelector('[data-convert-from="e621ng"] button').click();
ok(box.value === "explicit, fox, solo, smile, wolf" && selected() === "explicit", "copied rating selected: " + selected());

// Start over clears the boxes and the note.
check("safe").click();
$("clear").click();
ok(selected() === "" && note() === "", "Start over clears them");
