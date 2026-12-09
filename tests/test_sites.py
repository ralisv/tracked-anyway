from tracked_anyway.sites import cz_sites

ROWS = [
    ("1", "google.com"),
    ("2", "seznam.cz"),
    ("3", "cz.example.com"),
    ("9", "idnes.cz"),
    ("10", "novinky.cz"),
    ("11", "example.cz.com"),
]


def test_keeps_only_cz_domains_with_both_ranks():
    assert cz_sites(ROWS) == [(1, 2, "seznam.cz"), (2, 9, "idnes.cz"), (3, 10, "novinky.cz")]


def test_keeps_the_top_n():
    assert cz_sites(ROWS, n=2) == [(1, 2, "seznam.cz"), (2, 9, "idnes.cz")]


def test_orders_by_rank_as_a_number_not_by_file_order():
    assert cz_sites(reversed(ROWS), n=2) == [(1, 2, "seznam.cz"), (2, 9, "idnes.cz")]
