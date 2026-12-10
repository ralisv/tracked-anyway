// Runs in every frame before the page's scripts. Wraps browser APIs used for fingerprinting and,
// twice a second, reports how often each script called each API since the last report.
(() => {
  const NativeError = Error;
  const calls = new Map();

  // Bot checks spot these names on window; Playwright's stub finds its binding through _global instead.
  const send = window.__fpReport;
  const controller = window.__playwright__binding__controller__;
  if (controller) controller._global = { __playwright__binding__: window.__playwright__binding__ };
  const names = ["__fpReport", "__playwright__binding__", "__playwright__binding__controller__"];
  for (const name of names) delete window[name];

  /** The address of the script calling a hooked API: the first web address on the stack. Our own
   *  code has none, and code run by eval counts as its caller's. */
  function caller() {
    const limit = NativeError.stackTraceLimit;
    NativeError.stackTraceLimit = 30;
    const stack = String(new NativeError().stack);
    NativeError.stackTraceLimit = limit;
    return stack.match(/(?:https?|file):\/\/[^\s()]+?(?=:\d+:\d+)/)?.[0] ?? location.href;
  }

  /** Counts one call to api by the calling script, keeping up to 50 different extras, e.g. the text drawn. */
  function note(api, extra) {
    const script = caller();
    const key = api + " " + script;
    if (!calls.has(key)) calls.set(key, { api, script, frame: location.href, n: 0, extra: new Set() });
    const call = calls.get(key);
    call.n++;
    if (extra !== undefined && call.extra.size < 50) call.extra.add(String(extra).slice(0, 120));
  }

  /** Sends the counts since the last report to Python, then starts afresh. */
  function report() {
    if (!calls.size || typeof send !== "function") return;
    const batch = [...calls.values()].map((call) => ({ ...call, extra: [...call.extra] }));
    calls.clear();
    send(batch).catch(() => {});
  }
  setInterval(report, 500);
  addEventListener("pagehide", report);

  /** Makes the method, getter or constructor owner[name] run onCall(this, args) first. Being a Proxy,
   *  it keeps the original's name and length and still prints as native code. */
  function hook(owner, name, onCall) {
    const d = owner && Object.getOwnPropertyDescriptor(owner, name);
    const key = typeof d?.value === "function" ? "value" : d?.get ? "get" : null;
    if (!key) return;
    d[key] = new Proxy(d[key], {
      apply(target, self, args) {
        try { onCall(self, args); } catch {}
        return Reflect.apply(target, self, args);
      },
      construct(target, args, newTarget) {
        try { onCall(null, args); } catch {}
        return Reflect.construct(target, args, newTarget);
      },
    });
    Object.defineProperty(owner, name, d);
  }

  // Canvas: draw text, read the pixels back.
  /** Notes that a script read the canvas's pixels, with the canvas's size. */
  function readCanvas(canvas) {
    note("canvas.read", `${canvas.width}x${canvas.height}`);
  }
  hook(HTMLCanvasElement.prototype, "toDataURL", readCanvas);
  hook(HTMLCanvasElement.prototype, "toBlob", readCanvas);
  hook(window.OffscreenCanvas?.prototype, "convertToBlob", readCanvas);
  for (const proto of [window.CanvasRenderingContext2D?.prototype, window.OffscreenCanvasRenderingContext2D?.prototype]) {
    hook(proto, "getImageData", (ctx) => readCanvas(ctx.canvas));
    hook(proto, "fillText", (_, a) => note("canvas.text", a[0]));
    hook(proto, "strokeText", (_, a) => note("canvas.text", a[0]));
    hook(proto, "measureText", (ctx) => note("canvas.measureText", ctx.font));
  }

  // WebGL: the unmasked GPU vendor and renderer are the classic tell.
  const UNMASKED = { 37445: "vendor", 37446: "renderer" };
  for (const proto of [window.WebGLRenderingContext?.prototype, window.WebGL2RenderingContext?.prototype]) {
    hook(proto, "getParameter", (_, a) => a[0] in UNMASKED && note("webgl.unmasked", UNMASKED[a[0]]));
    hook(proto, "getSupportedExtensions", () => note("webgl.extensions"));
    hook(proto, "getShaderPrecisionFormat", () => note("webgl.precision"));
    hook(proto, "readPixels", () => note("webgl.readPixels"));
  }

  // Audio: render a signal offline and read the samples.
  hook(window, "OfflineAudioContext", () => note("audio.offlineContext"));
  hook(window.BaseAudioContext?.prototype, "createOscillator", () => note("audio.oscillator"));
  hook(window.BaseAudioContext?.prototype, "createDynamicsCompressor", () => note("audio.compressor"));
  hook(window.AudioBuffer?.prototype, "getChannelData", () => note("audio.read"));
  hook(window.AnalyserNode?.prototype, "getFloatFrequencyData", () => note("audio.read"));

  // Fonts: check which fonts are installed.
  hook(window.FontFaceSet?.prototype, "check", (_, a) => note("fonts.check", a[0]));

  // Device and browser details. Each is common on its own; many from one script is a sweep.
  for (const name of ["hardwareConcurrency", "deviceMemory", "platform", "languages", "plugins",
                      "mimeTypes", "maxTouchPoints", "webdriver", "connection", "pdfViewerEnabled", "vendor"])
    hook(Navigator.prototype, name, () => note("navigator." + name));
  for (const name of ["width", "height", "availWidth", "availHeight", "availLeft", "availTop",
                      "colorDepth", "pixelDepth"])
    hook(Screen.prototype, name, () => note("screen." + name));
  hook(window.NavigatorUAData?.prototype, "getHighEntropyValues", (_, a) => note("navigator.uaHighEntropy", a[0]));
  hook(Navigator.prototype, "getBattery", () => note("navigator.getBattery"));
  hook(window.MediaDevices?.prototype, "enumerateDevices", () => note("mediaDevices.enumerate"));
  hook(window.SpeechSynthesis?.prototype, "getVoices", () => note("speech.getVoices"));
  hook(Intl.DateTimeFormat.prototype, "resolvedOptions", () => note("intl.resolvedOptions"));
  hook(window, "RTCPeerConnection", () => note("webrtc.peerConnection"));

  // Which media formats, permissions, storage, GPU and keyboard layout the browser has.
  hook(HTMLMediaElement.prototype, "canPlayType", (_, a) => note("media.canPlayType", a[0]));
  hook(window.MediaSource, "isTypeSupported", (_, a) => note("media.isTypeSupported", a[0]));
  hook(window.MediaRecorder, "isTypeSupported", (_, a) => note("media.isTypeSupported", a[0]));
  hook(window.Permissions?.prototype, "query", (_, a) => note("permissions.query", a[0]?.name));
  hook(window.StorageManager?.prototype, "estimate", () => note("storage.estimate"));
  hook(window.GPU?.prototype, "requestAdapter", () => note("webgpu.adapter"));
  hook(window.GPUAdapter?.prototype, "info", () => note("webgpu.adapterInfo"));
  hook(window.Keyboard?.prototype, "getLayoutMap", () => note("keyboard.layout"));
  hook(window.AudioContext?.prototype, "baseLatency", () => note("audio.baseLatency"));

  // Media queries ordinary pages rarely ask (unlike dark mode or less motion), so asking is telling.
  const RARE_QUERY = /color-gamut|dynamic-range|forced-colors|inverted-colors|monochrome|prefers-contrast|transparency/;
  hook(window, "matchMedia", (_, a) => RARE_QUERY.test(a[0]) && note("css.matchMedia", a[0]));
})();
