// Finds consent dialogs in this frame: visible boxes pinned over the page whose text is about cookies or
// consent, with the buttons inside them. A box may have no buttons at all, e.g. a teaser that opens the
// real dialog when clicked. An iframe, or a page with no pinned box to choose in (e.g. a full-page
// consent wall), counts as a dialog itself if it offers a choice. Looks inside open shadow roots too.
// Kinds are tried in the order rules.json lists them; the first match wins.
(rules) => {
  const CLICKABLE = [
    "button", "a", "[role=button]", "input[type=button]", "input[type=submit]",
    "[onclick]", "[tabindex]", "[class*=button i]", "[class*=btn i]",
  ].join();
  const topic = new RegExp(rules.topic.join("|"), "iu");
  const kinds = Object.entries(rules.kinds).map(([kind, words]) => [kind, new RegExp(words.join("|"), "iu")]);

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

  /** The colour seen behind el's text: its own background, or the first one behind it that isn't transparent. */
  function background(el) {
    for (; el; el = parent(el)) {
      const color = getComputedStyle(el).backgroundColor;
      if (color !== "rgba(0, 0, 0, 0)") return color;
    }
    return null;
  }

  /** The visible buttons inside box, innermost only, with what they say and how they look. */
  function buttons(box) {
    const found = [];
    for (const root of roots(box))
      for (const el of root.querySelectorAll(CLICKABLE)) {
        const text = label(el);
        if (!text || text.length > 60 || el.querySelector(CLICKABLE) || !visible(el)) continue;
        const style = getComputedStyle(el);
        found.push({
          text,
          kind: kinds.find(([, words]) => words.test(text))?.[0] ?? null,
          tag: el.tagName.toLowerCase(),
          box: rect(el),
          color: style.color,
          background: background(el),
          fontSize: style.fontSize,
          fontWeight: style.fontWeight,
        });
      }
    return found;
  }

  function describe(box) {
    const found = buttons(box);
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
    };
  }

  const choice = (dialog) => dialog.kinds.includes("accept") || dialog.kinds.includes("reject");
  const dialogs = roots(document)
    .flatMap((root) => [...root.querySelectorAll("*")].filter(pinned))
    .filter((box) => visible(box) && topic.test(box.innerText))
    .map(describe);
  if (document.body && (window !== window.top || !dialogs.some(choice))) {
    const page = describe(document.body);
    if (choice(page) && topic.test(document.body.innerText)) dialogs.push(page);
  }
  return dialogs;
}
