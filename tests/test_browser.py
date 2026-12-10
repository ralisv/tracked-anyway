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


PLAYWRIGHT = "Object.getOwnPropertyNames(window).filter((name) => /playwright|fpReport/.test(name))"


def test_pages_cannot_see_playwright(fake_web):
    """Neither a page nor its cross-site frame finds Playwright's binding on window. That reports still
    arrive is checked by test_visit_records_fingerprinting_by_script."""
    page = fake_web[0].new_page()
    page.goto("http://framed.test/")
    assert [frame.evaluate(PLAYWRIGHT) for frame in page.frames] == [[], []]
