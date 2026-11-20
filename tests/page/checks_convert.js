// Page checks: one "Copy these tags" button per tag section, copying only between boxes of the
// same tag style (furry: blep.art & floofgens, BeastForge & Tantabus, Pawbooru; anime: AIBooru).
const { load, ok } = require("./harness");
const { w, d, $, tick, confirms, setConfirm } = load();

ok(d.querySelectorAll("button.convert").length === 4, "one copy button per tag section");
const styles = Object.fromEntries([...d.querySelectorAll("fieldset.family")].map((f) => [f.dataset.family, f.dataset.tagStyle]));
ok(styles.e621ng === "furry" && styles.philomena === "furry" && styles.shimmie === "furry" && styles.danbooru === "anime",
   "each tag section carries its style: " + JSON.stringify(styles));
tick("blep");
ok(d.querySelector('[data-convert-from="e621ng"]').hidden, "hidden with only one group ticked");

const row = d.querySelector('[data-convert-from="e621ng"]');
const button = row.querySelector("button");
const note = row.querySelector(".convert-note");
const aibRow = d.querySelector('[data-convert-from="danbooru"]');
const NOTE = "Tags aren't copied between the furry and anime sites' boxes: their tags differ.";

// A furry box and AIBooru only: no button either way, a note instead.
tick("aibooru");
ok(!row.hidden && button.hidden && !note.hidden && note.textContent === NOTE, "furry + AIBooru: note, no button: " + note.textContent);
ok(!aibRow.hidden && aibRow.querySelector("button").hidden &&
   aibRow.querySelector(".convert-note").textContent === "Tags aren't copied between the anime and furry sites' boxes: their tags differ.",
   "AIBooru's box says so too: " + aibRow.querySelector(".convert-note").textContent);
ok(row.querySelector(".hint").hidden, "the copy hint is hidden with the button");

// Another furry box: the button names it; AIBooru isn't offered.
tick("tantabus");
ok(!button.hidden && note.hidden && button.textContent === "Copy these tags to the BeastForge & Tantabus box →",
   "names the single furry target: " + button.textContent);
ok(aibRow.querySelector("button").hidden && !aibRow.querySelector(".convert-note").hidden, "AIBooru still has only the note");
tick("pawbooru");
ok(button.textContent === "Copy these tags to the other furry tag boxes →", "furry label with two targets: " + button.textContent);

// Fill both furry boxes from blep/floofgens; AIBooru's box and rating stay empty.
$("e621ng_tags").value = "orange_fur fox solo smile";
d.querySelector('input[name="e621ng_rating"][value="q"]').checked = true;
button.click();
ok($("philomena_tags").value === "questionable, orange fur, fox, solo, smile", "Philomena box: " + $("philomena_tags").value);
ok(/\bsolo\b/.test($("shimmie_tags").value), "Pawbooru box: " + $("shimmie_tags").value);
ok($("danbooru_tags").value === "", "AIBooru box not filled: " + $("danbooru_tags").value);
ok(!d.querySelector('input[name="danbooru_rating"]:checked'), "AIBooru rating not set");
ok(confirms.length === 0, "no confirmation when the other boxes are empty");
const summary = row.querySelector(".hint").textContent;
ok(/^Filled /.test(summary) && /BeastForge & Tantabus/.test(summary) && /Pawbooru/.test(summary) && !/AIBooru/.test(summary),
   "summary names only the furry boxes: " + summary);

// One confirmation names every box that would be replaced; cancelling changes nothing.
$("e621ng_tags").value = "wolf solo";
setConfirm(false);
button.click();
ok(confirms.length === 1 && /BeastForge & Tantabus and Pawbooru boxes/.test(confirms[0]), "one confirmation: " + confirms[0]);
ok(/fox/.test($("philomena_tags").value), "cancel leaves the boxes");

// Only a box with different tags counts as "replacing".
setConfirm(true);
const pawbooruBefore = $("shimmie_tags").value;
d.querySelector('[data-convert-from="philomena"] button').click();  // fills e621ng and Pawbooru from Philomena
ok(confirms.length === 2, "confirmation before replacing: " + confirms[1]);
ok($("danbooru_tags").value === "", "AIBooru still empty after copying from Philomena");
ok(pawbooruBefore !== "" && $("shimmie_tags").value !== "", "Pawbooru filled from Philomena");

// From Philomena: the rating tag becomes blep/floofgens's radio.
$("philomena_tags").value = "suggestive, red fox, solo";
d.querySelector('[data-convert-from="philomena"] button').click();
ok($("e621ng_tags").value === "red_fox solo", "Philomena → blep/floofgens: " + $("e621ng_tags").value);
ok(d.querySelector('input[name="e621ng_rating"]:checked').value === "q", "suggestive → Questionable");

// AIBooru's tags never reach the furry boxes, even if its (hidden) button were pressed.
$("danbooru_tags").value = "1girl long_hair";
aibRow.querySelector("button").click();
ok($("e621ng_tags").value === "red_fox solo" && !/1girl/.test($("philomena_tags").value) && !/1girl/.test($("shimmie_tags").value),
   "AIBooru → furry boxes: nothing copied");

// Deselecting AIBooru leaves the furry button as it was.
tick("aibooru", false);
ok(button.textContent === "Copy these tags to the other furry tag boxes →" && note.hidden, "AIBooru off: same button, no note");
tick("tantabus", false); tick("pawbooru", false);
ok(row.hidden, "only blep/floofgens left: row hidden");

// Clear form resets the hint.
tick("tantabus");
$("clear").click();
ok(row.querySelector(".hint").textContent === "Converts the format and rating; check site-specific tags afterward.", "hint reset");
void w;
