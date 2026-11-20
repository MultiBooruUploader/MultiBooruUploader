// Page checks: the long text boxes (every tag box and the description) are marked to grow
// with their contents, and nothing else is. jsdom has no layout, so heights themselves are
// checked by hand in a real browser; here the marker and the style rule are.
const fs = require("fs");
const path = require("path");
const { load, ok } = require("./harness");

const { d } = load();
const marked = [...d.querySelectorAll("[data-autofit]")].map((el) => el.id).sort();
const expected = ["danbooru_tags", "description", "e621ng_tags", "philomena_tags", "shimmie_tags"];
ok(JSON.stringify(marked) === JSON.stringify(expected), "the tag boxes and the description grow: " + marked.join(", "));
ok([...d.querySelectorAll("[data-autofit]")].every((el) => el.tagName === "TEXTAREA"), "only text boxes are marked");
const tagBoxes = [...d.querySelectorAll("textarea[data-tag-format]")].map((el) => el.id).sort();
ok(tagBoxes.every((id) => marked.includes(id)), "every tag box is marked");

const css = fs.readFileSync(path.join(__dirname, "..", "..", "static", "style.css"), "utf8");
const rule = css.match(/@supports \(field-sizing: content\) \{\s*textarea\[data-autofit\] \{([^}]*)\}/);
ok(!!rule, "the rule sits behind @supports, so older browsers keep fixed boxes");
const body = rule ? rule[1] : "";
ok(/field-sizing:\s*content/.test(body), "boxes size to their contents");
ok(/min-height:\s*calc\(4lh/.test(body), "they start at 4 lines");
ok(/max-height:\s*70vh/.test(body), "they stop at 70% of the window and then scroll");
ok(!/resize:\s*none/.test(css), "the drag handle stays");
