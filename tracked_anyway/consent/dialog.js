// Finds consent dialogs in this frame: visible boxes pinned over the page whose text is about cookies or
// consent, with the buttons inside them. A box may have no buttons at all, e.g. a teaser that opens the
// real dialog when clicked. An iframe, or a page with no pinned box to choose in (e.g. a full-page
// consent wall), counts as a dialog itself if its buttons on screen offer to reject, or to accept and
// open settings.
// Looks inside open shadow roots too. Records each dialog's switches too, e.g. whether purposes on a
// settings screen start on. Kinds are tried in the order rules.json lists them; the first match wins.
// Given pick, returns the element to click instead: dialog pick.index's button labelled pick.text, or
// the dialog if text is null. With pick.switchOff, turns off the dialog's switches that are on and not
// locked, and returns how many.
({ rules, pick }) => {
  const CLICKABLE = [
    "button", "a", "[role=button]", "input[type=button]", "input[type=submit]",
    "[onclick]", "[tabindex]", "[class*=button i]", "[class*=btn i]",
  ].join();
  const topic = new RegExp(rules.topic.join("|"), "iu");
  const kinds = Object.entries(rules.kinds).map(([kind, words]) => [kind, new RegExp(words.join("|"), "iu")]);
  const states = new RegExp(`(?<!\\p{L})(${rules.states.join("|")})(?!\\p{L})`, "giu");

  /** The element's parent, stepping out of shadow roots. */
  function parent(el) {
    return el.parentElement ?? el.getRootNode().host ?? null;
  }

  /** node and every open shadow root inside it. */
  function roots(node) {
    const hosts = [node, ...node.querySelectorAll("*")].filter((el) => el.shadowRoot);
    return [node, ...hosts.flatMap((el) => roots(el.shadowRoot))];
  }

  /** Whether el is fixed or sticky, or marked as a dialog. */
  function pinned(el) {
    if (el.tagName === "DIALOG" || /dialog/.test(el.getAttribute("role")) || el.getAttribute("aria-modal") === "true")
      return true;
    const position = getComputedStyle(el).position;
    return position === "fixed" || position === "sticky";
  }

  function label(el) {
    return (el.innerText || el.value || el.getAttribute("aria-label") || "").replace(/\s+/g, " ").trim();
  }

  function rect(el) {
    const r = el.getBoundingClientRect();
    return { x: Math.round(r.x), y: Math.round(r.y), width: Math.round(r.width), height: Math.round(r.height) };
  }

  function visible(el) {
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && el.checkVisibility({ opacityProperty: true, visibilityProperty: true });
  }

  /** Whether part of el is inside the window. A pinned box that isn't, e.g. a teaser slid away, can't be seen. */
  function onScreen(el) {
    const r = el.getBoundingClientRect();
    return r.bottom > 0 && r.right > 0 && r.top < innerHeight && r.left < innerWidth;
  }

  /** The colour seen behind el's text: its own background, or the first one behind it that isn't transparent. */
  function background(el) {
    for (; el; el = parent(el)) {
      const color = getComputedStyle(el).backgroundColor;
      if (color !== "rgba(0, 0, 0, 0)") return color;
    }
    return null;
  }

  /** The visible buttons inside box, innermost only. For a whole page only those on screen: links in its
   *  footer, or a closed banner left further down, aren't a choice offered. */
  function buttons(box) {
    return roots(box).flatMap((root) => [...root.querySelectorAll(CLICKABLE)]).filter((el) => {
      const text = label(el);
      const shown = visible(el) && (box !== document.body || onScreen(el));
      return text && text.length <= 60 && !el.querySelector(CLICKABLE) && shown;
    });
  }

  /** What a button says and how it looks. */
  function describeButton(el) {
    const text = label(el);
    const style = getComputedStyle(el);
    return {
      text,
      kind: kinds.find(([, words]) => words.test(text))?.[0] ?? null,
      tag: el.tagName.toLowerCase(),
      box: rect(el),
      color: style.color,
      background: background(el),
      fontSize: style.fontSize,
      fontWeight: style.fontWeight,
    };
  }

  /** The words that name a switch: its own label, else the nearest text around it. Words for on and off
   *  (e.g. Seznam's "Zapnuto Vypnuto") don't count. */
  function switchLabel(el) {
    const name = (text) => (text ?? "").replace(states, "").replace(/\s+/g, " ").trim();
    let text = name(el.getAttribute("aria-label") || el.labels?.[0]?.innerText);
    for (let up = el; !text && up; up = parent(up)) text = name(up.innerText);
    return text.slice(0, 200);
  }

  /** The switches and checkboxes shown in box, e.g. one per purpose on a settings screen. Custom
   *  switches often hide the real checkbox, so its label or parent may be what shows. */
  function switches(box) {
    return roots(box)
      .flatMap((root) => [...root.querySelectorAll("input[type=checkbox], [role=switch], [role=checkbox]")])
      .filter((el) => [el, ...(el.labels ?? []), parent(el)].some((shown) => shown && visible(shown)));
  }

  function on(el) {
    return el.checked ?? el.getAttribute("aria-checked") === "true";
  }

  function locked(el) {
    return el.disabled || el.getAttribute("aria-disabled") === "true";
  }

  function describe(box) {
    const found = buttons(box).map(describeButton);
    const kinds = [...new Set(found.map((b) => b.kind).filter(Boolean))].sort();
    return {
      score: kinds.length,
      kinds,
      tag: box.tagName.toLowerCase(),
      text: box.innerText.slice(0, 3000),
      box: rect(box),
      zIndex: getComputedStyle(box).zIndex,
      shadow: box.getRootNode() instanceof ShadowRoot,
      clickable: box.matches("a[href], button, [role=button]") || getComputedStyle(box).cursor === "pointer",
      buttons: found.slice(0, 50),
      switches: switches(box)
        .slice(0, 100)
        .map((el) => ({ label: switchLabel(el), on: on(el), disabled: locked(el) })),
    };
  }

  const choice = (dialog) => dialog.kinds.includes("accept") || dialog.kinds.includes("reject");
  const boxes = roots(document)
    .flatMap((root) => [...root.querySelectorAll("*")].filter(pinned))
    .filter((box) => visible(box) && onScreen(box) && topic.test(box.innerText));
  const dialogs = boxes.map(describe);
  if (document.body && (window !== window.top || !dialogs.some(choice))) {
    const page = describe(document.body);
    const wall = page.kinds.includes("reject") || (page.kinds.includes("accept") && page.kinds.includes("settings"));
    if (wall && topic.test(document.body.innerText)) {
      boxes.push(document.body);
      dialogs.push(page);
    }
  }
  if (!pick) return dialogs;
  const box = boxes[pick.index];
  if (box && pick.switchOff) {
    const toggled = switches(box).filter((el) => on(el) && !locked(el));
    toggled.forEach((el) => el.click());
    return toggled.length;
  }
  return box && (pick.text === null ? box : buttons(box).find((el) => label(el) === pick.text));
}
