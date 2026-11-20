// Page checks: tag suggestions. Only after 3 letters and a pause, only the selected sites of
// that box, a row of chips under the box with counts and reasons, arrows/Enter/Escape/click,
// the word replaced in both box styles, old answers dropped, turned off in settings.toml,
// closing while the mouse is down, failures, and site text kept as text.
const { load, ok } = require("./harness");

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const PAUSE = 320;  // a little longer than the page's 250 ms

function setUp({ answer, storage, off, setup } = {}) {
  const asked = [];
  const page = load({
    storage,
    setup: off ? (w, d) => { d.getElementById("upload-form").dataset.suggest = "off"; } : setup,
    fetch: async (url, opts) => {
      if (url !== "/tags/suggest") return { status: 200, json: async () => ({ results: [] }) };
      const req = { family: opts.body.get("family"), q: opts.body.get("q"), sites: opts.body.getAll("site") };
      asked.push(req);
      const body = await (answer || (async () => ({ tags: [] })))(req);
      return { status: 200, json: async () => body };
    },
  });
  const { w, $ } = page;
  // Type into a box: focus, set the text and the cursor, then the input event.
  const type = (id, text, cursor = text.length) => {
    const area = $(id);
    area.focus();
    area.value = text;
    area.setSelectionRange(cursor, cursor);
    area.dispatchEvent(new w.InputEvent("input", { bubbles: true }));
  };
  const list = (id) => $(id + "-suggestions");
  const items = (id) => [...list(id).querySelectorAll("li")];
  const key = (id, k) => {
    const e = new w.KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true });
    $(id).dispatchEvent(e);
    return e;
  };
  return { ...page, asked, type, list, items, key };
}

const FOX = async () => ({ tags: [
  { name: "fox", count: 17629, alias: null, why: null },
  { name: "canine_penis", count: 10482, alias: "foxcock", why: "alias" },
  { name: "fox_tail", count: 973, alias: null, why: null },
] });

(async () => {
  // ---- when it asks, and what
  {
    const { $, d, tick, asked, type, list, items } = setUp({ answer: FOX });
    tick("blep");
    type("e621ng_tags", "fo");
    await sleep(PAUSE);
    ok(asked.length === 0 && list("e621ng_tags").hidden, "nothing for 2 letters");
    type("e621ng_tags", "fox");
    await sleep(100);
    ok(asked.length === 0, "nothing before the pause");
    await sleep(PAUSE);
    ok(asked.length === 1 && asked[0].family === "e621ng" && asked[0].q === "fox" &&
       JSON.stringify(asked[0].sites) === '["blep"]', "one lookup for the selected site: " + JSON.stringify(asked));
    ok(!list("e621ng_tags").hidden && items("e621ng_tags").length === 3, "list shown");
    ok(!list("e621ng_tags").hasAttribute("aria-orientation"), "Up/Down, so no horizontal hint for screen readers");
    ok(/Suggestions come from the selected sites as you type\./.test($("e621ng_tags").closest(".tag-field").parentNode.querySelector("p.tag-help").textContent), "the tag box says where suggestions come from");
    ok(list("e621ng_tags").previousElementSibling === $("e621ng_tags").closest(".tag-field") &&
       list("e621ng_tags").nextElementSibling === $("e621ng_tag_status"), "right under the box, above its counter");
    const texts = items("e621ng_tags").map((li) => li.textContent);
    ok(texts[0] === "fox17.6K" && items("e621ng_tags")[0].title === "17,629 posts", "name and short count: " + texts[0]);
    ok(texts[1] === "canine_penisalias: foxcock10.5K", "alias note: " + texts[1]);
    ok(texts[2] === "fox_tail973", "no note for a plain match: " + texts[2]);
    ok($("e621ng_tags").getAttribute("aria-expanded") === "true" &&
       $("e621ng_tags").getAttribute("aria-controls") === "e621ng_tags-suggestions" &&
       list("e621ng_tags").getAttribute("role") === "listbox", "announced as a list");
  }

  // ---- keys and clicks
  {
    const { $, w, tick, type, list, items, key } = setUp({ answer: FOX });
    tick("blep");
    const arrow = key("e621ng_tags", "ArrowDown");
    ok(!arrow.defaultPrevented, "arrows work as usual with no list");
    type("e621ng_tags", "solo fox");
    await sleep(PAUSE);
    key("e621ng_tags", "ArrowDown");
    key("e621ng_tags", "ArrowDown");
    ok(items("e621ng_tags")[1].getAttribute("aria-selected") === "true" &&
       $("e621ng_tags").getAttribute("aria-activedescendant") === items("e621ng_tags")[1].id, "Down moves the highlight");
    key("e621ng_tags", "ArrowUp");
    ok(items("e621ng_tags")[0].getAttribute("aria-selected") === "true", "Up moves it back");
    const enter = key("e621ng_tags", "Enter");
    ok(enter.defaultPrevented && $("e621ng_tags").value === "solo fox " && list("e621ng_tags").hidden,
       "Enter picks it and closes the list: " + JSON.stringify($("e621ng_tags").value));
    ok(/^2 tags/.test($("e621ng_tag_status").textContent), "counts as typing (counter updated)");

    type("e621ng_tags", "solo fox");
    await sleep(PAUSE);
    const plainEnter = key("e621ng_tags", "Enter");
    ok(!plainEnter.defaultPrevented && !list("e621ng_tags").hidden, "Enter without a highlight works as usual");
    const esc = key("e621ng_tags", "Escape");
    ok(esc.defaultPrevented && list("e621ng_tags").hidden, "Escape closes it");

    type("e621ng_tags", "solo canine");
    await sleep(PAUSE);
    items("e621ng_tags")[1].dispatchEvent(new w.MouseEvent("mousedown", { bubbles: true, cancelable: true }));
    ok($("e621ng_tags").value === "solo canine_penis ", "a click picks it: " + JSON.stringify($("e621ng_tags").value));

    // In the middle of the box: only that tag is replaced, and the cursor moves past its space.
    type("e621ng_tags", "solo foxx smile", 8);
    await sleep(PAUSE);
    key("e621ng_tags", "ArrowDown");
    key("e621ng_tags", "Enter");
    const area = $("e621ng_tags");
    ok(area.value === "solo fox smile" && area.selectionStart === 9, "middle: " + JSON.stringify(area.value) + " @" + area.selectionStart);
  }

  // ---- a comma box, and a shared box
  {
    const { $, tick, asked, type, key } = setUp({ answer: async () => ({ tags: [{ name: "fox tail", count: 760, alias: null, only: null }] }) });
    tick("beastforge"); tick("tantabus");
    type("philomena_tags", "safe, fox t");
    await sleep(PAUSE);
    ok(asked[0].q === "fox t" && JSON.stringify(asked[0].sites) === '["beastforge","tantabus"]',
       "shared box asks both selected sites, with spaces kept: " + JSON.stringify(asked[0]));
    key("philomena_tags", "ArrowDown");
    key("philomena_tags", "Enter");
    ok($("philomena_tags").value === "safe, fox tail, ", "comma box: " + JSON.stringify($("philomena_tags").value));
    type("philomena_tags", "safe, fox t, solo", 11);
    await sleep(PAUSE);
    key("philomena_tags", "ArrowDown");
    key("philomena_tags", "Enter");
    ok($("philomena_tags").value === "safe, fox tail, solo" && $("philomena_tags").selectionStart === 16,
       "comma box, middle: " + JSON.stringify($("philomena_tags").value));
  }

  // ---- an older answer arriving late is dropped
  {
    let releaseFirst;
    const first = new Promise((r) => { releaseFirst = r; });
    let n = 0;
    const { tick, type, items } = setUp({ answer: async (req) => {
      n++;
      if (n === 1) { await first; return { tags: [{ name: "old_answer", count: 1 }] }; }
      return { tags: [{ name: "new_answer", count: 2 }] };
    } });
    tick("blep");
    type("e621ng_tags", "foxe");
    await sleep(PAUSE);
    type("e621ng_tags", "foxes");
    await sleep(PAUSE);
    releaseFirst();
    await sleep(50);
    ok(items("e621ng_tags").map((li) => li.firstChild.textContent).join() === "new_answer", "only the newest answer is shown");
  }

  // ---- not while another box has the focus, nor for sites not selected
  {
    const { $, tick, asked, w } = setUp({ answer: FOX });
    tick("blep");
    $("e621ng_tags").value = "fox fox fox";
    $("e621ng_tags").dispatchEvent(new w.Event("input", { bubbles: true }));  // not focused: like Auto-Tag
    await sleep(PAUSE);
    ok(asked.length === 0, "no lookup without the focus");
    tick("aibooru");
    $("danbooru_tags").focus();
    $("danbooru_tags").value = "foxes";
    $("danbooru_tags").dispatchEvent(new w.Event("input", { bubbles: true }));
    await sleep(PAUSE);
    ok(asked.length === 1 && JSON.stringify(asked[0].sites) === '["aibooru"]', "only that box's selected site: " + JSON.stringify(asked));
  }

  // ---- the reasons for a match
  {
    const { tick, type, items } = setUp({ answer: async () => ({ tags: [
      { name: "fox", count: 5, alias: null, why: "spelling" },
      { name: "kitsune", count: 1200, alias: "狐", why: "other_name" },
      { name: "fox_ears", count: null, alias: "/fe", why: "abbreviation" },
      { name: "fox_tail", alias: "foxtail", why: "something new" }] }) });
    tick("aibooru");
    type("danbooru_tags", "fxo");
    await sleep(PAUSE);
    ok(items("danbooru_tags").map((li) => li.textContent).join("|") ===
       "foxclose spelling5|kitsuneother name: 狐1.2K|fox_earsshort for: /fe|fox_tailalias: foxtail",
       "reasons: " + items("danbooru_tags").map((li) => li.textContent).join("|"));
  }

  // ---- the kind of tag: a coloured dot, in the hover text and read out
  {
    const KINDS = async () => ({ tags: [
      { name: "red_fox", count: 1200, alias: null, why: null, category: "species" },
      { name: "someone", count: 5, alias: null, why: null, category: "artist" },
      { name: "solo", count: 9, alias: null, why: null, category: null },
      { name: "odd", count: 1, alias: null, why: null, category: "x onclick=alert(1)" },
      { name: "some_model", count: 3, alias: null, why: null, category: "model" },
      { name: "no_count", count: null, alias: null, why: null, category: "species" }] });
    const { tick, type, items } = setUp({ answer: KINDS });
    tick("blep");
    type("e621ng_tags", "red");
    await sleep(PAUSE);
    const [fox, artist, plain, odd, model, noCount] = items("e621ng_tags");
    ok(fox.classList.contains("cat-species") && fox.title === "Species · 1,200 posts" &&
       fox.querySelector(".visually-hidden").textContent === ", species", "species: dot, hover text, read out");
    ok(artist.classList.contains("cat-artist") && artist.classList.contains("has-kind"), "artist");
    ok(noCount.classList.contains("cat-species") && noCount.title === "Species", "no count: the kind is still in the hover text");
    ok(plain.className === "" && !plain.querySelector(".visually-hidden") && plain.title === "9 posts", "general: nothing added");
    ok(odd.className === "" && !odd.querySelector(".visually-hidden"), "an unknown kind is ignored");
    ok(model.classList.contains("cat-model") && model.querySelector(".visually-hidden").textContent === ", model",
       "AIBooru's model kind");
    const off = setUp({ answer: KINDS, setup: (w, d) => { d.getElementById("upload-form").dataset.suggestColors = "off"; } });
    off.tick("blep");
    off.type("e621ng_tags", "red");
    await sleep(PAUSE);
    const first = off.items("e621ng_tags")[0];
    ok(first.className === "" && !first.querySelector(".visually-hidden") && first.title === "1,200 posts", "colors = false: plain chips");
  }

  // ---- turned off in settings.toml
  {
    const { $, tick, asked, type, list } = setUp({ answer: FOX, off: true });
    ok(!$("suggest-switch"), "no switch on the page");
    tick("blep");
    type("e621ng_tags", "foxes");
    await sleep(PAUSE);
    ok(asked.length === 0 && !list("e621ng_tags") && !$("e621ng_tags").hasAttribute("role"),
       "off: nothing is set up and nothing is sent");
  }

  // ---- clicking elsewhere: the row waits for the mouse button before it closes
  {
    const { $, w, d, tick, type, list } = setUp({ answer: FOX });
    tick("blep");
    type("e621ng_tags", "foxes");
    await sleep(PAUSE);
    d.body.dispatchEvent(new w.MouseEvent("mousedown", { bubbles: true }));
    $("e621ng_tags").blur();
    ok(!list("e621ng_tags").hidden, "still there while the button is down (nothing below moves)");
    d.body.dispatchEvent(new w.MouseEvent("mouseup", { bubbles: true }));
    await sleep(20);
    ok(list("e621ng_tags").hidden, "closed once it's up");
    $("e621ng_tags").focus();
    type("e621ng_tags", "foxes");
    await sleep(PAUSE);
    $("e621ng_tags").blur();
    ok(list("e621ng_tags").hidden, "closed at once without a mouse button down");
    // A button released outside the window: leaving the window ends the wait.
    $("e621ng_tags").focus();
    type("e621ng_tags", "foxes");
    await sleep(PAUSE);
    d.body.dispatchEvent(new w.MouseEvent("mousedown", { bubbles: true }));
    $("e621ng_tags").blur();
    w.dispatchEvent(new w.Event("blur"));
    ok(list("e621ng_tags").hidden, "leaving the window closes it");
    $("e621ng_tags").focus();
    type("e621ng_tags", "foxes");
    await sleep(PAUSE);
    $("e621ng_tags").blur();
    ok(list("e621ng_tags").hidden, "and the next box closes at once again");
  }

  // ---- failures and site text
  {
    const { tick, type, list } = setUp({ answer: async () => { throw new Error("offline"); } });
    tick("blep");
    type("e621ng_tags", "foxes");
    await sleep(PAUSE);
    ok(list("e621ng_tags").hidden, "a failed lookup shows nothing");
  }
  {
    const { tick, type, list, items } = setUp({ answer: async () => ({ tags: [
      { name: "<b>bold</b>", count: "12", alias: "<i>x</i>", why: "alias" }, { name: 5 }, null] }) });
    tick("blep");
    type("e621ng_tags", "bold");
    await sleep(PAUSE);
    ok(items("e621ng_tags").length === 1 && !list("e621ng_tags").querySelector("b, i") &&
       items("e621ng_tags")[0].textContent === "<b>bold</b>alias: <i>x</i>", "site text is only text; odd entries skipped");
  }
})();
