// A script that fingerprints in every way hooks.js should notice.
const canvas = document.createElement("canvas");
canvas.getContext("2d").fillText("Cwm fjordbank glyphs vext quiz", 2, 15);
canvas.toDataURL();

const gl = document.createElement("canvas").getContext("webgl");
gl.getParameter(gl.getExtension("WEBGL_debug_renderer_info").UNMASKED_RENDERER_WEBGL);

new OfflineAudioContext(1, 5000, 44100);
document.fonts.check("12px Arial");
navigator.hardwareConcurrency;
document.createElement("video").canPlayType("video/mp4");
MediaSource.isTypeSupported("video/webm");
navigator.permissions.query({ name: "notifications" });
navigator.storage?.estimate(); // only on https
matchMedia("(color-gamut: p3)");
screen.availLeft;
navigator.vendor;
const audio = new AudioContext();
audio.baseLatency;
audio.sampleRate;
navigator.userAgent;
navigator.javaEnabled();
navigator.userAgentData.brands;
devicePixelRatio;
screen.orientation;
history.length;
performance.memory;
new Date().getTimezoneOffset();
new Intl.NumberFormat().resolvedOptions();
navigator.mediaCapabilities.decodingInfo({ type: "file", video: { contentType: "video/webm" } }).catch(() => {});
Notification.permission;
navigator.storage?.persisted();
navigator.usb?.getDevices().catch(() => {});
RTCRtpSender.getCapabilities("video");
CSS.supports("display", "grid");
Math.sinh(1);
canvas.getContext("2d").isPointInPath(1, 1);
gl.getParameter(gl.VERSION);
const span = document.createElement("span");
span.style.fontFamily = "Arial";
document.documentElement.append(span);
span.offsetWidth;
new AudioBuffer({ length: 1, sampleRate: 44100 }).copyFromChannel(new Float32Array(1), 0);
new FontFace("Arial", "local(Arial)");
document.createRange().getClientRects();
document.createElementNS("http://www.w3.org/2000/svg", "text").getComputedTextLength();
navigator.connection.rtt;
navigator.userAgentData.toJSON();
visualViewport.scale;
localStorage.length;
new Worker(URL.createObjectURL(new Blob([""])));
try { document.createEvent("TouchEvent"); } catch {}
document.documentElement.getAttributeNames();
Function.prototype.toString.call(HTMLCanvasElement.prototype.toDataURL);
VideoDecoder.isConfigSupported({ codec: "vp8" }).catch(() => {});
PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable().catch(() => {});
navigator.requestMediaKeySystemAccess("org.w3.clearkey", [{}]).catch(() => {});
// Measured in a new frame's first page, before the frame loads, as FingerprintJS does.
const frame = document.createElement("iframe");
frame.srcdoc = "<!doctype html>";
document.documentElement.append(frame);
frame.contentDocument.documentElement.getClientRects();
