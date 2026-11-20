// Page checks: one "Copy these tags to the other tag boxes" button per tag section.
const { load, ok } = require("./harness");
const { w, d, $, tick, confirms, setConfirm } = load();

ok(d.querySelectorAll("button.convert").length === 4, "one copy button per tag section");
tick("blep");
ok(d.querySelector('[data-convert-from="e621ng"]').hidden, "hidden with only one group ticked");

tick("aibooru");
const row = d.querySelector('[data-convert-from="e621ng"]');
ok(!row.hidden && row.querySelector("button").textContent === "Copy these tags to the AIBooru box →",
   "names the single target: " + row.querySelector("button").textContent);
tick("tantabus");
ok(row.querySelector("button").textContent === "Copy these tags to the other tag boxes →",
   "generic label with two targets");

// Fill both other boxes from blep/floofgens, rating carried to each.
$("e621ng_tags").value = "orange_fur fox solo smile";
d.querySelector('input[name="e621ng_rating"][value="q"]').checked = true;
row.querySelector("button").click();
ok($("philomena_tags").value === "questionable, orange fur, fox, solo, smile", "Philomena box: " + $("philomena_tags").value);
ok($("danbooru_tags").value === "orange_fur fox solo smile", "AIBooru box: " + $("danbooru_tags").value);
ok(d.querySelector('input[name="danbooru_rating"]:checked').value === "q", "AIBooru rating Questionable");
ok(confirms.length === 0, "no confirmation when the other boxes are empty");
ok(/^Filled /.test(row.querySelector(".hint").textContent) && /AIBooru \(4 tags, rating Questionable\)/.test(row.querySelector(".hint").textContent),
   "summary: " + row.querySelector(".hint").textContent);

// One confirmation names every box that would be replaced; cancelling changes nothing.
$("e621ng_tags").value = "wolf solo";
setConfirm(false);
row.querySelector("button").click();
ok(confirms.length === 1 && /BeastForge & Tantabus and AIBooru boxes/.test(confirms[0]), "one confirmation: " + confirms[0]);
ok($("danbooru_tags").value === "orange_fur fox solo smile" && /fox/.test($("philomena_tags").value), "cancel leaves both boxes");

// Only a box with different tags counts as "replacing".
setConfirm(true);
$("danbooru_tags").value = "wolf solo";
row.querySelector("button").click();
ok(confirms.length === 2 && /Replace the tags already in the BeastForge & Tantabus box with/.test(confirms[1]), "names only the changed box: " + confirms[1]);
ok($("philomena_tags").value === "questionable, wolf, solo", "Philomena replaced: " + $("philomena_tags").value);

// From Philomena: rating tag becomes the radios on both other boxes.
$("philomena_tags").value = "suggestive, red fox, solo";
d.querySelector('[data-convert-from="philomena"] button').click();
ok($("e621ng_tags").value === "red_fox solo" && $("danbooru_tags").value === "red_fox solo", "Philomena → both");
ok(d.querySelector('input[name="e621ng_rating"]:checked').value === "q" &&
   d.querySelector('input[name="danbooru_rating"]:checked').value === "s", "suggestive → Questionable / Sensitive");

// Clear form resets the hint.
$("clear").click();
ok(row.querySelector(".hint").textContent === "Converts the format and rating; check site-specific tags afterward.", "hint reset");
