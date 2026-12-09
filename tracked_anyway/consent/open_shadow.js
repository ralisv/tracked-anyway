// Runs in every frame before the page's scripts. Makes every shadow root open, so that consent dialogs
// inside closed ones (e.g. Seznam's) can be found and clicked.
Element.prototype.attachShadow = new Proxy(Element.prototype.attachShadow, {
  apply: (attach, el, [init]) => Reflect.apply(attach, el, [{ ...init, mode: "open" }]),
});
