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
matchMedia("(prefers-color-scheme: dark)"); // ordinary, not counted
screen.availLeft;
navigator.vendor;
new AudioContext().baseLatency;
