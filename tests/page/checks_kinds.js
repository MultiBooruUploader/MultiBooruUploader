// Page checks: tag kinds when copying between tag boxes, and AIBooru's artist rule. A kind
// comes from a prefix the box reads (creator:, artist:, oc:, species:, …) or from what tag
// suggestions and Auto-Tag reported while the page was open; the target box writes its own
// prefix (creator: for BeastForge & Tantabus, artist:/species:/… for Pawbooru, artist: for
// AIBooru, none for blep.art). Nothing is guessed: unknown kinds and other prefixes stay.
const { load, ok, wait } = require("./harness");

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const PAUSE = 320;  // a little longer than the page's 250 ms

// What the sites' suggestions say, by box: {family: [{name, category}]}.
let suggestions = {};
const { w, d, $, tick, confirms, setConfirm } = load({
  fetch: async (url, opts) => {
    if (url === "/tags/suggest") {
      const tags = (suggestions[opts.body.get("family")] || []).map((t) => ({ count: 10, alias: null, why: null, ...t }));
      return { status: 200, json: async () => ({ tags }) };
    }
    if (url === "/preview") {
      return { status: 200, json: async () => ({ previews: [{ id: "aibooru", platform: "AIBooru", status: "success",
        message: "", warnings: [], requests: [] }] }) };
    }
    return { status: 200, json: async () => ({ results: [] }) };
  },
});
const type = (id, text) => {
  const area = $(id);
  area.focus();
  area.value = text;
  area.setSelectionRange(text.length, text.length);
  area.dispatchEvent(new w.InputEvent("input", { bubbles: true }));
};
// Let the page see a suggestion answer for a box (the kinds are learned from it).
const learn = async (family, tags) => {
  suggestions[family] = tags;
  type(`${family}_tags`, "abc");
  await sleep(PAUSE); await wait();
};
const copyFrom = (family) => { d.querySelector(`[data-convert-from="${family}"] button`).click(); };
const hint = (family) => d.querySelector(`[data-convert-from="${family}"] .hint`).textContent;
const box = (family) => $(`${family}_tags`).value;

(async () => {
  tick("blep"); tick("beastforge"); tick("pawbooru"); tick("aibooru");
  w.confirm = (m) => { confirms.push(m); return true; };

  // The maps come from the adapters.
  ok(JSON.parse($("philomena_tags").dataset.kindWrite).artist === "creator", "BeastForge & Tantabus write creator:");
  ok(JSON.parse($("e621ng_tags").dataset.kindWrite).artist === undefined, "blep.art writes no prefix");

  // Kinds learned from suggestions: gridanon is an artist, fox a species.
  await learn("e621ng", [{ name: "gridanon", category: "artist" }, { name: "fox", category: "species" }]);
  $("e621ng_tags").value = "gridanon fox solo";
  d.querySelector('input[name="e621ng_rating"][value="e"]').checked = true;
  copyFrom("e621ng");
  ok(box("philomena") === "explicit, creator:gridanon, fox, solo", "BeastForge & Tantabus: " + box("philomena"));
  ok(box("shimmie") === "artist:gridanon species:fox solo", "Pawbooru: " + box("shimmie"));
  ok(box("danbooru") === "", "AIBooru (anime tags) isn't filled from a furry box: " + box("danbooru"));
  ok(/Pawbooru \([^)]*2 converted: gridanon → artist:gridanon, fox → species:fox\)/.test(hint("e621ng")),
     "the note says what changed: " + hint("e621ng"));
  ok(/BeastForge & Tantabus \([^)]*1 converted: gridanon → creator:gridanon\)/.test(hint("e621ng")),
     "comma box note: " + hint("e621ng"));

  // Prefixes the box reads: creator: and oc: from BeastForge & Tantabus. oc: is read as a
  // character but never written; commissioner: isn't an artist, so it stays.
  $("philomena_tags").value = "safe, commissioner:bob, oc:luna, creator:grid anon, fox";
  copyFrom("philomena");
  ok(box("shimmie") === "commissioner:bob character:luna artist:grid_anon species:fox", "to Pawbooru: " + box("shimmie"));
  ok(box("e621ng") === "commissioner:bob luna grid_anon fox", "to blep.art: " + box("e621ng"));
  ok(box("danbooru") === "", "nor from BeastForge & Tantabus: " + box("danbooru"));
  // And back: a character never becomes oc:, artist: becomes creator:.
  copyFrom("shimmie");
  ok(box("philomena") === "safe, commissioner:bob, luna, creator:grid anon, fox", "back from Pawbooru: " + box("philomena"));

  // A prefix with nothing after it names no kind: copied as it is, no empty tag.
  $("philomena_tags").value = "safe, creator:, fox";
  copyFrom("philomena");
  ok(box("e621ng") === "creator: fox", "a bare prefix stays: " + box("e621ng"));
  ok(!/→ \)|→ ;|→ $/.test(hint("philomena")) && !/creator: →/.test(hint("philomena")), "and isn't listed as converted: " + hint("philomena"));

  // A suggestion that teaches a kind refreshes the counters (AIBooru's artist rule).
  $("danbooru_tags").value = "newartist 1girl";
  $("danbooru_tags").dispatchEvent(new w.Event("input", { bubbles: true }));
  ok(/missing artist tag/.test($("danbooru_tag_status").textContent), "no artist yet");
  suggestions.danbooru = [{ name: "newartist", category: "artist" }];
  const area = $("danbooru_tags");
  area.focus(); area.setSelectionRange(area.value.length, area.value.length);
  area.dispatchEvent(new w.InputEvent("input", { bubbles: true }));
  await sleep(PAUSE); await wait();
  ok(!/missing artist tag/.test($("danbooru_tag_status").textContent),
     "learned from a suggestion: counter refreshed: " + $("danbooru_tag_status").textContent);

  // More than three changes: three named, then "and N more".
  $("philomena_tags").value = "safe, creator:a, creator:b, creator:c, creator:d";
  copyFrom("philomena");
  ok(/Pawbooru \([^)]*4 converted: creator:a → artist:a, creator:b → artist:b, creator:c → artist:c and 1 more\)/.test(hint("philomena")), "and 1 more: " + hint("philomena"));

  // Sources that disagree: not converted.
  await learn("danbooru", [{ name: "luna", category: "character" }]);
  await learn("e621ng", [{ name: "luna", category: "copyright" }]);
  $("e621ng_tags").value = "luna solo";
  copyFrom("e621ng");
  ok(box("shimmie") === "luna solo", "kinds that disagree aren't used: " + box("shimmie"));

  // A suggested name with a prefix the box doesn't read is never learned as a plain name.
  await learn("philomena", [{ name: "commissioner:bob", category: "artist" }, { name: "creator:zed", category: "artist" }]);
  $("e621ng_tags").value = "commissioner:bob zed";
  copyFrom("e621ng");
  ok(box("shimmie") === "commissioner:bob artist:zed", "creator:zed learned as zed; commissioner:bob not: " + box("shimmie"));

  // AIBooru's artist rule: a note in Check before posting and in the confirmation.
  const summaryNotes = async () => {
    $("preview").click(); await wait();
    return [...$("check-summary").querySelectorAll("li")].map((li) => li.textContent);
  };
  const ARTIST = "AIBooru: no artist tag, which the site requires. Add artist:name, or for your own generations, self-upload and artist:<your AIBooru name>.";
  $("danbooru_tags").value = "1girl solo";
  ok((await summaryNotes()).includes(ARTIST), "no artist tag: noted");
  setConfirm(false);
  confirms.length = 0;
  $("upload-form").dispatchEvent(new w.Event("submit", { cancelable: true }));
  ok(confirms.length === 1 && confirms[0].includes(ARTIST), "the confirmation says it too");
  $("danbooru_tags").value = "artist:me 1girl solo";
  ok(!(await summaryNotes()).includes(ARTIST), "artist: prefix: no note");
  $("danbooru_tags").value = "gridanon 1girl solo";
  ok(!(await summaryNotes()).includes(ARTIST), "a learned artist counts: no note");
  tick("aibooru", false);
  $("danbooru_tags").value = "1girl solo";
  ok(!(await summaryNotes()).includes(ARTIST), "AIBooru not selected: no note");

  // BeastForge and Tantabus ask for a creator (or artist) tag: one counter entry naming both,
  // a note for each in Check before posting. creator needed / artist needed count for the
  // site that lists it.
  tick("tantabus");
  const status = () => $("philomena_tag_status").textContent;
  const setPhilomena = (text) => {
    $("philomena_tags").value = text;
    $("philomena_tags").dispatchEvent(new w.Event("input", { bubbles: true }));
  };
  const CREATOR_BF = "BeastForge: no creator tag. Add creator:name, or creator needed if unknown.";
  const CREATOR_TT = "Tantabus: no creator or artist tag. Add creator:name for the AI image's creator, artist:name for an original artist, or artist needed if unknown.";
  setPhilomena("safe, anthro, fox");
  ok(/ · missing creator tag \(BeastForge & Tantabus\)$/.test(status()), "counter names both once: " + status());
  let notes = await summaryNotes();
  ok(notes.includes(CREATOR_BF) && notes.includes(CREATOR_TT), "a note for each: " + notes.join(" | "));
  setPhilomena("safe, anthro, fox, creator needed");
  ok(/ · missing creator tag \(Tantabus\)$/.test(status()), "creator needed counts for BeastForge: " + status());
  setPhilomena("safe, anthro, fox, artist needed");
  ok(/ · missing creator tag \(BeastForge\)$/.test(status()), "artist needed counts for Tantabus: " + status());
  // A plain name the page learned is an artist (gridanon) is a general tag on these sites:
  // only creator: or artist: counts.
  setPhilomena("safe, anthro, fox, gridanon");
  ok(/ · missing creator tag \(BeastForge & Tantabus\)$/.test(status()), "a plain artist name doesn't count: " + status());
  for (const tag of ["creator:someone", "artist:someone"]) {
    setPhilomena(`safe, anthro, fox, ${tag}`);
    ok(!/creator/.test(status()), `${tag} counts for both: ` + status());
  }
  notes = await summaryNotes();
  ok(!notes.includes(CREATOR_BF) && !notes.includes(CREATOR_TT), "no notes with a creator");
  tick("beastforge", false); tick("tantabus", false);
  setPhilomena("safe, anthro, fox");
  ok(!(await summaryNotes()).some((n) => n.includes("creator")), "neither selected: no note");

  // Pawbooru asks for artist:name for every artist; a plain learned name doesn't count there
  // either, while AIBooru (where an existing artist tag needs no prefix) accepts it.
  const ARTIST_PAW = "Pawbooru: no artist tag. The site asks for artist:name for every artist.";
  $("shimmie_tags").value = "gridanon solo";
  notes = await summaryNotes();
  ok(notes.includes(ARTIST_PAW), "Pawbooru: a plain artist name doesn't count: " + notes.join(" | "));
  $("shimmie_tags").value = "artist:gridanon solo";
  ok(!(await summaryNotes()).includes(ARTIST_PAW), "Pawbooru: artist: counts");

  // Pawbooru's characters. Without a clue: no counter warning, only a gentle note.
  const pawStatus = () => $("shimmie_tag_status").textContent;
  const setBox = (family, text) => {
    $(`${family}_tags`).value = text;
    $(`${family}_tags`).dispatchEvent(new w.Event("input", { bubbles: true }));
  };
  const GENTLE = "Pawbooru: no character tag. If the image shows a known character, add character:name.";
  tick("beastforge"); tick("aibooru");
  setBox("philomena", "safe, creator:gridanon, fox");
  setBox("danbooru", "artist:gridanon 1girl");
  setBox("e621ng", "fox solo");
  setBox("shimmie", "artist:gridanon solo");
  ok(!/character/.test(pawStatus()), "no clue: the counter stays quiet: " + pawStatus());
  notes = await summaryNotes();
  ok(notes.includes(GENTLE), "no clue: the gentle note: " + notes.join(" | "));

  // A clue in another box (oc: here) shows in Pawbooru's counter as soon as it's typed there,
  // and the note names the tag, written Pawbooru's way.
  setBox("philomena", "safe, creator:gridanon, oc:luna (gridanon), fox");
  ok(/ · missing character:luna_\(gridanon\) \(Pawbooru\)$/.test(pawStatus()),
     "a clue in another box: Pawbooru's counter names the tag: " + pawStatus());
  notes = await summaryNotes();
  const CLUE = "Pawbooru: add character:luna_(gridanon), which the BeastForge & Tantabus box has (or this site's spelling of the name).";
  ok(notes.includes(CLUE) && !notes.includes(GENTLE), "the note names it: " + notes.join(" | "));

  // A plain luna in Pawbooru's box doesn't count (it needs character:); character:luna_(gridanon) does.
  setBox("shimmie", "artist:gridanon luna_(gridanon) solo");
  ok(/missing character:luna_\(gridanon\)/.test(pawStatus()), "plain name doesn't count: " + pawStatus());
  setBox("shimmie", "artist:gridanon character:luna_(gridanon) solo");
  ok(!/character/.test(pawStatus()), "character: counts: " + pawStatus());
  ok(!(await summaryNotes()).some((n) => /^Pawbooru: (add|no) character/.test(n)), "and no note");

  // Each character is checked: one Pawbooru has, one it lacks, from two boxes. A learned
  // character (AIBooru's hatsune_miku, from a suggestion) is a clue too.
  await learn("danbooru", [{ name: "hatsune_miku", category: "character" }]);
  setBox("danbooru", "artist:gridanon hatsune_miku 1girl");
  setBox("philomena", "safe, creator:gridanon, oc:luna (gridanon), oc:nyx, fox");
  notes = await summaryNotes();
  const TWO = "Pawbooru: add character:nyx and character:hatsune_miku, which the BeastForge & Tantabus and AIBooru boxes have (or this site's spelling of the names).";
  ok(notes.includes(TWO), "two boxes, two missing: " + notes.join(" | "));
  ok(/ · missing character:nyx and character:hatsune_miku \(Pawbooru\)$/.test(pawStatus()),
     "the counter names both: " + pawStatus());
  setBox("philomena", "safe, creator:gridanon, oc:luna (gridanon), oc:nyx, oc:ash, oc:pip, fox");
  ok(/ · missing character:nyx, character:ash and 2 more \(Pawbooru\)$/.test(pawStatus()),
     "more than two: two named, then the rest counted: " + pawStatus());
  ok((await summaryNotes()).some((n) => n.startsWith("Pawbooru: add character:nyx, character:ash, character:pip and 1 more, which")),
     "the note: three named, then the rest counted");
  setBox("philomena", "safe, creator:gridanon, oc:luna (gridanon), oc:nyx, fox");

  // Pawbooru not selected: nothing.
  tick("pawbooru", false);
  ok(!(await summaryNotes()).some((n) => n.startsWith("Pawbooru")), "Pawbooru deselected: no note");
  tick("pawbooru");
  // A clue only counts from a selected box: AIBooru deselected, its hatsune_miku isn't one.
  tick("aibooru", false);
  notes = await summaryNotes();
  ok(notes.some((n) => n.includes("add character:nyx, which the BeastForge & Tantabus box has")) &&
     !notes.some((n) => n.includes("hatsune_miku")), "a deselected box is no clue: " + notes.join(" | "));

  // AIBooru's characters: the same clue rule. A plain name known to be a character counts
  // there (existing tags need no prefix), and original quiets only the gentle note.
  tick("aibooru");
  const aibStatus = () => $("danbooru_tag_status").textContent;
  const GENTLE_AIB = "AIBooru: no character tag. If the image shows a known character, add it, or original if it's your own.";
  setBox("philomena", "safe, creator:gridanon, fox");
  setBox("shimmie", "artist:gridanon solo");
  setBox("danbooru", "artist:gridanon 1girl");
  ok(!/character/.test(aibStatus()), "AIBooru, no clue: the counter stays quiet: " + aibStatus());
  ok((await summaryNotes()).includes(GENTLE_AIB), "AIBooru, no clue: the gentle note");
  setBox("danbooru", "artist:gridanon original 1girl");
  ok(!(await summaryNotes()).includes(GENTLE_AIB), "original quiets the gentle note");
  setBox("philomena", "safe, creator:gridanon, oc:luna (gridanon), fox");
  ok(/ · missing character luna_\(gridanon\) \(AIBooru\)$/.test(aibStatus()), "original doesn't quiet a clue; no prefix asked: " + aibStatus());
  ok((await summaryNotes()).includes("AIBooru: add the character luna_(gridanon), which the BeastForge & Tantabus box has " +
     "(or this site's spelling of the name)."), "the note names it, without a prefix");
  setBox("danbooru", "artist:gridanon character:luna_(gridanon) original 1girl");
  ok(!/character/.test(aibStatus()), "character: counts: " + aibStatus());
  // A character Pawbooru names is a clue too; hatsune_miku is known (from a suggestion), so
  // plain counts on AIBooru, while Pawbooru still needs character:.
  setBox("shimmie", "artist:gridanon character:luna_(gridanon) character:hatsune_miku solo");
  ok(/ · missing character hatsune_miku \(AIBooru\)$/.test(aibStatus()), "a clue from Pawbooru: " + aibStatus());
  setBox("danbooru", "artist:gridanon character:luna_(gridanon) hatsune_miku 1girl");
  ok(!/character/.test(aibStatus()), "a known character, plain, counts on AIBooru: " + aibStatus());

  // Name order: a two-word name matches in either order (sites differ on putting a Japanese
  // family name first). A qualifier stays part of the name.
  setBox("danbooru", "artist:gridanon 1girl");
  setBox("philomena", "safe, creator:gridanon, oc:ran yakumo, fox");
  setBox("shimmie", "artist:gridanon character:yakumo_ran solo");
  ok(!/character/.test(pawStatus()), "yakumo_ran is ran yakumo: " + pawStatus());
  await learn("danbooru", [{ name: "yakumo_ran", category: "character" }]);
  setBox("danbooru", "artist:gridanon yakumo_ran 1girl");
  ok(!/character/.test(aibStatus()), "on AIBooru too: " + aibStatus());
  notes = await summaryNotes();
  ok(!notes.some((n) => n.includes("ran")), "no note about it: " + notes.join(" | "));
  setBox("danbooru", "artist:gridanon 1girl");
  setBox("philomena", "safe, creator:gridanon, oc:ran yakumo (touhou), fox");
  setBox("shimmie", "artist:gridanon character:yakumo_ran_(touhou) solo");
  ok(!/character/.test(pawStatus()), "reversed, with the same qualifier: " + pawStatus());
  setBox("shimmie", "artist:gridanon character:yakumo_ran_(other) solo");
  ok(/ · missing character:ran_yakumo_\(touhou\) \(Pawbooru\)$/.test(pawStatus()),
     "a different qualifier is a different character: " + pawStatus());
  setBox("philomena", "safe, creator:gridanon, oc:ran yakumo chen, fox");
  setBox("shimmie", "artist:gridanon character:chen_yakumo_ran solo");
  ok(/missing character:ran_yakumo_chen/.test(pawStatus()), "three words aren't reordered: " + pawStatus());
})();
