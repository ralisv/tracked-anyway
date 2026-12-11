// Runs in every frame before the page's scripts. Wraps browser APIs used for fingerprinting and,
// twice a second, reports how often each script called each API since the last report.
//
// The APIs follow Laperdrix et al., "Browser Fingerprinting: A Survey", ACM Transactions on the Web
// 14(2), 2020, doi:10.1145/3386040, and the list of what Firefox's fingerprinting protection covers,
// https://github.com/mozilla-firefox/firefox/blob/main/toolkit/components/resistfingerprinting/RFPTargets.inc
// Checked against what FingerprintJS 5.3, BotD 2.0, CreepJS and OpenWPM's fingerprinting list read.
(() => {
  const NativeError = Error;
  let ParentError = null;
  try { if (parent !== window) ParentError = parent.Error; } catch {} // a cross-origin parent
  const calls = new Map();

  // Bot checks spot these names on window; Playwright's stub finds its binding through _global instead.
  const send = window.__fpReport;
  const controller = window.__playwright__binding__controller__;
  if (controller) controller._global = { __playwright__binding__: window.__playwright__binding__ };
  const names = ["__fpReport", "__playwright__binding__", "__playwright__binding__controller__"];
  for (const name of names) delete window[name];

  /** The stack where we are, as the Error of a page makes it. */
  function stack(PageError) {
    const limit = PageError.stackTraceLimit;
    PageError.stackTraceLimit = 30;
    const text = String(new PageError().stack);
    PageError.stackTraceLimit = limit;
    return text;
  }

  /** The address of the script calling a hooked API: the first web address on the stack, else the
   *  page's (an inline script added by another has none; code run by eval counts as its caller's).
   *  A frame's first page, which scripts use before the frame loads, leaves the parent's scripts out
   *  of its stacks, but the parent's Error shows them. null for our own code, which Playwright runs
   *  from its UtilityScript. */
  function caller() {
    const own = stack(NativeError);
    const find = (stack) => stack.match(/(?:https?|file):\/\/[^\s()]+?(?=:\d+:\d+)/)?.[0];
    const url = find(own) ?? (ParentError && find(stack(ParentError)));
    return url ?? (own.includes("UtilityScript.") ? null : location.href);
  }

  /** Counts one call to api by the calling script, keeping up to 50 different extras, e.g. the text drawn. */
  function note(api, extra) {
    const script = caller();
    if (!script) return;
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
    hook(proto, "isPointInPath", () => note("canvas.isPointInPath"));
  }

  // WebGL: the unmasked GPU vendor and renderer are the classic tell; the other settings add detail.
  const UNMASKED = { 37445: "vendor", 37446: "renderer" };
  for (const proto of [window.WebGLRenderingContext?.prototype, window.WebGL2RenderingContext?.prototype]) {
    hook(proto, "getParameter", (_, a) =>
      a[0] in UNMASKED ? note("webgl.unmasked", UNMASKED[a[0]]) : note("webgl.parameter", a[0]));
    hook(proto, "getExtension", (_, a) => note("webgl.getExtension", a[0]));
    hook(proto, "getContextAttributes", () => note("webgl.contextAttributes"));
    hook(proto, "getSupportedExtensions", () => note("webgl.extensions"));
    hook(proto, "getShaderPrecisionFormat", () => note("webgl.precision"));
    hook(proto, "readPixels", () => note("webgl.readPixels"));
  }

  // Audio: render a signal offline and read the samples.
  hook(window, "OfflineAudioContext", () => note("audio.offlineContext"));
  hook(window.BaseAudioContext?.prototype, "createOscillator", () => note("audio.oscillator"));
  hook(window.BaseAudioContext?.prototype, "createDynamicsCompressor", () => note("audio.compressor"));
  hook(window.BaseAudioContext?.prototype, "createAnalyser", () => note("audio.analyser"));
  hook(window.BaseAudioContext?.prototype, "createScriptProcessor", () => note("audio.scriptProcessor"));
  hook(window.AudioBuffer?.prototype, "getChannelData", () => note("audio.read"));
  hook(window.AudioBuffer?.prototype, "copyFromChannel", () => note("audio.read"));
  for (const name of ["getFloatFrequencyData", "getByteFrequencyData", "getFloatTimeDomainData", "getByteTimeDomainData"])
    hook(window.AnalyserNode?.prototype, name, () => note("audio.read"));
  hook(window.BaseAudioContext?.prototype, "sampleRate", () => note("audio.sampleRate"));
  hook(window.AudioDestinationNode?.prototype, "maxChannelCount", () => note("audio.maxChannelCount"));
  hook(window.AudioContext?.prototype, "baseLatency", () => note("audio.baseLatency"));
  hook(window.AudioContext?.prototype, "outputLatency", () => note("audio.outputLatency"));

  // Fonts: check which fonts are installed, by asking, by loading them by name, or by measuring text set
  // in each font in turn, in HTML, in SVG or as a text range.
  hook(window.FontFaceSet?.prototype, "check", (_, a) => note("fonts.check", a[0]));
  hook(window, "FontFace", (_, a) => note("fonts.fontFace", a[0]));
  hook(window, "queryLocalFonts", () => note("fonts.local"));
  const font = (element) => element?.style?.fontFamily || undefined;
  for (const name of ["offsetWidth", "offsetHeight"])
    hook(HTMLElement.prototype, name, (element) => note("element." + name, font(element)));
  for (const name of ["getBoundingClientRect", "getClientRects"]) {
    hook(Element.prototype, name, (element) => note("element." + name, font(element)));
    hook(Range.prototype, name, () => note("range." + name));
  }
  for (const name of ["getComputedTextLength", "getSubStringLength", "getExtentOfChar"])
    hook(window.SVGTextContentElement?.prototype, name, (element) => note("svg." + name, font(element)));
  hook(window.SVGGraphicsElement?.prototype, "getBBox", (element) => note("svg.getBBox", font(element)));

  // Device and browser details: everything on navigator and screen. Each is common on its own; many from
  // one script is a sweep.
  for (const name of Object.getOwnPropertyNames(Navigator.prototype))
    if (name !== "constructor") hook(Navigator.prototype, name, () => note("navigator." + name));
  for (const name of ["brands", "mobile", "platform", "toJSON"])
    hook(window.NavigatorUAData?.prototype, name, () => note("navigator.uaData." + name));
  for (const name of ["type", "effectiveType", "downlink", "downlinkMax", "rtt", "saveData"])
    hook(window.NetworkInformation?.prototype, name, () => note("navigator.connection." + name));
  hook(window.NavigatorUAData?.prototype, "getHighEntropyValues", (_, a) => note("navigator.uaHighEntropy", a[0]));
  for (const name of Object.getOwnPropertyNames(Screen.prototype))
    if (name !== "constructor") hook(Screen.prototype, name, () => note("screen." + name));
  for (const name of ["devicePixelRatio", "innerWidth", "innerHeight", "outerWidth", "outerHeight",
                      "screenX", "screenY", "screenLeft", "screenTop"])
    hook(window, name, () => note("window." + name));
  for (const name of ["width", "height", "scale"])
    hook(window.VisualViewport?.prototype, name, () => note("visualViewport." + name));
  hook(History.prototype, "length", () => note("history.length"));
  hook(Performance.prototype, "memory", () => note("performance.memory"));
  hook(Date.prototype, "getTimezoneOffset", () => note("date.timezoneOffset"));
  for (const name of ["DateTimeFormat", "NumberFormat", "Collator", "PluralRules", "RelativeTimeFormat",
                      "ListFormat", "DisplayNames", "Segmenter"])
    hook(Intl[name]?.prototype, "resolvedOptions", () => note("intl.resolvedOptions", name));
  hook(window.MediaDevices?.prototype, "enumerateDevices", () => note("mediaDevices.enumerate"));
  hook(window.MediaDevices?.prototype, "getSupportedConstraints", () => note("mediaDevices.constraints"));
  hook(window.SpeechSynthesis?.prototype, "getVoices", () => note("speech.getVoices"));
  hook(window, "RTCPeerConnection", () => note("webrtc.peerConnection"));
  hook(window.RTCPeerConnection?.prototype, "createOffer", () => note("webrtc.createOffer"));
  hook(window.RTCRtpSender, "getCapabilities", (_, a) => note("webrtc.capabilities", a[0]));
  hook(window.RTCRtpReceiver, "getCapabilities", (_, a) => note("webrtc.capabilities", a[0]));

  // Which media formats, permissions, storage, devices, sensors, GPU, passkey support and keyboard layout
  // the browser has.
  hook(HTMLMediaElement.prototype, "canPlayType", (_, a) => note("media.canPlayType", a[0]));
  hook(window.MediaSource, "isTypeSupported", (_, a) => note("media.isTypeSupported", a[0]));
  hook(window.MediaRecorder, "isTypeSupported", (_, a) => note("media.isTypeSupported", a[0]));
  const codec = (config) => config?.video?.contentType ?? config?.audio?.contentType;
  hook(window.MediaCapabilities?.prototype, "decodingInfo", (_, a) => note("media.decodingInfo", codec(a[0])));
  hook(window.MediaCapabilities?.prototype, "encodingInfo", (_, a) => note("media.encodingInfo", codec(a[0])));
  for (const name of ["VideoEncoder", "VideoDecoder", "AudioEncoder", "AudioDecoder"])
    hook(window[name], "isConfigSupported", (_, a) => note("media.codecSupported", a[0]?.codec));
  hook(window.HTMLVideoElement?.prototype, "getVideoPlaybackQuality", () => note("media.playbackQuality"));
  hook(window.Permissions?.prototype, "query", (_, a) => note("permissions.query", a[0]?.name));
  hook(window.Notification, "permission", () => note("permissions.notification"));
  hook(window.StorageManager?.prototype, "estimate", () => note("storage.estimate"));
  hook(window.StorageManager?.prototype, "persisted", () => note("storage.persisted"));
  for (const name of ["localStorage", "sessionStorage", "indexedDB"]) hook(window, name, () => note("storage." + name));
  hook(window, "webkitRequestFileSystem", () => note("storage.fileSystem"));
  hook(window.USB?.prototype, "getDevices", () => note("devices.usb"));
  hook(window.HID?.prototype, "getDevices", () => note("devices.hid"));
  hook(window.Serial?.prototype, "getPorts", () => note("devices.serial"));
  hook(window.Bluetooth?.prototype, "getAvailability", () => note("devices.bluetooth"));
  for (const name of ["Accelerometer", "LinearAccelerationSensor", "GravitySensor", "Gyroscope", "Magnetometer",
                      "AbsoluteOrientationSensor", "RelativeOrientationSensor", "AmbientLightSensor"])
    hook(window, name, () => note("sensors." + name));
  hook(window.GPU?.prototype, "requestAdapter", () => note("webgpu.adapter"));
  for (const name of ["info", "features", "limits", "isFallbackAdapter"])
    hook(window.GPUAdapter?.prototype, name, () => note("webgpu." + name));
  for (const name of ["getClientCapabilities", "isUserVerifyingPlatformAuthenticatorAvailable",
                      "isConditionalMediationAvailable"])
    hook(window.PublicKeyCredential, name, () => note("webauthn." + name));
  hook(window.Keyboard?.prototype, "getLayoutMap", () => note("keyboard.layout"));

  // Media queries (dark mode, the colors the screen shows, …) and CSS feature checks.
  hook(window, "matchMedia", (_, a) => note("css.matchMedia", a[0]));
  hook(window.CSS, "supports", (_, a) => note("css.supports", a.join(" ")));

  // Math functions whose last digits differ between systems. Only the rare ones: pages call sin, cos or
  // exp so often (animations, charts) that hooking them would slow the pages down.
  for (const name of ["acosh", "asinh", "atanh", "cosh", "sinh", "tanh", "expm1", "log1p"])
    hook(Math, name, () => note("math." + name));

  // Workers, where these hooks don't reach: at least who starts one, and from what.
  hook(window, "Worker", (_, a) => note("worker.start", a[0]));
  hook(window, "SharedWorker", (_, a) => note("worker.shared", a[0]));
  hook(window.ServiceWorkerContainer?.prototype, "register", (_, a) => note("worker.service", a[0]));

  // Bot checks: whether functions are still the browser's own (ours aren't), and marks automation tools
  // leave on the page.
  hook(Document.prototype, "createEvent", (_, a) => note("document.createEvent", a[0]));
  hook(Element.prototype, "getAttributeNames", (element) =>
    element === document.documentElement && note("document.attributeNames"));
  hook(Function.prototype, "toString", (fn) => note("function.toString", fn?.name));
})();
