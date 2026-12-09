from tracked_anyway.visit import new_context

RENDERER = """() => {
  const gl = document.createElement("canvas").getContext("webgl");
  return gl.getParameter(gl.getExtension("WEBGL_debug_renderer_info").UNMASKED_RENDERER_WEBGL);
}"""


def test_browser_looks_normal(browser, tmp_path):
    """WebGL runs on the real GPU, and neither the user agent nor navigator.webdriver gives the robot away."""
    page = new_context(browser, tmp_path / "v.har.zip")[0].new_page()
    assert "SwiftShader" not in page.evaluate(RENDERER)
    assert "Headless" not in page.evaluate("navigator.userAgent")
    assert page.evaluate("navigator.webdriver") is False
