import pytest

from tracked_anyway.consent.dialog import find_dialogs

# Button texts and the kind rules.json should give them. Add tricky ones found in the pilot here.
KINDS = {
    "Přijmout vše": "accept",
    "Souhlasím": "accept",
    "Rozumím": "accept",
    "V pořádku": "accept",
    "Odmítnout vše": "reject",
    "Nesouhlasím": "reject",
    "Přijmout pouze nezbytné": "reject",
    "Pokračovat bez souhlasu": "reject",
    "Nepovolovat cookies": "reject",
    "Vše vypnout": "reject",
    "Zakázat vše": "reject",
    "PŘIJMOUT NEZBYTNÉ": "reject",
    "Pouze nezbytně nutné cookies": "reject",
    "Ne": "reject",
    "Nastavení": "settings",
    "Více možností": "settings",
    "Přizpůsobení": "settings",
    "Zobrazit předvolby": "settings",
    "Nechte mě vybrat": "settings",
    "Správa souhlasu": "settings",
    "Uložit nastavení": "save",
    "Potvrdit výběr": "save",
    "Přijmout vybrané": "save",
    "Povolit výběr": "save",
    "Zavřít": "close",
    "Předplatit": "pay",
    "Zdarma na 14 dní": "pay",
    "Souhlas": "accept",
    "Beru na vědomí": "accept",
    "Příjmout": "accept",
    "Povolení souborů cookie": "accept",
    "Ano": "accept",
    "Odebírat novinky": None,
    "Více informací": None,
    "Zobrazit podrobnosti": None,
    "Podrobnější hledání": None,
}


@pytest.fixture
def page(fake_web):
    return fake_web[0].new_page()


def test_sorts_buttons_by_their_text(page):
    buttons = "".join(f"<button>{text}</button>" for text in KINDS)
    page.set_content(f'<div style="position: fixed">Cookies {buttons}</div>')
    [dialog] = find_dialogs(page)["dialogs"]
    assert {b["text"]: b["kind"] for b in dialog["buttons"]} == KINDS


def test_finds_a_pinned_banner_but_not_footer_links_or_hidden_boxes(page):
    page.goto("http://banner.test/")
    found = find_dialogs(page)
    assert found["tcf"] is None
    [dialog] = found["dialogs"]
    buttons = {b["text"]: b for b in dialog["buttons"]}
    assert {text: b["kind"] for text, b in buttons.items()} == {
        "Přijmout vše": "accept",
        "Odmítnout vše": "reject",
        "Nastavení": "settings",
    }
    assert buttons["Přijmout vše"]["background"] == "rgb(0, 102, 204)"
    assert buttons["Odmítnout vše"]["background"] == "rgb(255, 255, 255)"


def test_finds_a_teaser_without_buttons(page):
    page.goto("http://teaser.test/")
    [dialog] = find_dialogs(page)["dialogs"]
    assert dialog["kinds"] == [] and dialog["clickable"]


def test_records_switches_shown_and_whether_they_start_on(page):
    page.goto("http://layers.test/")
    assert find_dialogs(page)["dialogs"][0]["switches"] == []
    page.get_by_role("button", name="Nastavení").click()
    [dialog] = find_dialogs(page)["dialogs"]
    assert dialog["switches"] == [
        {"label": "Nezbytné", "on": True, "disabled": True},
        {"label": "Měření návštěvnosti", "on": True, "disabled": False},
        {"label": "Personalizace", "on": False, "disabled": False},
        {"label": "Sociální sítě", "on": True, "disabled": False},
        {"label": "Cílená reklama", "on": False, "disabled": False},
    ]


def test_takes_a_full_page_consent_wall_as_the_dialog(page):
    page.goto("http://wall.test/")
    [dialog] = find_dialogs(page)["dialogs"]
    assert dialog["tag"] == "body" and dialog["kinds"] == ["accept", "pay", "settings"]


def test_takes_no_ordinary_page_as_a_wall(page):
    page.set_content(
        '<p>Ochrana soukromí</p><input type="submit" value="OK" /><button>Rádce s výběrem</button>'
        '<p style="margin-top: 3000px"><a href="#">Deny listy</a> <button>Odmítnout</button></p>'
    )
    assert find_dialogs(page)["dialogs"] == []


def test_looks_inside_shadow_roots_even_closed_ones(page):
    page.goto("http://shadow.test/")
    [dialog] = find_dialogs(page)["dialogs"]
    assert dialog["shadow"] and dialog["kinds"] == ["accept", "settings"]


def test_finds_dialogs_in_iframes_and_asks_the_tcf_api(page):
    page.goto("http://framed.test/")
    found = find_dialogs(page)
    [dialog] = found["dialogs"]
    assert dialog["frame"] == "http://cmp.test/" and dialog["kinds"] == ["accept", "reject"]
    assert dialog["box"]["x"] >= 100 and dialog["buttons"][0]["box"]["y"] >= 100
    assert found["tcf"]["cmpId"] == 7 and found["tcf"]["displayStatus"] == "visible"
