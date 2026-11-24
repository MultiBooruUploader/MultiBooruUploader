// MultiBooruUploader page script.
// Show/hide, drag-and-drop and paste, tag hints and 3-way conversion, file warnings, source
// rows, Check before posting, check login, saved logins, remembered sites (ticked again for a
// new image after a post), Auto-Tag, confirm + submit, results, copy, Start over, tag
// suggestions while typing, and the update notice.
// Remote text is only inserted with textContent, never as HTML.
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const form = $("upload-form");
  const fileInput = $("file");
  const submitBtn = $("submit");
  const errorBox = $("form-errors");
  const resultsSection = $("results");
  const resultList = $("result-list");
  const csrfToken = document.querySelector('meta[name="csrf-token"]').content;
  const maxBytes = Number(form.dataset.maxMb) * 1024 * 1024;
  const destBoxes = Array.from(form.querySelectorAll('input[name="dest"]'));
  const APP_TITLE = document.title;
  // This browser's storage, for small conveniences only (remembered sites, a dismissed
  // update). It can be blocked or unavailable: then nothing is
  // remembered and stored() gives null.
  function stored(key) {
    try { return window.localStorage.getItem(key); } catch { return null; }
  }
  function store(key, value) {
    try { window.localStorage.setItem(key, value); } catch { /* not remembered */ }
  }
  function forget(key) {
    try { window.localStorage.removeItem(key); } catch { /* nothing remembered */ }
  }

  // ------------------------------------------------------------------ theme
  // The light/dark switch (a sliding toggle, on = dark). static/theme.js set the theme before
  // the page was drawn. A choice is remembered only when it differs from the browser's
  // preference: choosing the one the browser prefers forgets it, and the page follows the
  // browser again (also when the browser's preference changes while the page is open).
  const THEME_KEY = "mbu.theme";
  const darkQuery = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;
  const themeToggle = $("theme-toggle");
  function browserTheme() { return darkQuery && darkQuery.matches ? "dark" : "light"; }
  function themeChosen() { return ["light", "dark"].includes(stored(THEME_KEY)); }
  function showTheme(theme) {
    document.documentElement.dataset.theme = theme;
    themeToggle.setAttribute("aria-checked", String(theme === "dark"));
  }
  themeToggle.addEventListener("click", () => {
    const theme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    showTheme(theme);
    if (theme === browserTheme()) forget(THEME_KEY); else store(THEME_KEY, theme);
  });
  if (darkQuery && darkQuery.addEventListener) {
    darkQuery.addEventListener("change", () => { if (!themeChosen()) showTheme(browserTheme()); });
  }
  showTheme(document.documentElement.dataset.theme || browserTheme());

  // A button that is working (checking, posting, tagging): unavailable, with the busy cursor
  // and aria-busy for screen readers. Buttons unavailable for other reasons are only disabled.
  function setBusy(btn, on) {
    btn.disabled = on;
    if (on) btn.setAttribute("aria-busy", "true"); else btn.removeAttribute("aria-busy");
  }

  // A data attribute holding JSON (fallback: the JSON to use when it's missing or broken).
  function parseJsonAttr(el, name, fallback = "[]") {
    try { return JSON.parse(el.dataset[name] || fallback); } catch { return JSON.parse(fallback); }
  }
  // What Start over cleared, while Undo is offered (see "Undo after Start over"). Declared
  // here because hideCheck, which drops it, can run before that section.
  let undoSnapshot = null;
  function checkedDests() { return destBoxes.filter((b) => b.checked); }
  function activeFamilies() { return new Set(checkedDests().map((b) => b.dataset.family)); }

  // ------------------------------------------------------------------ visibility
  function updateVisibility() {
    const active = activeFamilies();
    for (const box of destBoxes) {
      form.querySelector(`.dest-fields[data-dest="${box.value}"]`).hidden = !box.checked;
    }
    for (const el of form.querySelectorAll("[data-family-fields]")) {
      el.hidden = !active.has(el.dataset.familyFields);
    }
    for (const row of form.querySelectorAll("[data-convert-from]")) {
      const from = row.dataset.convertFrom;
      const targets = convertTargets(from);
      // Selected boxes whose tags are of another style (furry, anime): never copied.
      const otherStyles = [...new Set([...active].filter((f) => f !== from && tagArea(f) &&
        !sameStyle(from, f)).map(tagStyle))];
      const style = tagStyle(from);
      const note = row.querySelector(".convert-note");
      const noting = targets.length === 0 && otherStyles.length > 0;
      row.hidden = !active.has(from) || (targets.length === 0 && !noting);
      for (const el of row.querySelectorAll("button, .hint")) el.hidden = noting;
      if (note) {
        note.hidden = !noting;
        note.textContent = noting ? `Tags aren't copied between the ${style || "other"} and ` +
          `${otherStyles.map((s) => s || "other").join(" and ")} sites' boxes: their tags differ.` : "";
      }
      row.querySelector("button").textContent = targets.length === 1
        ? `Copy these tags to the ${familyShort(targets[0])} box →`
        : `Copy these tags to the other ${style ? style + " " : ""}tag boxes →`;
    }
    allTagHints();  // per-site rules (body-type, artist tag) follow the selected sites
    updateFileWarnings();
    updateSubmitLabel();
  }
  destBoxes.forEach((box) => box.addEventListener("change", updateVisibility));

  let posting = false;
  const autotagRunning = new Set();  // tag boxes waiting for Auto-Tag (see Auto-Tag below)
  const NO_SITE_TITLE = submitBtn.title;  // "Select at least one site", from the page
  function updateSubmitLabel() {
    if (posting) return;
    const n = checkedDests().length;
    // Held while Auto-Tag runs, so a post never goes out just before its tags arrive.
    const waiting = autotagRunning.size > 0;
    submitBtn.textContent = waiting ? "Waiting for Auto-Tag to finish…"
      : n ? `Post Image to ${plural(n, "site")}` : "Post Image";
    submitBtn.disabled = n === 0 || waiting;
    submitBtn.title = n ? "" : NO_SITE_TITLE;
  }

  // ------------------------------------------------------------------ tags
  // Each tag box says its format on the page (data-tag-format: "space" or "comma"), and each
  // rating radio says where it sits on the shared scale (data-shared), so nothing here names
  // a site group. Space boxes: e621ng, Shimmie, Danbooru. Comma boxes: Philomena, where the
  // rating is a tag (data-ratings on the status line lists the accepted rating tags).
  const SHARED_RATINGS = ["safe", "suggestive", "questionable", "explicit"];
  const tagAreas = [...form.querySelectorAll("textarea[data-tag-format]")];
  function familyOf(area) { return area.id.replace(/_tags$/, ""); }
  // A group's tag box (null when the page has none for it), and whether it's a comma box.
  function tagArea(family) { return $(`${family}_tags`); }
  function tagFormat(family) {
    const area = tagArea(family);
    return area ? area.dataset.tagFormat : null;
  }
  function isComma(family) { return tagFormat(family) === "comma"; }
  function ratingRadios(family) { return [...form.querySelectorAll(`input[name="${family}_rating"]`)]; }

  function spaceTags(text) {
    return text.replace(/,/g, " ").split(/\s+/).filter(Boolean);
  }
  function commaTags(text) {
    return text.split(",").map((t) => t.trim().replace(/\s+/g, " ")).filter(Boolean);
  }
  function uniqueCI(tags) {
    const seen = new Set();
    return tags.filter((t) => {
      const k = t.toLowerCase();
      if (seen.has(k)) return false;
      seen.add(k);
      return true;
    });
  }
  function plural(n, word) { return `${n} ${word}${n === 1 ? "" : "s"}`; }

  // Tag count for a space-separated box. data-min blocks posting; data-recommended only warns,
  // and so does a tag kind a selected site requires (AIBooru: an artist tag).
  function spaceTagHint(family) {
    const area = tagArea(family);
    const status = $(`${family}_tag_status`);
    if (!area || !status) return;
    const n = new Set(spaceTags(area.value).map((t) => t.toLowerCase())).size;
    const min = Number(status.dataset.min || 1);
    const rec = Number(status.dataset.recommended || 0);
    const missing = barePrefixProblems(family).concat(missingKindProblems(family)).map((p) => ` · ${p}`);
    status.textContent = plural(n, "tag") + (n < min ? ` · need at least ${min}`
      : n < rec ? ` · ${rec}+ general tags expected` : "") + missing.join("");
    status.classList.toggle("warn", n < Math.max(min, rec) || missing.length > 0);
    drawHighlights(family);
  }

  function commaTagHint(family) {
    const area = tagArea(family);
    const status = $(`${family}_tag_status`);
    if (!area || !status) return;
    const tags = new Set(commaTags(area.value).map((t) => t.toLowerCase()));
    const ratings = new Set(status.dataset.ratings.split("|"));
    const min = Number(status.dataset.min);
    const problems = [];
    if (tags.size < min) problems.push(`need at least ${min}`);
    if (![...tags].some((t) => ratings.has(t))) problems.push("missing rating tag");
    problems.push(...ratingMixProblems(tags));
    syncRatingChecks(family, tags);
    // Per-site rules, only for ticked sites in this group (e.g. BeastForge's body-type tag).
    for (const box of checkedDests().filter((b) => b.dataset.family === family)) {
      for (const rule of parseJsonAttr(box, "tagWarnings")) {
        if (!rule.tags.some((t) => tags.has(t))) {
          problems.push(`missing ${rule.label} tag (${box.dataset.name})`);
        }
      }
    }
    problems.push(...barePrefixProblems(family), ...missingKindProblems(family));
    status.textContent = plural(tags.size, "tag") + (problems.length ? " · " + problems.join(" · ") : "");
    status.classList.toggle("warn", problems.length > 0);
    drawHighlights(family);
  }
  function tagHint(family) {
    if (isComma(family)) commaTagHint(family); else spaceTagHint(family);
  }

  // Rating checkboxes (BeastForge & Tantabus, where the rating is a tag). The tag box stays the
  // one place the tags live, and is all that's sent: selecting adds the tag at the start of the
  // box, deselecting removes it, and rating tags typed or pasted in the box select them. Each
  // checkbox says its group (data-rating-group), and a group that takes one rating at most says
  // so (data-one-at-most, from philomena.RATING_GROUPS); safe goes alone. The same rules and
  // wording as philomena.rating_mix_errors on the server.
  const ratingChecks = [...form.querySelectorAll("input[data-rating-tag]")];
  const SAFE_ALONE = "safe can't go with other ratings";
  // rating tag -> {group, limit}; limit is "one sexual rating at most", or "" for no limit.
  const ratingInfo = new Map(ratingChecks.map((c) => {
    const limited = c.closest("[data-one-at-most]");
    return [c.dataset.ratingTag, { group: c.dataset.ratingGroup,
      limit: limited ? `one ${limited.dataset.oneAtMost} rating at most` : "" }];
  }));
  function ratingChecksOf(family) { return ratingChecks.filter((c) => c.dataset.family === family); }
  // What the sites would refuse (tags: the box's tags, lower case): the counter's words, and
  // the rating tags involved, which highlighted tags mark.
  function ratingClashes(tags) {
    const present = [...tags].filter((t) => ratingInfo.has(t));
    const problems = [];
    const clashing = new Set();
    if (present.includes("safe") && present.length > 1) {
      problems.push(SAFE_ALONE);
      for (const t of present) clashing.add(t);
    }
    for (const tag of present) {
      const { group, limit } = ratingInfo.get(tag);
      const same = present.filter((t) => ratingInfo.get(t).group === group);
      if (!limit || same.length < 2) continue;
      if (!problems.includes(limit)) problems.push(limit);
      for (const t of same) clashing.add(t);
    }
    return { problems, tags: clashing };
  }
  function ratingMixProblems(tags) { return ratingClashes(tags).problems; }
  function syncRatingChecks(family, tags) {
    for (const c of ratingChecksOf(family)) c.checked = tags.has(c.dataset.ratingTag);
  }
  function writeRatingTags(family) {
    const area = tagArea(family);
    const checks = ratingChecksOf(family);
    const ratingTags = new Set(checks.map((c) => c.dataset.ratingTag));
    const others = commaTags(area.value).filter((t) => !ratingTags.has(t.toLowerCase()));
    const chosen = checks.filter((c) => c.checked).map((c) => c.dataset.ratingTag);
    area.value = uniqueCI(chosen.concat(others)).join(", ");
  }
  for (const check of ratingChecks) {
    check.addEventListener("change", () => {
      const family = check.dataset.family;
      const tag = check.dataset.ratingTag;
      const { group, limit } = ratingInfo.get(tag);
      const unticked = [];
      let reason = "";
      if (check.checked) {
        for (const other of ratingChecksOf(family)) {
          if (other === check || !other.checked) continue;
          const otherTag = other.dataset.ratingTag;
          if (tag === "safe" || otherTag === "safe") {
            reason = SAFE_ALONE;
          } else if (limit && ratingInfo.get(otherTag).group === group) {
            reason = limit;
          } else {
            continue;
          }
          other.checked = false;
          unticked.push(otherTag);
        }
      }
      writeRatingTags(family);
      tagHint(family);  // (the form's own change listener hides an old check)
      const note = $(`${family}_rating_note`);
      if (note) note.textContent = unticked.length ? `Deselected ${joinNames(unticked)} (${reason}).` : "";
    });
  }
  // The note is about the last click; typing in the box makes it old news.
  for (const area of tagAreas) {
    area.addEventListener("input", () => {
      const note = $(`${familyOf(area)}_rating_note`);
      if (note) note.textContent = "";
    });
  }
  function allTagHints() { for (const area of tagAreas) tagHint(familyOf(area)); }

  // Every counter, not only this box's: a tag here can be a clue for another box's rule
  // (Pawbooru's characters).
  for (const area of tagAreas) area.addEventListener("input", allTagHints);

  // ------------------------------------------------------------------ highlighted tags
  // [tag_boxes] highlight in settings.toml (the form's data-highlight-tags): a layer behind
  // each tag box draws a box around every finished tag, coloured by its kind when the page
  // knows it (a prefix, or what suggestions and Auto-Tag said; [suggestions] colors), rating
  // tags outlined in their rating's colour, and a warning mark on a tag the counter warns
  // about. The text box stays the one place the tags live: the layer only draws, is hidden
  // from screen readers and is built with textContent. Tag boundaries follow the counter's
  // own rules (tagSpans), and tagHint redraws it, so the two never disagree. A browser
  // without what the layer needs keeps the plain box.
  const HIGHLIGHT_ON = form.dataset.highlightTags !== "off" && typeof ResizeObserver === "function" &&
    !!(window.CSS && CSS.supports && CSS.supports("color", "color-mix(in srgb, red 10%, transparent)"));
  const KIND_COLORS = form.dataset.suggestColors !== "off";
  const HIGHLIGHT_KINDS = ["artist", "character", "species", "copyright"];
  const highlightLayers = new Map();  // tag box -> layer
  // What each layer last drew (its text, the tag being typed, kindsVersion): every counter
  // update asks for a redraw, and only a layer whose drawing would change is rebuilt.
  const drawnKeys = new Map();
  // The text box's measurements the layer copies, so its text wraps exactly the same way.
  const LAYER_STYLES = ["fontFamily", "fontSize", "fontWeight", "fontStyle", "fontStretch", "lineHeight",
    "letterSpacing", "wordSpacing", "tabSize", "textIndent", "textTransform", "paddingTop", "paddingBottom",
    "paddingLeft", "borderTopWidth", "borderRightWidth", "borderBottomWidth", "borderLeftWidth", "borderRadius"];

  // Where each tag is in the text, by the counter's rules (spaceTags, commaTags): [{start,
  // end, tag}], tag as the counter reads it.
  function tagSpans(text, comma) {
    const spans = [];
    if (!comma) {
      for (const m of text.matchAll(/[^\s,]+/g)) spans.push({ start: m.index, end: m.index + m[0].length, tag: m[0] });
      return spans;
    }
    let pos = 0;
    for (const part of text.split(",")) {
      const lead = part.length - part.trimStart().length;
      const tag = part.trim();
      if (tag) spans.push({ start: pos + lead, end: pos + lead + tag.length, tag: tag.replace(/\s+/g, " ") });
      pos += part.length + 1;
    }
    return spans;
  }
  // Kind prefixes with no name after them among tags (artist: in a space box, often from
  // "artist: name").
  function barePrefixesOf(family, tags) {
    const read = kindMaps(family).read;
    return uniqueCI(tags.filter((t) => /^[^:\s]+:$/.test(t) && Object.hasOwn(read, t.slice(0, -1).toLowerCase())));
  }
  function barePrefixProblems(family) {
    const bare = barePrefixesOf(family, boxTags(family));
    if (!bare.length) return [];
    const where = isComma(family) ? "after the colon" : "right after the colon";
    return [`${someNames(bare, 2)} ${bare.length > 1 ? "need" : "needs"} a name ${where}`];
  }
  // The tags (lower case) the counter warns about: ratings that can't go together (the same
  // ratingClashes the counter's words come from), and bare kind prefixes.
  function problemTags(family, tags) {
    const marked = new Set(barePrefixesOf(family, tags).map((t) => t.toLowerCase()));
    if (isComma(family)) {
      for (const t of ratingClashes(new Set(tags.map((t) => t.toLowerCase()))).tags) marked.add(t);
    }
    return marked;
  }
  // Each rating tag's colour class, from its checkbox's label (rating-s -> r-s); dark ratings
  // have none.
  const ratingColor = new Map(ratingChecks.map((c) => {
    const cls = [...(c.closest("label")?.classList || [])].find((k) => k.startsWith("rating-"));
    return [c.dataset.ratingTag, cls ? cls.replace("rating-", "r-") : ""];
  }));
  // The tag being typed or edited, left unboxed: the one the cursor is in or at the end of,
  // while the box has focus. In a comma box, until a comma ends it (a space doesn't).
  function typingSpan(area, text, spans, comma) {
    if (document.activeElement !== area || area.selectionStart !== area.selectionEnd) return null;
    const caret = area.selectionStart;
    if (!comma) return spans.find((s) => s.start < caret && caret <= s.end) || null;
    const segStart = text.lastIndexOf(",", caret - 1) + 1;
    const next = text.indexOf(",", caret);
    const segEnd = next < 0 ? text.length : next;
    return spans.find((s) => s.start >= segStart && s.end <= segEnd && caret >= s.start) || null;
  }

  function drawHighlights(family) {
    const area = tagArea(family);
    const layer = area && highlightLayers.get(area);
    if (!layer) return;
    const comma = isComma(family);
    const text = area.value;
    const spans = tagSpans(text, comma);
    const typing = typingSpan(area, text, spans, comma);
    const key = `${kindsVersion}|${spans.indexOf(typing)}|${text}`;
    if (drawnKeys.get(area) === key) return;
    drawnKeys.set(area, key);
    fitLayer(area);  // the new text may have brought or removed a scroll bar
    const problems = problemTags(family, spans.map((s) => s.tag));
    const frag = document.createDocumentFragment();
    let pos = 0;
    for (const span of spans) {
      frag.append(text.slice(pos, span.start));
      pos = span.end;
      if (span === typing) { frag.append(text.slice(span.start, span.end)); continue; }
      const mark = document.createElement("mark");
      mark.textContent = text.slice(span.start, span.end);
      const lower = span.tag.toLowerCase();
      if (comma && ratingInfo.has(lower)) {
        mark.classList.add("is-rating");
        if (KIND_COLORS && ratingColor.get(lower)) mark.classList.add(ratingColor.get(lower));
      } else if (KIND_COLORS) {
        const { kind } = tagKind(family, span.tag);
        if (HIGHLIGHT_KINDS.includes(kind)) mark.classList.add(`k-${kind}`);
      }
      if (problems.has(lower)) mark.classList.add("problem");
      frag.append(mark);
    }
    // A last empty line in the text box still takes a line; give the layer's one too.
    frag.append(text.slice(pos) + (text.endsWith("\n") ? " " : ""));
    layer.replaceChildren(frag);
    layer.scrollTop = area.scrollTop;
  }
  // Same size (to the fraction of a pixel, so lines wrap at the same word) and inner width as
  // the text box (less its scroll bar), same scroll position.
  function fitLayer(area) {
    const layer = highlightLayers.get(area);
    const cs = getComputedStyle(area);
    for (const name of LAYER_STYLES) layer.style[name] = cs[name];
    const bar = area.offsetWidth - area.clientWidth - parseFloat(cs.borderLeftWidth) - parseFloat(cs.borderRightWidth);
    layer.style.paddingRight = `${parseFloat(cs.paddingRight) + Math.max(0, bar)}px`;
    const rect = area.getBoundingClientRect();
    layer.style.width = `${rect.width}px`;
    layer.style.height = `${rect.height}px`;
    layer.scrollTop = area.scrollTop;
  }
  if (HIGHLIGHT_ON) {
    const resized = new ResizeObserver((entries) => { for (const e of entries) fitLayer(e.target); });
    for (const area of tagAreas) {
      const field = document.createElement("div");
      field.className = "tag-field";
      const layer = document.createElement("div");
      layer.className = "tag-layer";
      layer.setAttribute("aria-hidden", "true");
      area.before(field);
      field.append(layer, area);
      highlightLayers.set(area, layer);
      fitLayer(area);
      resized.observe(area);
      area.addEventListener("scroll", () => { layer.scrollTop = area.scrollTop; });
      // Moving the cursor to another tag, or leaving the box, changes which tag is unboxed.
      const redraw = () => drawHighlights(familyOf(area));
      for (const type of ["focus", "blur", "pointerup"]) area.addEventListener(type, redraw);
    }
    // Arrow keys and other cursor moves (no key listener: the page has no keyboard shortcuts).
    document.addEventListener("selectionchange", () => {
      if (highlightLayers.has(document.activeElement)) drawHighlights(familyOf(document.activeElement));
    });
  }

  function selectedRadio(family) {
    const r = form.querySelector(`input[name="${family}_rating"]:checked`);
    return r || null;
  }
  // The radio for a shared-scale rating; a box without "suggestive" uses its "questionable".
  function radioFor(family, shared) {
    const radios = ratingRadios(family);
    return radios.find((r) => r.dataset.shared === shared)
      || (shared === "suggestive" ? radios.find((r) => r.dataset.shared === "questionable") : null)
      || null;
  }
  function radioLabel(radio) { return radio.parentElement.textContent.trim(); }

  // Read a tag box as {tags (underscore form), rating (shared scale or null)}.
  function readBox(family) {
    const text = tagArea(family).value;
    if (isComma(family)) {
      const tags = [];
      let rating = null;
      for (const tag of uniqueCI(commaTags(text))) {
        const lower = tag.toLowerCase();
        if (SHARED_RATINGS.includes(lower)) {
          // Keep the most explicit rating if several are present.
          if (!rating || SHARED_RATINGS.indexOf(lower) > SHARED_RATINGS.indexOf(rating)) rating = lower;
        } else {
          tags.push(tag.replace(/\s+/g, "_"));
        }
      }
      return { tags, rating };
    }
    const radio = selectedRadio(family);
    return { tags: uniqueCI(spaceTags(text)), rating: radio ? radio.dataset.shared : null };
  }

  // ------------------------------------------------------------------ tag kinds
  // Copying tags writes each kind the way the target sites want it: creator:gridanon in the
  // BeastForge & Tantabus box is artist:gridanon for Pawbooru and AIBooru, and plain gridanon
  // for blep.art. Each tag box says which prefixes in it name a kind (data-kind-read) and
  // which prefix it writes for a kind (data-kind-write): KIND_READ and KIND_WRITE in each
  // adapter. A tag with no such prefix gets its kind from what the page learned while open,
  // from tag suggestions and Auto-Tag. Nothing is guessed: a tag of unknown kind is copied as
  // it is.
  const kindMapCache = new Map();
  function kindMaps(family) {
    if (!kindMapCache.has(family)) {
      const area = tagArea(family);
      kindMapCache.set(family, { read: parseJsonAttr(area, "kindRead", "{}"),
                                 write: parseJsonAttr(area, "kindWrite", "{}") });
    }
    return kindMapCache.get(family);
  }
  // tagKey(name) -> kind, or null when two sources disagree (then it isn't used).
  const learnedKinds = new Map();
  let kindsVersion = 0;  // goes up whenever a kind is learned (highlighted tags redraw)
  // {kind, bare, prefixed} for a tag as written in a family's box; prefixed: the kind came
  // from a prefix the box reads. A prefix with nothing after it (creator:) names no kind.
  function tagKind(family, tag) {
    const i = tag.indexOf(":");
    if (i > 0) {
      const kind = kindMaps(family).read[tag.slice(0, i).trim().toLowerCase()];
      const bare = tag.slice(i + 1).trim();
      if (kind && bare) return { kind, bare, prefixed: true };
    }
    return { kind: learnedKinds.get(tagKey(tag)) || null, bare: tag, prefixed: false };
  }
  // Learn a name's kind from a suggestion or Auto-Tag (as written for that family). Only names
  // with no colon, or one of the family's own kind prefixes: a name such as commissioner:bob
  // is never learned as a plain artist name. Returns true when something new was learned.
  function learnKind(family, name, kind) {
    if (!kind || !["artist", "character", "species", "copyright"].includes(kind)) return false;
    const found = tagKind(family, String(name));
    if (!found.prefixed && found.bare.includes(":")) return false;
    if (found.prefixed && found.kind !== kind) return false;
    const key = tagKey(found.bare);
    if (!key) return false;
    const before = learnedKinds.has(key) ? learnedKinds.get(key) : undefined;
    const now = before === undefined || before === kind ? kind : null;
    learnedKinds.set(key, now);
    if (now !== before) kindsVersion++;
    return now !== before;
  }
  // The tags (underscore form) with each known kind written for the target box, and what
  // changed, as [before, after] pairs.
  function convertKinds(from, to, tags) {
    const write = kindMaps(to).write;
    const changes = [];
    const out = tags.map((tag) => {
      const { kind, bare } = tagKind(from, tag);
      if (!kind) return tag;
      const prefix = write[kind];
      const written = prefix ? `${prefix}:${bare}` : bare;
      if (written.toLowerCase() !== tag.toLowerCase()) changes.push([tag, written]);
      return written;
    });
    return { tags: out, changes };
  }
  // "2 converted: creator:gridanon → artist:gridanon, fox → species:fox"; at most three named.
  function kindNote(changes, comma) {
    if (!changes.length) return "";
    const show = (t) => (comma ? t.replace(/_/g, " ") : t);
    const named = changes.slice(0, 3).map(([a, b]) => `${show(a)} → ${show(b)}`).join(", ");
    const more = changes.length > 3 ? ` and ${changes.length - 3} more` : "";
    return `${changes.length} converted: ${named}${more}`;
  }

  // Convert one tag box's contents into another box's format, without changing anything.
  // Space-separated tags copy straight across; a comma box uses spaces instead of underscores
  // and a rating tag instead of the radios.
  function buildConversion(from, to) {
    const { tags: read, rating } = readBox(from);
    const comma = isComma(to);
    const { tags, changes } = convertKinds(from, to, read);
    const kinds = kindNote(changes, comma);
    if (comma) {
      const ratingTags = new Set($(`${to}_tag_status`).dataset.ratings.split("|"));
      const out = tags.map((t) => t.replace(/_/g, " "));
      let note = "";
      if (rating && !out.some((t) => ratingTags.has(t.toLowerCase()))) {
        out.unshift(rating);
        note = `rating tag "${rating}"`;
      }
      const unique = uniqueCI(out);
      return { text: unique.join(", "), radio: null,
               notes: [plural(unique.length, "tag")].concat(note ? [note] : [], kinds ? [kinds] : []) };
    }
    const radio = rating ? radioFor(to, rating) : null;
    const unique = uniqueCI(tags);
    return { text: unique.join(" "), radio,
             notes: [plural(unique.length, "tag")].concat(radio ? [`rating ${radioLabel(radio)}`] : [],
                                                         kinds ? [kinds] : []) };
  }

  // A note when one tag box rates the image safe and another explicit: almost always a slip in
  // one of them. Nearer pairs (safe and suggestive, say) are left alone. Shown by Check before
  // posting and in the confirmation before posting.
  function ratingNotes() {
    const levels = { safe: [], explicit: [] };
    for (const family of activeFamilies()) {
      if (!tagArea(family)) continue;
      const level = readBox(family).rating;
      if (!Object.hasOwn(levels, level)) continue;
      levels[level].push(checkedDests().filter((b) => b.dataset.family === family)
        .map((b) => b.dataset.name).join(" & "));
    }
    return levels.safe.length && levels.explicit.length
      ? [`The ratings disagree: safe for ${joinNames(levels.safe)}, explicit for ` +
         `${joinNames(levels.explicit)}. Check that both are right.`]
      : [];
  }

  // A note for each selected site whose rules ask for a tag kind the box doesn't have
  // (AIBooru: an artist tag; BeastForge and Tantabus: a creator or artist tag), from
  // Destination.required_kinds. A prefix, a learned kind or one of the rule's plain tags
  // (creator needed) counts; a "prefixed" rule (BeastForge, Tantabus, Pawbooru, where the
  // kind is part of the tag's name) counts only a prefix.
  function kindNotes() {
    return [...activeFamilies()].flatMap((family) =>
      missingKinds(family).map(({ box, rule, clues }) =>
        `${box.dataset.name}: ${clues.length ? clueText(rule, clues) : rule.text}`));
  }
  // "add character:luna_(gridanon), which the BeastForge & Tantabus box has (or this site's
  // spelling of the name)." Where the site needs no prefix (AIBooru): "add the character
  // luna_(gridanon), …". At most three named.
  function clueText(rule, clues) {
    const boxes = [...new Set(clues.map((c) => familyShort(c.from)))];
    const which = boxes.length > 1 ? `the ${joinNames(boxes)} boxes have` : `the ${boxes[0]} box has`;
    const names = someNames(clues.map((c) => c.written), 3);
    const what = rule.prefixed ? names : `the ${rule.label}${clues.length > 1 ? "s" : ""} ${names}`;
    return `add ${what}, which ${which} (or this site's spelling of the ` +
      `${clues.length > 1 ? "names" : "name"}).`;
  }
  // "a, b and c", or with more than max: "a, b, c and 2 more".
  function someNames(names, max) {
    return names.length > max ? `${names.slice(0, max).join(", ")} and ${names.length - max} more` : joinNames(names);
  }
  // The selected sites in a group whose required tag kinds the box lacks, as {box, rule,
  // clues}. The tag counter says it as you type; Check before posting and the confirmation
  // explain it. A clues rule (see kindClues) is listed when the box has no tag of the kind,
  // or when another box has one this box lacks.
  function missingKinds(family) {
    if (!tagArea(family)) return [];
    const boxes = checkedDests().filter((b) => b.dataset.family === family);
    const rules = boxes.flatMap((box) => parseJsonAttr(box, "requiredKinds").map((rule) => ({ box, rule })));
    if (!rules.length) return [];
    const tags = boxTags(family);
    const found = tags.map((t) => tagKind(family, t));
    const kinds = new Set(found.map((f) => f.kind));
    const prefixedKinds = new Set(found.filter((f) => f.prefixed).map((f) => f.kind));
    const plain = new Set(tags.map(tagKey));
    return rules.flatMap(({ box, rule }) => {
      const met = (rule.prefixed ? prefixedKinds : kinds).has(rule.kind) ||
        (rule.tags || []).some((t) => plain.has(tagKey(t)));
      const clues = rule.clues ? kindClues(family, rule) : [];
      return met && !clues.length ? [] : [{ box, rule, clues }];
    });
  }
  // How names are matched between boxes: like tagKey, and a two-word name in either order
  // (ran_yakumo = yakumo_ran: sites differ on putting a Japanese family name first). A
  // qualifier in brackets stays part of the name: luna_(gridanon) isn't luna_(other).
  function nameKey(name) {
    const key = tagKey(name.trim());
    const m = key.match(/^(.*?)(_?\([^)]*\))?$/);
    const words = m[1].split("_");
    return (words.length === 2 ? words.sort().join("_") : m[1]) + (m[2] || "");
  }
  // Tags of a rule's kind in the other selected boxes that this box lacks, as {from, bare,
  // written}: written as the site wants it typed (character:luna_(gridanon) for Pawbooru,
  // whose rule needs the prefix; the plain name for AIBooru, where an existing character
  // needs none). A tag of the kind here counts only with its prefix if the rule says so.
  function kindClues(family, rule) {
    const have = new Set(boxTags(family).map((t) => tagKind(family, t))
      .filter((f) => f.kind === rule.kind && (f.prefixed || !rule.prefixed)).map((f) => nameKey(f.bare)));
    const prefix = rule.prefixed ? kindMaps(family).write[rule.kind] : "";
    const comma = isComma(family);
    const clues = [];
    for (const from of activeFamilies()) {
      if (from === family || !tagArea(from)) continue;
      for (const tag of boxTags(from)) {
        const { kind, bare } = tagKind(from, tag);
        const key = nameKey(bare);
        if (kind !== rule.kind || have.has(key)) continue;
        have.add(key);
        const name = comma ? bare.replace(/_/g, " ") : bare.trim().replace(/\s+/g, "_");
        clues.push({ from, bare, written: prefix ? `${prefix}:${name}` : name });
      }
    }
    return clues;
  }
  // The tag counter's words for them: "missing creator tag (BeastForge & Tantabus)", sites
  // with the same words named together. A clue names the tags themselves: "missing
  // character:luna_(gridanon) (Pawbooru)", "missing character luna_(gridanon) (AIBooru)", at
  // most two, then "and N more".
  function missingKindProblems(family) {
    const byWords = new Map();
    for (const { box, rule, clues } of missingKinds(family)) {
      if (rule.clues && !clues.length) continue;  // only the gentle note in Check before posting
      const named = someNames(clues.map((c) => c.written), 2);
      const what = !clues.length ? `${rule.label || rule.kind} tag`
        : rule.prefixed ? named : `${rule.label || rule.kind} ${named}`;
      byWords.set(what, (byWords.get(what) || []).concat(box.dataset.name));
    }
    return [...byWords].map(([what, names]) => `missing ${what} (${names.join(" & ")})`);
  }
  // Notes about the post as a whole, for Check before posting and the confirmation.
  function postNotes() { return ratingNotes().concat(kindNotes()); }

  function familyShort(family) {
    const fs = form.querySelector(`fieldset.family[data-family="${family}"]`);
    return fs ? fs.dataset.short : family;
  }
  // A group's tag style ("furry", "anime"; "" if none). Tags are copied only between boxes of
  // the same style: furry and anime sites use different tags, and a site may create any tag
  // it doesn't have yet.
  function tagStyle(family) {
    const fs = form.querySelector(`fieldset.family[data-family="${family}"]`);
    return fs ? fs.dataset.tagStyle || "" : "";
  }
  function sameStyle(a, b) { return tagStyle(a) !== "" && tagStyle(a) === tagStyle(b); }
  // The other ticked groups whose tag box this box can be copied into.
  function convertTargets(from) {
    return [...activeFamilies()].filter((f) => f !== from && tagArea(f) && sameStyle(from, f));
  }

  // Fill every other ticked group's box from this one. One confirmation covers any boxes
  // that already hold different tags. Returns a summary, or null if nothing was done.
  function copyToOthers(from) {
    if (!tagArea(from)) return null;
    const plans = convertTargets(from).map((to) => ({ to, ...buildConversion(from, to) }));
    if (!plans.length) return null;
    const replacing = plans.filter((p) => {
      const current = tagArea(p.to).value.trim();
      return current && current !== p.text;
    });
    if (replacing.length && !window.confirm(
      "Replace the tags already in the " + replacing.map((p) => familyShort(p.to)).join(" and ") +
      (replacing.length > 1 ? " boxes" : " box") + " with the converted tags?")) {
      return null;
    }
    for (const p of plans) {
      tagArea(p.to).value = p.text;
      if (p.radio) p.radio.checked = true;
    }
    hideCheck();
    allTagHints();
    return "Filled " + plans.map((p) => `${familyShort(p.to)} (${p.notes.join(", ")})`).join("; ") +
      ". Check site-specific tags.";
  }

  for (const btn of form.querySelectorAll("button.convert")) {
    btn.addEventListener("click", () => {
      const msg = copyToOthers(btn.dataset.from);
      const hint = btn.parentElement.querySelector(".hint");
      if (msg && hint) hint.textContent = msg;
    });
  }

  // ------------------------------------------------------------------ description counter
  const descArea = $("description");
  const descStatus = $("description_status");
  const encoder = new TextEncoder();
  function descriptionHint() {
    if (!descArea || !descStatus) return;
    const max = Number(descArea.dataset.maxBytes);
    // The limit is in bytes (Philomena's), shown as characters: plain letters count as one,
    // and the note appears only when something counts as more.
    const text = descArea.value.trim();
    const n = encoder.encode(text).length;
    const wide = n !== [...text].length ? " · emoji and accented letters count as 2–4" : "";
    descStatus.textContent = n ? `${n.toLocaleString()} / ${max.toLocaleString()} characters` +
      wide + (n > max ? " · too long" : "") : "";
    descStatus.classList.toggle("warn", n > max);
  }
  if (descArea) descArea.addEventListener("input", descriptionHint);

  // ------------------------------------------------------------------ description editor
  // DText formatting buttons (blep.art's own templates) and a read-only Preview. The server
  // converts the same tags to Markdown for BeastForge/Tantabus (platforms/markup.py).
  const descRendered = $("desc-rendered");
  const descWriteTab = $("desc-write");
  const descPreviewTab = $("desc-preview");

  function applyFormat(template) {
    const start = descArea.selectionStart;
    const end = descArea.selectionEnd;
    const value = descArea.value;
    const [opening, after] = template.split("%selection%");
    let before = opening;
    // A heading only works at the start of a line.
    if (before.startsWith("h2.") && start > 0 && value[start - 1] !== "\n") before = "\n" + before;
    const selected = value.slice(start, end);
    descArea.value = value.slice(0, start) + before + selected + after + value.slice(end);
    descArea.focus();
    // With a selection, select the formatted text; without one, put the cursor inside the tags.
    const inner = start + before.length;
    descArea.setSelectionRange(inner, inner + selected.length);
    hideCheck();
    descriptionHint();
  }
  for (const btn of form.querySelectorAll("#desc-buttons button.fmt")) {
    btn.addEventListener("click", () => applyFormat(btn.dataset.dtext));
  }

  function escapeHtml(text) {
    return text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  // Approximate HTML for the supported DText tags. All user text is escaped first and only
  // fixed tags without attributes are added, so nothing typed can become live HTML.
  function renderDText(text) {
    const codes = [];
    let html = escapeHtml(text.trim()).replace(/\[code\]([\s\S]*?)\[\/code\]/gi, (_m, body) => {
      codes.push(body.replace(/^\n+|\n+$/g, ""));
      return `\u0000${codes.length - 1}\u0000`;
    });
    // Sections (innermost first) become collapsible boxes; [color] keeps only its text.
    const section = /[ \t]*\[section(?:,expanded)?(?:=([^\]\n]*))?\]((?:(?!\[section[\]=,])[\s\S])*?)\[\/section\][ \t]*\n?/gi;
    for (let i = 0; i < 50; i++) {
      const next = html.replace(section, (_m, title, body) =>
        `<details class="dtext-section"><summary>${(title || "").trim()}</summary>${body.trim()}</details>`);
      if (next === html) break;
      html = next;
    }
    html = html.replace(/\[color=[^\]\n]*\]([\s\S]*?)\[\/color\]/gi, "$1");
    const inline = { b: "strong", i: "em", u: "u", s: "s", sup: "sup", sub: "sub" };
    for (const [tag, el] of Object.entries(inline)) {
      html = html.replace(new RegExp(`\\[${tag}\\]([\\s\\S]*?)\\[\\/${tag}\\]`, "gi"), `<${el}>$1</${el}>`);
    }
    html = html.replace(/\[spoiler\]([\s\S]*?)\[\/spoiler\]/gi, '<span class="spoiler">$1</span>');
    html = html.replace(/\[quote\]\n?([\s\S]*?)\n?\[\/quote\]\n?/gi, "<blockquote>$1</blockquote>");
    html = html.replace(/^h([1-6])\.[ \t]*(.*)$\n?/gim, (_m, n, body) => `<h${n}>${body}</h${n}>`);
    html = html.replace(/\n/g, "<br>");
    // \u0000 marks where code was set aside above, so the control character is intended.
    // eslint-disable-next-line no-control-regex
    return html.replace(/\u0000(\d+)\u0000/g, (_m, i) => {
      const body = codes[Number(i)];
      return body.includes("\n") ? `<pre><code>${body}</code></pre>` : `<code>${body}</code>`;
    });
  }

  function showDescriptionTab(preview) {
    descWriteTab.setAttribute("aria-selected", String(!preview));
    descPreviewTab.setAttribute("aria-selected", String(preview));
    descArea.hidden = preview;
    descRendered.hidden = !preview;
    for (const b of form.querySelectorAll("#desc-buttons button.fmt")) b.disabled = preview;
    if (preview) {
      const text = descArea.value.trim();
      descRendered.innerHTML = text ? renderDText(text)
        : '<span class="hint">Nothing to preview.</span>';
    }
  }
  if (descWriteTab) {
    descWriteTab.addEventListener("click", () => { showDescriptionTab(false); descArea.focus(); });
    descPreviewTab.addEventListener("click", () => showDescriptionTab(true));
  }

  // ------------------------------------------------------------------ file, drop zone, preview
  const dropzone = $("dropzone");
  const dzPrompt = $("dz-prompt");
  const dzPreview = $("dz-preview");
  const dzImage = $("dz-image");
  const dzName = $("dz-name");
  let previewUrl = null;
  let imageSize = null;  // {w, h} once the browser has decoded the preview

  dzImage.addEventListener("load", () => {
    if (!dzImage.naturalWidth) return;
    imageSize = { w: dzImage.naturalWidth, h: dzImage.naturalHeight };
    showFileName();
    updateFileWarnings();
  });

  function formatSize(bytes) {
    return bytes >= 1024 * 1024 ? (bytes / 1024 / 1024).toFixed(1) + " MB"
                                : Math.max(1, Math.round(bytes / 1024)) + " KB";
  }

  function showFileName() {
    const file = fileInput.files[0];
    if (!file) return;
    const dims = imageSize ? ` · ${imageSize.w} × ${imageSize.h} px` : "";
    dzName.textContent = `${file.name} · ${formatSize(file.size)}${dims} · click, drop or paste to replace`;
  }

  function updatePreview() {
    if (previewUrl) { URL.revokeObjectURL(previewUrl); previewUrl = null; }
    imageSize = null;
    autotagImageChanged();
    const file = fileInput.files[0];
    if (!file) {
      dzPreview.hidden = true;
      dzPrompt.hidden = false;
      dzImage.removeAttribute("src");
      return;
    }
    showFileName();
    if (file.type.startsWith("image/")) {
      previewUrl = URL.createObjectURL(file);  // shown by the browser only; never processed
      dzImage.src = previewUrl;
      dzImage.hidden = false;
    } else {
      dzImage.hidden = true;
      dzImage.removeAttribute("src");
    }
    dzPreview.hidden = false;
    dzPrompt.hidden = true;
  }

  fileInput.addEventListener("change", () => { updatePreview(); updateFileWarnings(); imageChanged(); });

  for (const type of ["dragenter", "dragover"]) {
    dropzone.addEventListener(type, (e) => {
      e.preventDefault();
      dropzone.classList.add("dragover");
    });
  }
  for (const type of ["dragleave", "dragend"]) {
    dropzone.addEventListener(type, () => dropzone.classList.remove("dragover"));
  }
  // Put one file in the file box (from a drop or a paste). Never posts anything.
  function setFile(files) {
    if (!files || !files.length) return;
    const dt = new DataTransfer();
    dt.items.add(files[0]);  // one image per post
    fileInput.files = dt.files;
    hideCheck();
    updatePreview();
    updateFileWarnings();
    showErrors(files.length > 1 ? ["Only one file can be posted at a time; using the first one."] : []);
    imageChanged();
  }

  function hasFiles(e) {
    return !!(e.dataTransfer && Array.from(e.dataTransfer.types || []).includes("Files"));
  }
  // A file can be dropped anywhere on the page. Text dropped into a text box still works.
  window.addEventListener("dragover", (e) => {
    if (hasFiles(e)) { e.preventDefault(); dropzone.classList.add("dragover"); }
  });
  window.addEventListener("dragleave", (e) => {
    if (!e.relatedTarget) dropzone.classList.remove("dragover");
  });
  window.addEventListener("drop", (e) => {
    dropzone.classList.remove("dragover");
    if (!hasFiles(e)) return;
    e.preventDefault();
    setFile(e.dataTransfer.files);
  });

  // Ctrl+V with an image on the clipboard fills the file box. Pasting text into a text box
  // is left alone.
  document.addEventListener("paste", (e) => {
    const data = e.clipboardData;
    if (!data) return;
    const files = Array.from(data.files || []).filter((f) => f.type.startsWith("image/") ||
                                                            f.type.startsWith("video/"));
    if (!files.length) return;
    const el = document.activeElement;
    const inTextBox = el && (el.tagName === "TEXTAREA" ||
      (el.tagName === "INPUT" && !["checkbox", "radio", "file", "button"].includes(el.type)));
    if (inTextBox && data.types && Array.from(data.types).includes("text/plain")) return;
    e.preventDefault();
    setFile(files);
  });

  // ------------------------------------------------------------------ file-type warnings
  function fileWarnings() {
    const file = fileInput.files[0];
    if (!file) return [];
    const dot = file.name.lastIndexOf(".");
    const ext = dot >= 0 ? file.name.slice(dot + 1).toLowerCase() : "";
    const out = [];
    for (const box of checkedDests()) {
      const types = parseJsonAttr(box, "fileTypes");
      if (types.length && !types.includes(ext)) {
        out.push(`${box.dataset.name} doesn't accept ${ext ? "." + ext : "this type of"} files ` +
                 `(accepts: ${types.join(", ")}).`);
        continue;
      }
      // Per-site size limits from the page (data-file-limits), e.g. blep.art and floofgens.
      const limits = parseJsonAttr(box, "fileLimits");
      if (limits.max_gif_mb && ext === "gif" && file.size > limits.max_gif_mb * 1024 * 1024) {
        out.push(`${box.dataset.name} limits GIFs to ${limits.max_gif_mb} MB.`);
      } else if (limits.max_side_px && imageSize &&
                 Math.max(imageSize.w, imageSize.h) > limits.max_side_px) {
        out.push(`${box.dataset.name} limits images to ${limits.max_side_px.toLocaleString()} px per side.`);
      }
    }
    return out;
  }

  function updateFileWarnings() {
    const box = $("file-warnings");
    const warnings = fileWarnings();
    box.replaceChildren();
    for (const w of warnings) {
      const div = document.createElement("div");
      div.textContent = "⚠ " + w;
      box.appendChild(div);
    }
    box.hidden = warnings.length === 0;
  }

  // ------------------------------------------------------------------ messages and results
  function markSections(sections) {
    for (const el of document.querySelectorAll(".has-error")) el.classList.remove("has-error");
    for (const section of sections || []) {
      const el = section.startsWith("dest:")
        ? form.querySelector(`.site-card[data-section="${section}"]`)
        : form.querySelector(`[data-section="${section}"], fieldset.family[data-family="${section}"]`);
      if (el) el.classList.add("has-error");
    }
  }

  function showErrors(errors, sections) {
    errorBox.replaceChildren();
    markSections(errors && errors.length ? sections : []);
    if (!errors || !errors.length) { errorBox.hidden = true; return; }
    const ul = document.createElement("ul");
    for (const msg of errors) {
      const li = document.createElement("li");
      li.textContent = String(msg);
      ul.appendChild(li);
    }
    errorBox.appendChild(ul);
    errorBox.hidden = false;
  }

  // Server-side validation errors: show them, then bring the list into view.
  function showFormErrors(body) {
    showErrors(body.errors, body.error_sections);
    if (errorBox.scrollIntoView) errorBox.scrollIntoView({ behavior: "smooth", block: "center" });
    errorBox.focus({ preventScroll: true });
  }

  // ------------------------------------------------------------------ no posting by keyboard
  // Browsers submit a form when Enter is pressed in a one-line box. Posting must only ever
  // happen by clicking Post, so Enter is ignored there. Text areas keep new lines.
  form.addEventListener("keydown", (e) => {
    const el = e.target;
    if (e.key === "Enter" && el.tagName === "INPUT" &&
        !["checkbox", "radio", "file", "button", "submit"].includes(el.type)) {
      e.preventDefault();
    }
  });

  // ------------------------------------------------------------------ sources
  // One box to start with; "Add another source" adds more (up to the limit), each with a ×.
  // Every box is named "sources", so the server receives one field per box.
  const sourceList = $("source-list");
  const addSourceBtn = $("add-source");
  const sourcesStatus = $("sources_status");
  const maxSources = sourceList ? Number(sourceList.dataset.max) : 0;

  function sourceBoxes() { return Array.from(sourceList.querySelectorAll("input.source")); }

  // Problems with the sources as entered, one per box: null when fine.
  function checkSources(values) {
    const seen = new Set();
    return values.map((value) => {
      const v = value.trim();
      if (!v) return null;
      if (!/^https?:\/\/\S+$/i.test(v)) return "isn't an http(s) link";
      if (seen.has(v)) return "is a duplicate (sent once)";
      seen.add(v);
      return null;
    });
  }

  function sourcesHint() {
    if (!sourceList) return;
    const boxes = sourceBoxes();
    const problems = checkSources(boxes.map((b) => b.value));
    const messages = [];
    boxes.forEach((box, i) => {
      box.classList.toggle("invalid", problems[i] !== null);
      if (problems[i]) messages.push(`source ${i + 1} ${problems[i]}`);
    });
    sourcesStatus.textContent = messages.join(" · ");
    sourcesStatus.classList.toggle("warn", messages.length > 0);
    addSourceBtn.disabled = boxes.length >= maxSources;
  }

  function renumberSources() {
    sourceBoxes().forEach((box, i) => box.setAttribute("aria-label", `Source ${i + 1}`));
  }

  function addSourceBox(value) {
    if (sourceBoxes().length >= maxSources) return null;
    const row = document.createElement("div");
    row.className = "source-row";
    const input = document.createElement("input");
    input.type = "text";
    input.inputMode = "url";
    input.name = "sources";
    input.className = "source";
    input.placeholder = sourceBoxes()[0].placeholder;
    input.value = value || "";
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "secondary small remove-source";
    remove.textContent = "×";
    remove.title = "Remove this source";
    remove.setAttribute("aria-label", "Remove this source");
    remove.addEventListener("click", () => {
      row.remove();
      hideCheck();
      renumberSources();
      sourcesHint();
      addSourceBtn.focus();
    });
    row.append(input, remove);
    sourceList.appendChild(row);
    renumberSources();
    sourcesHint();
    return input;
  }

  function removeAddedSources() {
    for (const row of Array.from(sourceList.querySelectorAll(".source-row")).slice(1)) row.remove();
    renumberSources();
  }

  if (sourceList) {
    addSourceBtn.addEventListener("click", () => {
      const input = addSourceBox("");
      if (input) input.focus();
    });
    sourceList.addEventListener("input", sourcesHint);
    // Pasting several lines into a box splits them into separate boxes.
    sourceList.addEventListener("paste", (e) => {
      const box = e.target;
      if (!box.classList || !box.classList.contains("source") || !e.clipboardData) return;
      const text = e.clipboardData.getData("text/plain") || "";
      const lines = text.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
      if (lines.length < 2) return;
      e.preventDefault();
      const before = box.value.slice(0, box.selectionStart || 0);
      const after = box.value.slice(box.selectionEnd || 0);
      box.value = before + lines[0];
      let last = box;
      const rest = lines.slice(1);
      rest[rest.length - 1] += after;
      for (const value of rest) {
        const added = addSourceBox(value);
        if (!added) break;
        last = added;
      }
      sourcesHint();
      last.focus();
    });
  }

  // ------------------------------------------------------------------ show / hide API keys
  for (const btn of form.querySelectorAll("button.reveal")) {
    btn.addEventListener("click", () => {
      const input = $(btn.dataset.for);
      const show = input.type === "password";
      input.type = show ? "text" : "password";
      btn.textContent = show ? "Hide" : "Show";
      btn.setAttribute("aria-pressed", String(show));
    });
  }
  function hideApiKeys() {
    for (const btn of form.querySelectorAll("button.reveal")) {
      $(btn.dataset.for).type = "password";
      btn.textContent = "Show";
      btn.setAttribute("aria-pressed", "false");
    }
  }

  function safeLink(url) {
    try {
      const parsed = new URL(url);
      if (parsed.protocol !== "https:") return null;
      const a = document.createElement("a");
      a.href = parsed.href;
      a.textContent = parsed.href;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      return a;
    } catch {
      return null;
    }
  }

  function line(text, className) {
    const div = document.createElement("div");
    if (className) div.className = className;
    div.textContent = text;
    return div;
  }

  let lastResults = [];
  let lastImageName = "";
  // The image (a File) the results on show are for, or null; adding a different one folds them.
  let resultsFor = null;
  let resultsFolded = false;

  function countResults(results) {
    const posted = results.filter((r) => r.status === "success").length;
    return { posted, failed: results.length - posted };
  }
  // "2 posted, 1 not posted"
  function resultCounts(results) {
    const { posted, failed } = countResults(results);
    return [posted ? `${posted} posted` : "", failed ? `${failed} not posted` : ""].filter(Boolean).join(", ");
  }

  // A file name as plain text, shortened in the middle by the stylesheet when space runs out:
  // the last 12 characters always stay. Direction marks are removed, so a name can't be shown
  // reversed (photo‮gnp.exe looking like a .png); the full name is on hover.
  const DIRECTION_MARKS = /[\u200E\u200F\u202A-\u202E\u2066-\u2069]/g;
  function cleanFileName(name) {
    return String(name || "").replace(DIRECTION_MARKS, "").trim() || "your image";
  }
  function showShortName(el, name) {
    const start = document.createElement("span");
    start.className = "fn-start";
    const end = document.createElement("span");
    end.className = "fn-end";
    const chars = Array.from(name);
    const cut = Math.max(0, chars.length - 12);
    start.textContent = chars.slice(0, cut).join("");
    end.textContent = chars.slice(cut).join("");
    el.replaceChildren(...(cut ? [start, end] : [end]));
    el.title = name;
  }

  // Untick the sites the results say have the image now (posted or duplicate), so pressing
  // Post again doesn't repost it. Returns whether any box was unticked.
  function untickPosted(results) {
    let unticked = false;
    for (const r of results) {
      if (!r.on_site) continue;
      const box = destBoxes.find((b) => b.value === r.id);
      if (box && box.checked) { box.checked = false; unticked = true; postUnticked.add(box.value); }
    }
    return unticked;
  }

  function showResultsBody(open) {
    $("results-body").hidden = !open;
    $("results-toggle").textContent = open ? "Hide" : "Show";
    $("results-toggle").setAttribute("aria-expanded", String(open));
  }
  function setResultsFolded(folded) {
    resultsFolded = folded;
    $("results-folded").hidden = !folded;
    showResultsBody(!folded);
    if (posting || !lastResults.length) return;
    // Said next to the buttons (and to screen readers).
    progress.textContent = folded ? `Previous image: ${resultCounts(lastResults)}.`
      : `Done: ${resultCounts(lastResults)}. The results are below.`;
  }
  $("results-toggle").addEventListener("click", () => showResultsBody($("results-body").hidden));

  function showResults(results, postedFile) {
    resultList.replaceChildren();
    lastResults = results;
    resultsFor = results.length ? postedFile || null : null;
    lastImageName = cleanFileName(postedFile && postedFile.name);
    showShortName($("results-name"), lastImageName);
    showShortName($("folded-name"), lastImageName);
    $("folded-counts").textContent = resultCounts(results);
    setResultsFolded(false);
    for (const r of results) {
      const li = document.createElement("li");
      const ok = r.status === "success";
      li.className = ok ? "ok" : "fail";

      const head = document.createElement("div");
      const mark = document.createElement("strong");
      mark.textContent = (ok ? "✔ " : "✖ ") + String(r.platform);
      head.appendChild(mark);
      head.appendChild(document.createTextNode(" — " + String(r.message || "")));
      li.appendChild(head);

      if (r.url) {
        const link = safeLink(r.url);
        if (link) {
          const div = document.createElement("div");
          div.appendChild(link);
          li.appendChild(div);
        }
      }
      for (const w of r.warnings || []) li.appendChild(line("⚠ " + String(w), "warning"));
      resultList.appendChild(li);
    }
    // A post that unticks nothing leaves an earlier post's unticking (same image) as it was.
    const unticked = untickPosted(results);
    $("untick-note").hidden = !unticked;
    resultsSection.hidden = results.length === 0;
    const { posted, failed } = countResults(results);
    document.title = [posted ? `✔ ${posted} posted` : "", failed ? `✖ ${failed} not posted` : ""]
      .filter(Boolean).join(" · ") + " – " + APP_TITLE;
    if (unticked) updateVisibility();
    if (!results.length) return "";
    // 4. Said next to the buttons (and to screen readers): the results may be out of view.
    return `Done: ${resultCounts(results)}. The results are below.`;
  }

  function resultsAsText(results) {
    return `Image: ${lastImageName}\n` + results.map((r) => {
      const parts = [`${r.status === "success" ? "OK" : "FAILED"} ${r.platform}: ${r.message || ""}`];
      if (r.url) parts.push("  " + r.url);
      for (const w of r.warnings || []) parts.push("  warning: " + w);
      return parts.join("\n");
    }).join("\n");
  }

  $("copy-results").addEventListener("click", async () => {
    const btn = $("copy-results");
    const text = resultsAsText(lastResults);
    let ok = false;
    try {
      await navigator.clipboard.writeText(text);
      ok = true;
    } catch {
      const area = document.createElement("textarea");
      area.value = text;
      document.body.appendChild(area);
      area.select();
      try { ok = document.execCommand("copy"); } catch { ok = false; }
      area.remove();
    }
    btn.textContent = ok ? "Copied" : "Copy failed";
    setTimeout(() => { btn.textContent = "Copy results"; }, 1500);
  });

  // ------------------------------------------------------------------ Check before posting
  // "Check before posting" (the button's id is still "preview", and the server route is
  // /preview): the server checks the whole form and, when it's complete, returns what each site
  // would receive. The page shows a short summary, with those requests folded away under
  // Technical details. Nothing is sent to any site. Any change to the form hides the result,
  // so it never describes an older version of the form, including a check still running when
  // the form changed (checkRun counts changes; an answer for an older count is dropped).
  const previewSection = $("previews");
  const previewList = $("preview-list");
  const checkSummary = $("check-summary");
  const checkDetails = $("check-details");

  function joinNames(names) {
    return names.length > 1 ? names.slice(0, -1).join(", ") + " and " + names[names.length - 1] : names[0];
  }
  let checkRun = 0;
  // Called by every change to the form (typing, selecting, Copy these tags, formatting,
  // Auto-Tag, sources, a new image …): it also drops Undo, which would overwrite the change.
  function hideCheck() {
    dropUndo();
    checkRun++;
    if (previewSection.hidden) return;
    previewSection.hidden = true;
    previewList.replaceChildren();
    checkSummary.replaceChildren();
  }
  form.addEventListener("input", hideCheck);
  form.addEventListener("change", hideCheck);

  // notes: about the post as a whole, not one site (such as tag boxes whose ratings disagree).
  function showCheckSummary(previews, notes = []) {
    const problems = previews.filter((p) => p.status === "failure");
    const warnings = notes.map(String).concat(
      previews.flatMap((p) => (p.warnings || []).map((w) => `${p.platform}: ${w}`)));
    const names = previews.filter((p) => p.status !== "failure").map((p) => String(p.platform));
    let kind, title, items;
    if (problems.length) {
      kind = "problem";
      title = "✖ Not ready yet: the request for " + joinNames(problems.map((p) => String(p.platform))) +
        " couldn't be prepared.";
      items = problems.map((p) => `${p.platform}: ${p.message || ""}`).concat(warnings);
    } else if (warnings.length) {
      kind = "warn";
      title = "⚠ Ready to post to " + joinNames(names) + ", but check these first:";
      items = warnings;
    } else {
      kind = "ok";
      title = "✓ Everything's filled in. You're ready to post to " + joinNames(names) + ".";
      items = [];
    }
    checkSummary.className = "check-summary " + kind;
    checkSummary.replaceChildren(line(title, "check-title"));
    if (items.length) {
      const ul = document.createElement("ul");
      for (const text of items) {
        const li = document.createElement("li");
        li.textContent = String(text);
        ul.appendChild(li);
      }
      checkSummary.appendChild(ul);
    }
    checkSummary.appendChild(line("This check runs on your computer and doesn't contact the sites. " +
      "To test a login, use Check login on its card.", "check-note"));
  }

  // Long values (such as a long description) show their start and a "Show all" box.
  const LONG_VALUE = 300;
  function fillValue(td, value) {
    if (value.length <= LONG_VALUE) { td.textContent = value; return; }
    const start = document.createElement("div");
    start.textContent = value.slice(0, 200).trimEnd() + " …";
    const details = document.createElement("details");
    const summary = document.createElement("summary");
    summary.textContent = `Show all (${value.length.toLocaleString("en-US")} characters)`;
    const full = document.createElement("div");
    full.textContent = value;
    details.append(summary, full);
    details.addEventListener("toggle", () => { start.hidden = details.open; });
    td.append(start, details);
  }

  function showPreviews(previews, notes = []) {
    previewList.replaceChildren();
    for (const p of previews) {
      const card = document.createElement("div");
      card.className = "preview-card";
      const h = document.createElement("h3");
      h.textContent = String(p.platform);
      card.appendChild(h);
      if (p.status === "failure") card.appendChild(line("✖ " + String(p.message || ""), "warning"));
      for (const w of p.warnings || []) card.appendChild(line("⚠ " + String(w), "warning"));
      for (const req of p.requests || []) {
        if (req.note) card.appendChild(line(String(req.note), "hint"));
        card.appendChild(line(`${req.method} ${req.url}`, "preview-url"));
        card.appendChild(line("Login: " + String(req.auth), "hint"));
        const table = document.createElement("table");
        const rows = Object.entries(req.fields || {});
        if (req.file) {
          rows.push([req.file.field,
            `${req.file.filename} (${req.file.content_type}, ${formatSize(req.file.size)})`]);
        }
        for (const [k, v] of rows) {
          const tr = document.createElement("tr");
          const th = document.createElement("th");
          th.textContent = k;
          const td = document.createElement("td");
          fillValue(td, String(v));
          tr.append(th, td);
          table.appendChild(tr);
        }
        card.appendChild(table);
      }
      previewList.appendChild(card);
    }
    showCheckSummary(previews, notes);
    checkDetails.open = false;
    previewSection.hidden = previews.length === 0;
  }

  // ------------------------------------------------------------------ logins
  // Check login, Save login, Change, Forget, and clearing typed keys. The server keeps saved
  // logins in the OS credential store; this page only ever sees the username. Each card shows
  // either its saved login (Change / Forget) or the login fields.
  function loginParts(id) {
    return {
      saved: form.querySelector(`[data-saved-login="${id}"]`),
      fields: form.querySelector(`[data-login-fields="${id}"]`),
      save: form.querySelector(`button.save-login[data-dest="${id}"]`),
      cancel: form.querySelector(`button.cancel-change[data-dest="${id}"]`),
      saveHelp: form.querySelector(`[data-save-help="${id}"]`),
      status: form.querySelector(`[data-check-status="${id}"]`),
    };
  }
  // The card's typed username and key (empty when a saved login is used).
  function loginFormData(id) {
    const data = new FormData();
    data.append("dest", id);
    for (const suffix of ["_username", "_api_key"]) {
      const input = form.querySelector(`[name="${id}${suffix}"]`);
      data.append(id + suffix, input ? input.value : "");
    }
    return data;
  }
  function setStatus(el, text, kind) {
    el.className = "check-status" + (kind ? " " + kind : "");
    el.textContent = text;
  }
  function hasSavedLogin(id) { return loginParts(id).saved.dataset.hasSaved === "1"; }
  function clearLoginFields(id) {
    for (const suffix of ["_username", "_api_key"]) {
      const input = form.querySelector(`[name="${id}${suffix}"]`);
      if (input) input.value = "";
    }
  }
  // mode: "saved" (saved login shown), "fields" (nothing saved) or "changing" (saved login
  // exists; the fields are open to replace it).
  function showLoginState(id, mode) {
    const p = loginParts(id);
    p.saved.hidden = mode !== "saved";
    p.fields.hidden = mode === "saved";
    if (p.save) p.save.hidden = mode === "saved";
    if (p.saveHelp) p.saveHelp.hidden = mode === "saved";  // no Save login button, no sentence
    if (p.cancel) p.cancel.hidden = mode !== "changing";
  }
  function siteName(id) {
    const box = destBoxes.find((b) => b.value === id);
    return box ? box.dataset.name : id;
  }
  function clearApiKeys() {
    hideApiKeys();
    for (const input of form.querySelectorAll("input.api-key")) input.value = "";
    for (const s of form.querySelectorAll("[data-check-status]")) setStatus(s, "");
  }

  for (const box of destBoxes) {
    const p = loginParts(box.value);
    p.saved.dataset.hasSaved = p.saved.hidden ? "0" : "1";
  }

  for (const btn of form.querySelectorAll("button.check-login")) {
    btn.addEventListener("click", async () => {
      const status = loginParts(btn.dataset.dest).status;
      setBusy(btn, true);
      setStatus(status, "Checking…");
      try {
        const body = await postForm("/check-login", loginFormData(btn.dataset.dest));
        if (body.errors) {
          setStatus(status, body.errors.join(" "), "fail");
        } else {
          const ok = body.result.status === "success";
          setStatus(status, (ok ? "✔ " : "✖ ") + String(body.result.message || ""), ok ? "ok" : "fail");
        }
      } catch (e) {
        setStatus(status, e.message, "fail");
      } finally {
        setBusy(btn, false);  // keys stay so they can be used for posting
      }
    });
  }
  for (const btn of form.querySelectorAll("button.change-login")) {
    btn.addEventListener("click", () => {
      showLoginState(btn.dataset.dest, "changing");
      const input = form.querySelector(`[name="${btn.dataset.dest}_api_key"]`);
      if (input) input.focus();
    });
  }
  for (const btn of form.querySelectorAll("button.cancel-change")) {
    btn.addEventListener("click", () => {
      const id = btn.dataset.dest;
      clearLoginFields(id);
      setStatus(loginParts(id).status, "");
      showLoginState(id, "saved");
    });
  }
  for (const btn of form.querySelectorAll("button.save-login")) {
    btn.addEventListener("click", async () => {
      const id = btn.dataset.dest;
      const p = loginParts(id);
      setBusy(btn, true);
      setStatus(p.status, "Checking…");
      try {
        const body = await postForm("/credentials/save", loginFormData(id));
        if (body.errors) {
          setStatus(p.status, body.errors.join(" "), "fail");
        } else if (!body.saved) {
          setStatus(p.status, "✖ " + String(body.result.message || "") + " Not saved.", "fail");
        } else {
          const name = String(body.username || "");
          p.saved.querySelector("[data-saved-name]").textContent = name ? ": " + name : "";
          p.saved.dataset.hasSaved = "1";
          clearLoginFields(id);
          hideApiKeys();
          showLoginState(id, "saved");
          setStatus(p.status, "✔ " + String(body.result.message || ""), "ok");
        }
      } catch (e) {
        setStatus(p.status, e.message, "fail");
      } finally {
        btn.disabled = false;
      }
    });
  }
  for (const btn of form.querySelectorAll("button.forget-login")) {
    btn.addEventListener("click", async () => {
      const id = btn.dataset.dest;
      const p = loginParts(id);
      if (!window.confirm(`Forget the saved ${siteName(id)} login on this computer?`)) return;
      const data = new FormData();
      data.append("dest", id);
      setBusy(btn, true);
      try {
        const body = await postForm("/credentials/forget", data);
        if (body.errors) {
          setStatus(p.status, body.errors.join(" "), "fail");
        } else {
          p.saved.dataset.hasSaved = "0";
          showLoginState(id, "fields");
          hideCheck();  // an earlier check counted on this login
          setStatus(p.status, "Saved login forgotten.");
        }
      } catch (e) {
        setStatus(p.status, e.message, "fail");
      } finally {
        btn.disabled = false;
      }
    });
  }

  // ------------------------------------------------------------------ remembered sites
  // Ticked sites are remembered in this browser (they aren't secret). Only your own ticking
  // changes what is remembered: the automatic unticking after a post does not. That unticking
  // only guards against posting the same image twice, so adding a different image after it
  // ticks the remembered sites again, and going back to the posted image unticks them again
  // (imageChanged).
  const SITES_KEY = "mbu.sites";
  // Sites the last post unticked still count as chosen until you tick or untick them yourself.
  const postUnticked = new Set();
  function rememberSites() {
    const ids = new Set([...checkedDests().map((b) => b.value), ...postUnticked]);
    store(SITES_KEY, JSON.stringify(destBoxes.filter((b) => ids.has(b.value)).map((b) => b.value)));
  }
  function restoreSites() {
    let ids = null;
    try { ids = JSON.parse(stored(SITES_KEY)); } catch { ids = null; }
    if (!Array.isArray(ids)) return;
    for (const box of destBoxes) box.checked = ids.includes(box.value);
  }
  destBoxes.forEach((box) => box.addEventListener("change", () => {
    postUnticked.delete(box.value);
    rememberSites();
  }));

  // SHA-256 of the file's contents, worked out in this browser (nothing is sent). Where the
  // browser can't, the name, size and date stand in; the sites refuse duplicates anyway.
  async function fingerprint(file) {
    if (!file) return "";
    try {
      const digest = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
      return "sha256:" + Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
    } catch {
      return `file:${file.name}|${file.size}|${file.lastModified}`;
    }
  }
  // A different size is a different image; only same-sized files are read and hashed.
  async function sameImage(a, b) {
    if (a === b) return true;
    if (a.size !== b.size) return false;
    const [x, y] = await Promise.all([fingerprint(a), fingerprint(b)]);
    return x === y;
  }
  // After a post, the image in the box decides both the results and the ticks: a different
  // image folds the results to one line and ticks the remembered sites again; going back to
  // the posted image opens them and unticks its sites again. Never while posting.
  async function imageChanged() {
    const before = resultsFor;
    const file = fileInput.files[0];
    if (posting || !before || !file) return;
    const same = await sameImage(before, file);
    // Still the same results and image? (Start over, a post or another image meanwhile.)
    if (posting || resultsFor !== before || fileInput.files[0] !== file) return;
    if (same !== resultsFolded) return;  // already showing the right state
    setResultsFolded(!same);
    if (same) {
      $("untick-note").hidden = !untickPosted(lastResults);
    } else {
      $("untick-note").hidden = true;
      if (postUnticked.size) { postUnticked.clear(); restoreSites(); }
    }
    updateVisibility();
  }

  // ------------------------------------------------------------------ Auto-Tag
  // One button per tag box runs a tagger on this computer: the furry tagger for the furry
  // sites, the anime tagger for AIBooru (each box's data-kind). The first use asks, once, to
  // install Auto-Tag's libraries (shared by both taggers; again when an app update pins other
  // versions) and to download the model, in that order. Suggested tags are added after the user's own and never replace
  // them; Undo removes what was added. The rating is never touched. Furry boxes share one
  // result per image, converted to each box's format.
  const autotagButtons = [...form.querySelectorAll("button.autotag")];
  const AUTOTAG_EXTS = ["png", "jpg", "jpeg", "webp", "gif"];
  const KIND_NAMES = { furry: "furry tagger", anime: "anime tagger" };
  const MSG_NOT_IMAGE = "Auto-Tag works with images (PNG, JPEG, WebP, GIF first frame).";
  const MSG_NO_APP = "Can't reach the app. Is its window still open? If not, start it again.";
  let autotagStatus = null;      // the last /autotag/status reply
  const autotagResults = {};     // kind -> {imageKey, tags}: reused by the other furry boxes
  const autotagPending = {};     // kind -> promise of a result (download and/or run)
  const autotagUndo = {};        // family -> the tags the last run added, as written
  const autotagCancelled = {};   // kind (or "libraries") -> true after Cancel was pressed
  const autotagAsking = new Set();   // families whose click is still asking for the status

  function imageKey(file) { return `${file.name}|${file.size}|${file.lastModified}`; }
  function autotagImageOk(file) {
    const dot = file.name.lastIndexOf(".");
    const ext = dot >= 0 ? file.name.slice(dot + 1).toLowerCase() : "";
    return AUTOTAG_EXTS.includes(ext) && (!file.type || file.type.startsWith("image/"));
  }
  function autotagButtonFor(family) {
    return form.querySelector(`button.autotag[data-family="${family}"]`);
  }
  function bytesText(n) {
    return n >= 1e9 ? `${(n / 1e9).toFixed(1)} GB` : `${Math.max(1, Math.round(n / 1e6))} MB`;
  }

  const NO_IMAGE = "Add an image first";
  const NO_IMAGE_EXPLAINED = "Add an image first, then Auto-Tag can suggest tags for it.";
  function updateAutotagButtons() {
    const file = fileInput.files[0];
    for (const btn of autotagButtons) {
      const running = autotagRunning.has(btn.dataset.family);
      const asking = autotagAsking.has(btn.dataset.family);
      const kind = autotagStatus && autotagStatus.kinds ? autotagStatus.kinds[btn.dataset.kind] : null;
      let reason = "";
      if (kind && !kind.available) reason = kind.reason;
      else if (!file) reason = NO_IMAGE;
      else if (!autotagImageOk(file)) reason = MSG_NOT_IMAGE;
      btn.querySelector(".autotag-label").textContent = running ? "Auto-tagging…" : "Auto-Tag";
      setBusy(btn, running || asking);
      // Can't run: looks unavailable but stays clickable, and a click says why.
      if (reason) btn.setAttribute("aria-disabled", "true"); else btn.removeAttribute("aria-disabled");
      btn.dataset.unavailable = running ? "" : reason;
      btn.title = running ? "" : reason;
    }
    updateSubmitLabel();
  }

  // The area under a box. parts: {title, lines, progress {done, total}, actions [[label, fn,
  // secondary]], error}. Text only (textContent), like the rest of the page.
  function showAutotag(family, parts) {
    const box = $(`${family}_autotag`);
    box.replaceChildren();
    box.classList.toggle("error", !!parts.error);
    const para = (cls, text) => {
      const p = document.createElement("p");
      if (cls) p.className = cls;
      p.textContent = text;
      box.appendChild(p);
      return p;
    };
    if (parts.title) para("autotag-title", parts.title);
    for (const line of parts.lines || []) para("", line);
    if (parts.progress) {
      const bar = document.createElement("progress");
      bar.max = parts.progress.total || 1;
      bar.value = parts.progress.done || 0;
      box.appendChild(bar);
    }
    if (parts.actions && parts.actions.length) {
      const row = para("autotag-actions", "");
      for (const [label, onClick, secondary] of parts.actions) {
        const b = document.createElement("button");
        b.type = "button";
        b.className = secondary ? "secondary small" : "small";
        b.textContent = label;
        b.addEventListener("click", onClick);
        row.appendChild(b);
      }
    }
    box.hidden = false;
  }
  function hideAutotag(family) {
    const box = $(`${family}_autotag`);
    box.replaceChildren();
    box.classList.remove("error");
    box.hidden = true;
  }

  async function fetchAutotagStatus() {
    let body = null;
    try {
      const response = await fetch("/autotag/status", { credentials: "same-origin" });
      body = await response.json();
    } catch {
      throw new Error(MSG_NO_APP);
    }
    if (!body || !body.kinds) throw new Error(MSG_NO_APP);
    autotagStatus = body;
    return body;
  }
  async function autotagPost(url, data) {
    const body = await postForm(url, data);  // throws MSG_NO_APP
    if (body.errors) throw new Error(String(body.errors[0]));
    return body;
  }
  function kindForm(kind) {
    const data = new FormData();
    data.append("kind", kind);
    return data;
  }
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  async function autotagClick(btn) {
    const { family, kind } = btn.dataset;
    const file = fileInput.files[0];
    const reason = btn.dataset.unavailable;
    if (reason) {
      // Explain on the page instead of a tooltip only (keyboards and touch screens get no
      // tooltips). The note goes away when an image is added (autotagImageChanged).
      showAutotag(family, { title: reason === NO_IMAGE ? NO_IMAGE_EXPLAINED : reason });
      return;
    }
    if (!file || !autotagImageOk(file)) return;
    if (autotagRunning.has(family) || autotagAsking.has(family)) return;
    const known = autotagResults[kind];
    if (known && known.imageKey === imageKey(file)) { mergeAutotag(family, known); return; }
    if (autotagPending[kind]) {
      showAutotag(family, { title: `Waiting for the ${KIND_NAMES[kind]}…` });
      waitForResult(family, autotagPending[kind]);
      return;
    }
    let status;
    autotagAsking.add(family);
    updateAutotagButtons();
    try { status = await fetchAutotagStatus(); } catch (e) {
      showAutotag(family, { title: e.message, error: true });
      return;
    } finally {
      autotagAsking.delete(family);
      updateAutotagButtons();
    }
    const k = status.kinds[kind];
    if (!k.available) { showAutotag(family, { title: k.reason, error: true }); return; }
    // A reply without "libraries" comes from a setup that runs the tagger on the app's own
    // Python: nothing to install.
    const lib = status.libraries || { state: "ready" };
    const plan = {
      libraries: lib.state === "ready" ? null : lib.state === "installing" ? "follow" : "start",
      model: k.installed ? null : k.download.state === "running" ? "follow" : "start",
    };
    if (plan.libraries === "start" || plan.model === "start") offerDownload(family, kind, k, lib, plan);
    else startAutotag(family, kind, file, plan);
  }

  // The one approval before the first use (shown in the page, not a pop-up): what will be
  // downloaded, how big, and that images stay here.
  function offerDownload(family, kind, k, lib, plan) {
    if (plan.model === "start" && k.space) { showAutotag(family, { title: k.space, error: true }); return; }
    const update = lib.state === "outdated";
    const lines = [];
    if (plan.libraries === "start") {
      lines.push(update
        ? `This version of the app uses updated Auto-Tag libraries (about ${bytesText(lib.download_size)} ` +
          "to download). They replace the old ones."
        : `Auto-Tag's libraries are about ${bytesText(lib.download_size)} to download ` +
          `(${bytesText(lib.installed_size)} on disk), shared by both taggers.`);
    }
    if (plan.model === "start") {
      lines.push(`The ${KIND_NAMES[kind]} (${k.model.name}) is ${bytesText(k.model.size)}.`);
    }
    lines.push("Everything is saved on this computer and works offline afterward. Your images " +
               "never leave this computer.");
    if (lib.state === "failed" && lib.message) lines.push(lib.message);
    if (k.download.state === "failed" && k.download.message) lines.push(k.download.message);
    const onlyUpdate = update && !plan.model;
    showAutotag(family, {
      title: onlyUpdate ? "Auto-Tag needs an update" : "Auto-Tag needs a one-time download",
      lines,
      actions: [[onlyUpdate ? "Update and Auto-Tag" : "Download and Auto-Tag", () => {
        const file = fileInput.files[0];
        if (!file || !autotagImageOk(file)) { hideAutotag(family); return; }
        startAutotag(family, kind, file, plan);
      }], ["Not now", () => hideAutotag(family), true]],
    });
  }

  function startAutotag(family, kind, file, plan) {
    const job = runAutotag(family, kind, file, plan);
    autotagPending[kind] = job;
    const done = (result) => {
      if (autotagPending[kind] === job) delete autotagPending[kind];
      if (result) autotagResults[kind] = result;
    };
    job.then(done, () => done(null));
    waitForResult(family, job);
  }

  // The libraries first (smaller, and a missing connection shows up before the big
  // download), then the model, then the run.
  async function runAutotag(family, kind, file, plan) {
    if (plan.libraries || plan.model) {
      if (plan.libraries) await installLibraries(family, plan.libraries === "start");
      if (plan.model) await downloadModel(family, kind, plan.model === "start");
      const now = fileInput.files[0];
      if (now && autotagImageOk(now)) file = now;
    }
    showAutotag(family, { title: "Auto-tagging… this can take up to a minute." });
    const data = kindForm(kind);
    data.append("file", file);
    const body = await autotagPost("/autotag/tag", data);
    return { imageKey: imageKey(file), tags: body.tags || [] };
  }

  async function installLibraries(family, start) {
    autotagCancelled.libraries = false;
    const fail = (message) => Object.assign(new Error(message), { retry: true });
    if (start) {
      try { await autotagPost("/autotag/install", new FormData()); } catch (e) { throw fail(e.message); }
    }
    for (;;) {
      const lib = (await fetchAutotagStatus()).libraries || { state: "ready" };
      if (lib.state === "ready") return;
      if (lib.state === "failed") {
        throw Object.assign(fail(lib.message || "Auto-Tag's libraries couldn't be installed. Try again later."),
                            { cancelled: autotagCancelled.libraries });
      }
      if (lib.state !== "installing") throw fail("The installation stopped. Try again.");
      showAutotag(family, {
        title: "Installing Auto-Tag's libraries…",
        lines: ["This usually takes a minute or two."],
        progress: lib,
        actions: [["Cancel", async () => {
          autotagCancelled.libraries = true;
          try { await autotagPost("/autotag/install/cancel", new FormData()); } catch { /* shown on the next poll */ }
        }, true]],
      });
      await sleep(1000);
    }
  }

  async function downloadModel(family, kind, start) {
    autotagCancelled[kind] = false;
    const fail = (message) => Object.assign(new Error(message), { retry: true });
    if (start) {
      try { await autotagPost("/autotag/download", kindForm(kind)); } catch (e) { throw fail(e.message); }
    }
    const samples = [];
    for (;;) {
      const k = (await fetchAutotagStatus()).kinds[kind];
      const d = k.download;
      if (k.installed && d.state !== "running") return;
      if (d.state === "failed") {
        throw Object.assign(fail(d.message || "The download failed. Try again later."),
                            { cancelled: autotagCancelled[kind] });
      }
      if (d.state !== "running") throw fail("The download stopped. Try again.");
      const now = Date.now();
      samples.push([now, d.done]);
      while (samples.length > 2 && now - samples[0][0] > 15000) samples.shift();
      let left = "";
      const [t0, b0] = samples[0];
      if (now - t0 >= 3000 && d.done > b0) {
        const secs = (d.total - d.done) / ((d.done - b0) / ((now - t0) / 1000));
        left = secs < 60 ? " · less than a minute left"
          : ` · about ${plural(Math.round(secs / 60), "minute")} left`;
      }
      showAutotag(family, {
        title: `Downloading the ${KIND_NAMES[kind]}…`,
        lines: [`${bytesText(d.done)} of ${bytesText(d.total)}${left}`],
        progress: d,
        actions: [["Cancel", async () => {
          autotagCancelled[kind] = true;
          try { await autotagPost("/autotag/cancel", kindForm(kind)); } catch { /* shown on the next poll */ }
        }, true]],
      });
      await sleep(1000);
    }
  }

  // Waits for a run (started here or by another box) and merges its tags into this box, if
  // they are for the image in the form now.
  async function waitForResult(family, job) {
    autotagRunning.add(family);
    delete autotagUndo[family];
    updateAutotagButtons();
    try {
      const result = await job;
      const file = fileInput.files[0];
      if (!file || imageKey(file) !== result.imageKey) {
        showAutotag(family, { title: "The image changed while Auto-Tag was running. Press Auto-Tag again for the new image." });
      } else {
        mergeAutotag(family, result);
      }
    } catch (e) {
      const btn = autotagButtonFor(family);
      const retry = e.retry && !e.cancelled ? [["Try again", () => autotagClick(btn)]] : [];
      showAutotag(family, { title: e.message, error: !e.cancelled, actions: retry });
    } finally {
      autotagRunning.delete(family);
      updateAutotagButtons();
    }
  }

  // Tags compare without case, with "_" and spaces alike.
  function tagKey(tag) { return tag.toLowerCase().replace(/[\s_]+/g, "_"); }
  function boxTags(family) {
    const value = tagArea(family).value;
    return isComma(family) ? commaTags(value) : spaceTags(value);
  }

  function mergeAutotag(family, result) {
    const area = tagArea(family);
    const comma = isComma(family);
    const have = new Set(boxTags(family).map(tagKey));
    const max = autotagStatus ? Number(autotagStatus.max_new_tags) || 200 : 200;
    const added = [];
    let already = 0;
    let over = 0;
    const wasEmpty = have.size === 0;
    const learned = result.tags.map((t) => learnKind(family, t.name, t.category)).some(Boolean);
    for (const t of result.tags) {
      const written = comma ? t.name.replace(/_/g, " ") : t.name;
      if (!written || (comma && written.includes(",")) || (!comma && /\s/.test(written))) continue;
      const key = tagKey(written);
      if (have.has(key)) { already++; continue; }
      if (added.length >= max) { over++; continue; }
      have.add(key);
      added.push(written);
    }
    const sep = comma ? ", " : " ";
    if (added.length) {
      const text = area.value.replace(comma ? /[\s,]+$/ : /\s+$/, "");
      area.value = (text ? text + sep : "") + added.join(sep);
      hideCheck();
      allTagHints();
    } else if (learned) {
      allTagHints();  // a tag already there may now be known as an artist (counters, colours)
    }
    autotagUndo[family] = added;
    if (!added.length) {
      showAutotag(family, { title: "Auto-tagging complete.",
                            lines: ["No new tags found; your tags are unchanged."] });
      return;
    }
    const parts = [`Added ${plural(added.length, "new tag")}`];
    if (already) parts.push(`${already} ${already === 1 ? "was" : "were"} already there`);
    let line = parts.join("; ") + (wasEmpty ? "." : ". Your own tags were kept.") +
      " Auto-Tag can be wrong, so check tags before posting; the least certain are at the end.";
    if (over) {
      line += over === 1 ? ` The least certain one was left out (the limit is ${max}).`
        : ` The ${over} least certain were left out (the limit is ${max}).`;
    }
    showAutotag(family, { title: "Auto-tagging complete.", lines: [line],
                          actions: [["Undo", () => undoAutotag(family), true]] });
  }

  // Removes the tags the last run added that are still in the box; keeps everything else.
  function undoAutotag(family) {
    const added = new Set((autotagUndo[family] || []).map(tagKey));
    delete autotagUndo[family];
    const current = boxTags(family);
    const keep = current.filter((t) => !added.has(tagKey(t)));
    const removed = current.length - keep.length;
    if (removed) {
      tagArea(family).value = keep.join(isComma(family) ? ", " : " ");
      hideCheck();
      allTagHints();
    }
    showAutotag(family, { title: `Undone: removed ${plural(removed, "tag")}.` });
  }

  // A new image (or none): remembered results and Undo no longer apply.
  function autotagImageChanged() {
    for (const kind of Object.keys(autotagResults)) delete autotagResults[kind];
    for (const family of Object.keys(autotagUndo)) delete autotagUndo[family];
    for (const btn of autotagButtons) {
      if (!autotagRunning.has(btn.dataset.family)) hideAutotag(btn.dataset.family);
    }
    updateAutotagButtons();
  }

  for (const btn of autotagButtons) btn.addEventListener("click", () => autotagClick(btn));
  if (autotagButtons.length) {
    updateAutotagButtons();  // "Add an image first" on a click, even if the status never comes
    fetchAutotagStatus().then(updateAutotagButtons, () => { /* explained on click */ });
  }

  // ------------------------------------------------------------------ Start over
  // (The button's id is still "clear".) Clears the image, text, tags, results and typed keys.
  // Ticked sites come back as remembered, and saved logins are kept (only Forget removes them).
  $("clear").addEventListener("click", () => {
    const snapshot = takeSnapshot();
    form.reset();
    resultsFor = null;
    resultsFolded = false;
    $("results-folded").hidden = true;
    showResultsBody(true);
    postUnticked.clear();
    progress.textContent = "";
    restoreSites();
    for (const box of destBoxes) {
      if (hasSavedLogin(box.value)) showLoginState(box.value, "saved");
    }
    fileInput.value = "";
    updatePreview();
    showErrors([]);
    resultList.replaceChildren();
    resultsSection.hidden = true;
    hideCheck();
    clearApiKeys();
    document.title = APP_TITLE;
    for (const hint of form.querySelectorAll(".convert-row .hint")) {
      hint.textContent = hint.dataset.default;
    }
    for (const note of form.querySelectorAll(".rating-note")) note.textContent = "";
    removeAddedSources();
    updateVisibility();
    allTagHints();
    showDescriptionTab(false);
    descriptionHint();
    sourcesHint();
    showUndo(snapshot);
  });

  // ------------------------------------------------------------------ Undo after Start over
  // Start over keeps what it cleared in page memory, so a stray click costs nothing: Undo
  // beside it brings back the image, every field, the selected sites and the source boxes.
  // Undo goes away at the next change to the form (hideCheck), Check or Post. Typed keys and
  // passwords aren't kept (Start over clears them on purpose), nor results. "Cleared." is also
  // said to screen readers through a live region that is always there.
  function takeSnapshot() {
    const fields = [];
    for (const el of form.elements) {
      if (el.matches("input.source, input[type=password], input[type=file], button, fieldset")) continue;
      if (!el.name && !el.dataset.ratingTag) continue;
      fields.push([el, el.type === "checkbox" || el.type === "radio" ? el.checked : el.value]);
    }
    return { fields, file: fileInput.files && fileInput.files[0] ? fileInput.files[0] : null,
             sources: sourceList ? sourceBoxes().map((b) => b.value) : [],
             posted: [...postUnticked] };
  }
  function showUndo(snapshot) {
    undoSnapshot = snapshot;
    $("cleared").hidden = false;
    $("cleared-said").textContent = "Cleared. Undo is next to Start over.";
  }
  function dropUndo() {
    if (!undoSnapshot) return;
    undoSnapshot = null;
    $("cleared").hidden = true;
    $("cleared-said").textContent = "";
  }
  $("preview").addEventListener("click", dropUndo);
  form.addEventListener("submit", dropUndo);
  $("undo-clear").addEventListener("click", () => {
    const snap = undoSnapshot;
    dropUndo();
    if (!snap) return;
    if (snap.file) setFile([snap.file]);
    for (const [el, value] of snap.fields) {
      if (el.type === "checkbox" || el.type === "radio") el.checked = value; else el.value = value;
    }
    if (sourceList) {
      snap.sources.forEach((value, i) => {
        const box = sourceBoxes()[i] || addSourceBox("");
        if (box) box.value = value;
      });
    }
    postUnticked.clear();
    for (const id of snap.posted) postUnticked.add(id);
    hideCheck();
    updateVisibility();
    allTagHints();
    descriptionHint();
    sourcesHint();
    $("clear").focus();
  });

  // ------------------------------------------------------------------ submit and Check before posting
  async function postForm(url, data) {
    let response;
    try {
      response = await fetch(url, {
        method: "POST",
        body: data,
        headers: { "X-CSRF-Token": csrfToken },
        credentials: "same-origin",
      });
    } catch {
      throw new Error(MSG_NO_APP);
    }
    let body = null;
    try { body = await response.json(); } catch { body = null; }
    if (!body) throw new Error(`The app had a problem (HTTP ${response.status}). Try again; if it ` +
                                "keeps happening, restart the app.");
    return body;
  }

  // Form data for the ticked sites only: never send credentials for sites that aren't ticked.
  function buildFormData() {
    const data = new FormData(form);
    for (const box of destBoxes) {
      if (!box.checked) {
        for (const suffix of ["_username", "_api_key", "_parent_id", "_anonymous"]) {
          data.delete(box.value + suffix);
        }
      }
    }
    return data;
  }

  // Checks done in the page before anything is sent. Returns false to stop.
  function preflight(action) {
    showErrors([]);
    const file = fileInput.files[0];
    if (file && file.size > maxBytes) {
      showErrors([`The file is larger than the ${form.dataset.maxMb} MB limit.`]);
      return false;
    }
    if (action === "post") {
      const names = checkedDests().map((b) => b.dataset.name);
      if (!names.length) return false;
      const list = joinNames(names);
      const warnings = fileWarnings();
      const warnText = warnings.length
        ? "\n\nWarnings (those sites will probably reject it):\n" + warnings.map((w) => "• " + w).join("\n")
        : "";
      const noteText = postNotes().map((n) => "\n\n" + n).join("");
      if (!window.confirm(`Post this image to ${list}?${warnText}${noteText}`)) return false;
    }
    return true;
  }

  const progress = $("progress");
  let progressTimer = null;
  function startProgress(names) {
    const started = Date.now();
    const tick = () => {
      const secs = Math.round((Date.now() - started) / 1000);
      progress.textContent = `Posting to ${names.join(", ")}… ${secs} s (large files can take a few minutes)`;
    };
    tick();
    progressTimer = setInterval(tick, 1000);
  }
  function stopProgress() {
    clearInterval(progressTimer);
    progressTimer = null;
    progress.textContent = "";
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!preflight("post")) return;
    const data = buildFormData();
    const postedFile = fileInput.files[0];

    posting = true;
    setBusy(submitBtn, true);
    $("preview").disabled = true;
    submitBtn.textContent = "Posting…";
    document.title = "Posting… – " + APP_TITLE;
    resultsSection.hidden = true;
    hideCheck();
    startProgress(checkedDests().map((b) => b.dataset.name));
    let summary = "";
    try {
      const body = await postForm("/upload", data);
      if (body.errors) {
        // The form was refused before any site was contacted: the typed keys stay.
        document.title = APP_TITLE;
        showFormErrors(body);
      } else {
        clearApiKeys();  // the sites were contacted
        summary = showResults(body.results || [], postedFile);
      }
    } catch (e) {
      // The local app couldn't be reached, so nothing was sent: the typed keys stay.
      document.title = APP_TITLE;
      showErrors([e.message]);
    } finally {
      stopProgress();
      progress.textContent = summary;  // kept until the next post or Start over
      posting = false;
      setBusy(submitBtn, false);
      $("preview").disabled = false;
      updateSubmitLabel();
    }
    // The image may have been replaced while posting: the results and ticks follow the box.
    if (summary) imageChanged();
  });

  // Warn before closing or reloading the tab while posting, or with a filled-in form.
  function formHasContent() {
    if (fileInput.files.length) return true;
    return Array.from(form.querySelectorAll("textarea, input.api-key, input.source"))
      .some((el) => el.value.trim() !== "");
  }
  window.addEventListener("beforeunload", (e) => {
    if (posting || formHasContent()) {
      e.preventDefault();
      e.returnValue = "";  // older browsers need this to show the prompt
    }
  });

  $("preview").addEventListener("click", async () => {
    if (!preflight("preview")) return;
    const btn = $("preview");
    setBusy(btn, true);
    const run = ++checkRun;
    try {
      const body = await postForm("/preview", buildFormData());
      if (run !== checkRun) return;  // the form changed while checking: the answer is out of date
      if (body.errors) {
        showFormErrors(body);
        previewSection.hidden = true;
      } else {
        showErrors([]);
        showPreviews(body.previews || [], postNotes());
        if (previewSection.scrollIntoView) previewSection.scrollIntoView({ behavior: "smooth", block: "start" });
      }
    } catch (e) {
      showErrors([e.message]);
    } finally {
      setBusy(btn, false);  // keys are kept: nothing was sent to any site
    }
  });

  // ------------------------------------------------------------------ tag suggestions
  // While you type in a tag box (3+ letters, then a short pause), the app server asks the
  // selected sites that use that box for matching tags (suggest.py), and up to 10 are shown as
  // a row of chips right under the box, in the page flow (nothing is covered). Clicking one,
  // or the arrow keys then Enter, replaces the word being typed. Nothing is ever added on its
  // own, and a failed lookup shows nothing. Only typing asks: text written by Auto-Tag, Undo
  // or copying tags doesn't. Turned off with [suggestions] enabled = false in settings.toml
  // (the form's data-suggest): then nothing here is set up. Text from the sites is only ever
  // set as textContent.
  const SUGGEST_ON = form.dataset.suggest !== "off";
  // A coloured dot for the kind of tag ([suggestions] colors in settings.toml). Only these
  // names ever become a class; the kind is also in the hover text and read out.
  const SUGGEST_COLORS = form.dataset.suggestColors !== "off";
  const SUGGEST_CATEGORIES = ["artist", "character", "species", "copyright", "meta", "lore", "model"];
  const SUGGEST_PAUSE = 250;  // ms after the last key
  const SUGGEST_MIN = 3;  // letters
  const SUGGEST_SHOWN = 20;  // at most; the server sends max_shown (settings.toml, default 10)
  const suggestBoxes = new Map();  // tag box → { list, timer, seq, items, active }
  // Why a tag matched, when its name doesn't simply start with what was typed (suggest.py).
  const SUGGEST_NOTES = { alias: "alias: ", other_name: "other name: ", abbreviation: "short for: " };
  function suggestNote(tag) {
    if (tag.why === "spelling") return "close spelling";
    if (typeof tag.alias !== "string" || !tag.alias) return "";
    return (SUGGEST_NOTES[tag.why] || SUGGEST_NOTES.alias) + tag.alias;
  }
  const shortCount = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 });
  // A mouse button is down: closing a row then would move what is being clicked (the row is
  // in the page flow), so a box that loses the focus waits for the button to come up.
  let mouseHeld = false;

  function isTagSeparator(area, ch) {
    return area.dataset.tagFormat === "comma" ? ch === "," || ch === "\n" : /\s/.test(ch);
  }
  // The tag around the cursor: { start, end, text } (text runs from start to the cursor), or
  // null when text is selected.
  function wordAtCursor(area) {
    const pos = area.selectionStart;
    if (pos !== area.selectionEnd) return null;
    const value = area.value;
    let start = pos;
    while (start > 0 && !isTagSeparator(area, value[start - 1])) start--;
    while (start < pos && /\s/.test(value[start])) start++;  // the space after a comma
    let end = pos;
    while (end < value.length && !isTagSeparator(area, value[end])) end++;
    return { start, end, text: value.slice(start, pos) };
  }
  function lookupText(text) { return text.replace(/^-+/, "").replace(/\*/g, "").trim(); }

  function closeSuggestions(area) {
    const st = suggestBoxes.get(area);
    if (!st) return;
    clearTimeout(st.timer);
    st.seq++;  // an answer still on its way is dropped
    st.items = [];
    st.active = -1;
    st.list.hidden = true;
    st.list.replaceChildren();
    area.setAttribute("aria-expanded", "false");
    area.removeAttribute("aria-activedescendant");
  }
  function closeAllSuggestions() { for (const area of suggestBoxes.keys()) closeSuggestions(area); }

  function setActive(area, index) {
    const st = suggestBoxes.get(area);
    st.active = index;
    [...st.list.children].forEach((li, i) => li.setAttribute("aria-selected", String(i === index)));
    area.setAttribute("aria-activedescendant", st.list.children[index].id);
  }

  function showSuggestions(area, tags) {
    const st = suggestBoxes.get(area);
    // A kind learned here can settle a counter's rule (AIBooru's artist tag): refresh them.
    if (tags.map((tag) => learnKind(familyOf(area), tag.name, tag.category)).some(Boolean)) allTagHints();
    st.items = tags;
    st.active = -1;
    st.list.replaceChildren();
    tags.forEach((tag, i) => {
      const li = document.createElement("li");
      li.id = `${st.list.id}-${i}`;
      li.setAttribute("role", "option");
      li.setAttribute("aria-selected", "false");
      const name = document.createElement("span");
      name.className = "suggest-name";
      name.textContent = String(tag.name);
      li.appendChild(name);
      const kind = SUGGEST_COLORS && SUGGEST_CATEGORIES.includes(tag.category) ? tag.category : "";
      if (kind) {
        li.classList.add("has-kind", `cat-${kind}`);
        const said = document.createElement("span");
        said.className = "visually-hidden";
        said.textContent = `, ${kind}`;
        li.appendChild(said);
      }
      const noteText = suggestNote(tag);
      if (noteText) {
        const note = document.createElement("span");
        note.className = "suggest-note";
        note.textContent = noteText;
        li.appendChild(note);
      }
      if (Number.isInteger(tag.count)) {
        const count = document.createElement("span");
        count.className = "suggest-count";
        count.textContent = shortCount.format(tag.count);
        li.appendChild(count);
      }
      li.title = [kind ? kind[0].toUpperCase() + kind.slice(1) : "",
                  Number.isInteger(tag.count) ? `${tag.count.toLocaleString("en-US")} posts` : ""]
        .filter(Boolean).join(" · ");
      // mousedown, not click: the box keeps the focus (and its cursor) while choosing.
      li.addEventListener("mousedown", (e) => { e.preventDefault(); chooseSuggestion(area, i); });
      st.list.appendChild(li);
    });
    st.list.hidden = tags.length === 0;
    area.setAttribute("aria-expanded", String(tags.length > 0));
    area.removeAttribute("aria-activedescendant");
  }

  // Replace the tag being typed with the suggestion, then the box's separator, and leave the
  // cursor ready for the next tag. Counts as typing (counters update, an old check hides).
  function chooseSuggestion(area, index) {
    const st = suggestBoxes.get(area);
    const tag = st.items[index];
    const word = wordAtCursor(area);
    if (!tag || !word) { closeSuggestions(area); return; }
    const comma = area.dataset.tagFormat === "comma";
    const after = area.value.slice(word.end);
    let insert = String(tag.name);
    let skip = 0;  // a separator already there: move past it instead of adding one
    if (comma) {
      const m = after.match(/^,[ \t]*/);
      if (m) skip = m[0].length; else insert += ", ";
    } else if (/^\s/.test(after)) {
      skip = 1;
    } else {
      insert += " ";
    }
    area.setRangeText(insert, word.start, word.end, "end");
    if (skip) area.setSelectionRange(area.selectionEnd + skip, area.selectionEnd + skip);
    closeSuggestions(area);
    area.dispatchEvent(new Event("input", { bubbles: true }));
  }

  async function lookUpTags(area) {
    const st = suggestBoxes.get(area);
    const family = familyOf(area);
    const sites = checkedDests().filter((b) => b.dataset.family === family).map((b) => b.value);
    const word = wordAtCursor(area);
    // Only while you're typing in this box, with a site selected.
    if (document.activeElement !== area || !sites.length || !word ||
        lookupText(word.text).length < SUGGEST_MIN) {
      closeSuggestions(area);
      return;
    }
    const mine = ++st.seq;
    const data = new FormData();
    data.append("family", family);
    data.append("q", word.text);
    for (const id of sites) data.append("site", id);
    let body;
    try { body = await postForm("/tags/suggest", data); } catch { return; }
    if (mine !== st.seq || document.activeElement !== area || !body || !Array.isArray(body.tags)) return;
    showSuggestions(area, body.tags.filter((t) => t && typeof t.name === "string" && t.name).slice(0, SUGGEST_SHOWN));
  }

  if (SUGGEST_ON) {
    document.addEventListener("mousedown", () => { mouseHeld = true; }, true);
    document.addEventListener("mouseup", () => { mouseHeld = false; }, true);
    // A button released outside the window is never seen here: leaving the window ends it,
    // and closes the rows of boxes that no longer have the focus.
    window.addEventListener("blur", () => {
      mouseHeld = false;
      for (const area of suggestBoxes.keys()) if (document.activeElement !== area) closeSuggestions(area);
    });
  }
  for (const area of SUGGEST_ON ? tagAreas : []) {
    // The row of chips sits right under the box, above its tag counter.
    const list = document.createElement("ul");
    list.id = `${area.id}-suggestions`;
    list.className = "tag-suggest";
    list.setAttribute("role", "listbox");
    list.setAttribute("aria-label", "Tag suggestions");
    list.hidden = true;
    (area.closest(".tag-field") || area).after(list);
    area.setAttribute("role", "combobox");
    area.setAttribute("aria-autocomplete", "list");
    area.setAttribute("aria-controls", list.id);
    area.setAttribute("aria-expanded", "false");
    const st = { list, timer: 0, seq: 0, items: [], active: -1 };
    suggestBoxes.set(area, st);

    area.addEventListener("input", (e) => {
      if (e.isComposing) return;  // an input method is still composing the text
      clearTimeout(st.timer);
      st.seq++;
      st.timer = setTimeout(() => lookUpTags(area), SUGGEST_PAUSE);
    });
    area.addEventListener("keydown", (e) => {
      if (st.list.hidden || !st.items.length) return;  // keys work as usual
      if (e.key === "ArrowDown") {
        e.preventDefault();
        setActive(area, (st.active + 1) % st.items.length);
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        setActive(area, st.active <= 0 ? st.items.length - 1 : st.active - 1);
      } else if (e.key === "Enter" && st.active >= 0) {
        e.preventDefault();
        chooseSuggestion(area, st.active);
      } else if (e.key === "Escape") {
        e.preventDefault();
        closeSuggestions(area);
      } else if (e.key === "Tab") {
        closeSuggestions(area);
      }
    });
    area.addEventListener("blur", () => {
      if (!mouseHeld) { closeSuggestions(area); return; }
      st.seq++;  // no new answer while waiting
      clearTimeout(st.timer);
      document.addEventListener("mouseup", () => setTimeout(() => {
        if (document.activeElement !== area) closeSuggestions(area);
      }), { once: true });
    });
  }
  form.addEventListener("change", (e) => { if (e.target.name === "dest") closeAllSuggestions(); });
  form.addEventListener("reset", closeAllSuggestions);

  // ------------------------------------------------------------------ update notice
  // The app server asks GitHub at most once a day (updates.py); the page shows a banner only
  // for a newer version not yet dismissed. Any failure shows nothing.
  const UPDATE_KEY = "mbu.update.dismissed";
  async function checkForUpdate() {
    const banner = $("update-banner");
    if (!banner) return;
    let newer;
    try {
      newer = (await postForm("/update/status", new FormData())).newer;
    } catch { return; }
    if (!newer || typeof newer.version !== "string" || typeof newer.url !== "string") return;
    if (stored(UPDATE_KEY) === newer.version) return;
    $("update-text").textContent = `Version ${newer.version} is available.`;
    $("update-link").href = newer.url;
    $("update-dismiss").onclick = () => {
      banner.hidden = true;
      store(UPDATE_KEY, newer.version);
    };
    banner.hidden = false;
  }
  checkForUpdate();

  // Browsers may restore form state on reload; remembered sites win, then sync the UI.
  restoreSites();
  updatePreview();
  updateVisibility();
  allTagHints();
  descriptionHint();
  sourcesHint();
})();
