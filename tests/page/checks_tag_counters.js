// Page checks: tag counters under the space-separated tag boxes.
const { load, ok } = require("./harness");
const { w, $, tick } = load();

function count(id, text) {
  const area = $(id + "_tags");
  area.value = text;
  area.dispatchEvent(new w.Event("input"));
  return $(id + "_tag_status");
}

tick("blep");
let s = count("e621ng", "a b c");
ok(s.textContent === "3 tags · need at least 4" && s.classList.contains("warn"), "e621ng below 4: " + s.textContent);
s = count("e621ng", "a b c d e f");
ok(s.textContent === "6 tags · 10+ general tags expected" && s.classList.contains("warn"), "e621ng 4-9: " + s.textContent);
s = count("e621ng", "a b c d e f g h i j k l");
ok(s.textContent === "12 tags" && !s.classList.contains("warn"), "e621ng 10+: " + s.textContent);

tick("aibooru");
const NO_ARTIST = " · missing artist tag (AIBooru)";
s = count("danbooru", "a b c");
ok(s.textContent === "3 tags · 10+ general tags expected" + NO_ARTIST, "AIBooru below 10: " + s.textContent);
s = count("danbooru", "");
ok(s.textContent === "0 tags · need at least 1" + NO_ARTIST, "AIBooru empty: " + s.textContent);
// AIBooru's artist rule, live as you type: an artist: tag satisfies it.
s = count("danbooru", "artist:me a b c d e f g h i j");
ok(s.textContent === "11 tags" && !s.classList.contains("warn"), "artist: tag, 10+: " + s.textContent);
s = count("danbooru", "a b c d e f g h i j k");
ok(s.textContent === "11 tags" + NO_ARTIST && s.classList.contains("warn"), "10+ but no artist: still a warning: " + s.textContent);
// Selecting or deselecting AIBooru updates it.
tick("aibooru", false);
ok(!s.textContent.includes("artist"), "AIBooru deselected: no artist note: " + s.textContent);
tick("aibooru");
