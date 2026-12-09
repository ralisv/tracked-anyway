import pytest

from tracked_anyway.consent.click import click_through


@pytest.fixture
def page(fake_web):
    return fake_web[0].new_page()


def clicked(log):
    return [step["clicked"]["text"] for step in log["steps"] if step["clicked"]]


def cookies(page):
    return {c["name"]: c["value"] for c in page.context.cookies()}


def test_rejects_through_the_settings_screen(page):
    page.goto("http://layers.test/")
    log, shots = click_through(page, "reject")
    assert log["result"] == "done" and clicked(log) == ["Nastavení", "Odmítnout vše"]
    assert log["steps"][-1]["consent"]["dialogs"] == []
    assert cookies(page)["consent"] == "reject"
    assert len(shots) == len(log["steps"]) == 3


def test_accepts_on_the_first_screen(page):
    page.goto("http://layers.test/")
    log, _ = click_through(page, "accept")
    assert log["result"] == "done" and clicked(log) == ["Přijmout vše"]
    assert cookies(page)["consent"] == "accept"


def test_follows_a_teaser_to_a_separate_consent_page(page):
    page.goto("http://teaser.test/")
    log, _ = click_through(page, "reject")
    assert log["result"] == "done" and clicked(log) == [None, "Podrobné nastavení", "Odmítnout vše"]
    assert log["steps"][-1]["url"] == "http://teaser.test/podrobne.html"


def test_clicks_inside_iframes(page):
    page.goto("http://framed.test/")
    log, _ = click_through(page, "reject")
    assert log["result"] == "done" and log["steps"][0]["clicked"]["frame"] == "http://cmp.test/"


def test_rejects_by_saving_with_every_switch_off(page):
    page.set_content(
        '<div style="position: fixed">Cookies'
        '<label><input type="checkbox" checked disabled /> Nezbytné</label>'
        '<label><input type="checkbox" checked /> Měření</label>'
        '<label><input type="checkbox" /> Reklama</label>'
        "<button onclick=\"saved = [...document.querySelectorAll('input')].map((i) => i.checked); "
        'this.parentNode.remove()">Přijmout vybrané</button>'
        "<button>Přijmout vše</button></div>"
    )
    log, _ = click_through(page, "reject")
    assert log["result"] == "done" and clicked(log) == ["Přijmout vybrané"]
    assert log["steps"][0]["clicked"]["switched_off"] == 1
    assert page.evaluate("saved") == [True, False, False]


def test_answers_every_dialog_the_top_one_first(page):
    remove = 'onclick="this.parentNode.remove()"'
    page.set_content(
        f'<div style="position: fixed; bottom: 0">Cookies <button {remove}>Souhlasím</button></div>'
        f'<div style="position: fixed; inset: 0; z-index: 10">Souhlas s cookies <button {remove}>Souhlasím</button></div>'
    )
    log, _ = click_through(page, "accept")
    assert log["result"] == "done" and [s["clicked"]["dialog"] for s in log["steps"] if s["clicked"]] == [1, 0]


def test_clicks_from_a_script_what_another_popup_covers(page):
    page.set_content(
        '<div style="position: fixed; bottom: 0">Cookies '
        '<button onclick="this.parentNode.remove()">Odmítnout vše</button></div>'
        '<div style="position: fixed; inset: 0; z-index: 10">Odebírejte novinky</div>'
    )
    log, _ = click_through(page, "reject")
    assert log["result"] == "done" and log["steps"][0]["clicked"]["by_script"]


def test_gets_stuck_without_a_way_to_reject(page):
    page.set_content(
        '<div style="position: fixed">Cookies <button>Rozumím</button><button>Potvrdit a pokračovat</button></div>'
    )
    log, _ = click_through(page, "reject")
    assert log["result"] == "stuck" and clicked(log) == []


def test_is_not_done_while_a_dialog_still_offers_the_choice(page):
    page.set_content('<div style="position: fixed">Cookies <button>Nesouhlasit</button></div>')
    log, _ = click_through(page, "reject")
    assert log["result"] == "stuck" and clicked(log) == ["Nesouhlasit"]


def test_reports_a_page_without_a_dialog(page):
    page.goto("http://site.test/")
    log, _ = click_through(page, "reject")
    assert log["result"] == "no dialog" and len(log["steps"]) == 1
