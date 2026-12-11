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
