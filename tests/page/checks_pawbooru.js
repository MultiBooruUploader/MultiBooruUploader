// Page checks: the Pawbooru card and its Shimmie tag box.
const { load, ok } = require("./harness");
const { w, d, $, tick } = load();

// The card asks for a password, not an API key.
const label = d.querySelector('label[for="pawbooru_api_key"]');
ok(label && label.textContent === "Password", "Password label: " + (label && label.textContent));
const reveal = d.querySelector('button.reveal[data-for="pawbooru_api_key"]');
ok(reveal.getAttribute("aria-label") === "Show the Pawbooru password", "reveal names the password");
ok(!d.querySelector('[data-dest="pawbooru"] a[href*="api_key"]'), "no API key page link");

// Ticking Pawbooru shows its own tag box, and only that one.
ok(d.querySelector('[data-family-fields="shimmie"]').hidden, "Shimmie box hidden at first");
tick("pawbooru");
ok(!d.querySelector('[data-family-fields="shimmie"]').hidden, "Shimmie box shown");
ok(d.querySelector('[data-family-fields="danbooru"]').hidden, "AIBooru box still hidden");
ok(!$("submit").disabled && $("submit").textContent === "Post Image to 1 site", "post button: " + $("submit").textContent);

// Tag counter: 1 required, 10+ expected.
const area = $("shimmie_tags");
const status = $("shimmie_tag_status");
area.value = "";
area.dispatchEvent(new w.Event("input"));
const NO_ARTIST = " · missing artist tag (Pawbooru)";
ok(status.textContent === "0 tags · need at least 1" + NO_ARTIST, "empty: " + status.textContent);
area.value = "species:fox anthro solo";
area.dispatchEvent(new w.Event("input"));
ok(status.textContent === "3 tags · 10+ general tags expected" + NO_ARTIST && status.classList.contains("warn"),
   "below 10: " + status.textContent);
area.value = "artist:someone species:fox anthro solo";
area.dispatchEvent(new w.Event("input"));
ok(status.textContent === "4 tags · 10+ general tags expected", "artist: tag: no artist note: " + status.textContent);

// Copy from blep.art & floofgens: tags as typed, rating carried across.
tick("blep");
area.value = "";
$("e621ng_tags").value = "orange_fur fox solo";
d.querySelector('input[name="e621ng_rating"][value="e"]').checked = true;
d.querySelector('[data-convert-from="e621ng"] button').click();
ok(area.value === "orange_fur fox solo", "copied tags: " + area.value);
ok(d.querySelector('input[name="shimmie_rating"]:checked').value === "e", "rating Explicit copied");

// And back from Pawbooru into the e621ng box (species: dropped: blep.art writes plain species).
area.value = "species:wolf solo";
d.querySelector('input[name="shimmie_rating"][value="s"]').checked = true;
d.querySelector('[data-convert-from="shimmie"] button').click();
ok($("e621ng_tags").value === "wolf solo" &&
   d.querySelector('input[name="e621ng_rating"]:checked').value === "s", "copied back with Safe");
