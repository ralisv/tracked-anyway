// A script that fingerprints in every way hooks.js should notice.
const canvas = document.createElement("canvas");
canvas.getContext("2d").fillText("Cwm fjordbank glyphs vext quiz", 2, 15);
canvas.toDataURL();

const gl = document.createElement("canvas").getContext("webgl");
gl.getParameter(gl.getExtension("WEBGL_debug_renderer_info").UNMASKED_RENDERER_WEBGL);

new OfflineAudioContext(1, 5000, 44100);
document.fonts.check("12px Arial");
navigator.hardwareConcurrency;
