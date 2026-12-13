import pandas as pd

from tracked_anyway.features import category_groups, shoptet


def test_merges_small_categories_into_other():
    labels = pd.DataFrame(
        {
            "site": ["a.cz", "b.cz", "c.cz", "d.cz", "e.cz", "f.cz", "g.cz", "h.cz"],
            "category": ["eshop", "eshop", "eshop", "news_media", "finance", "unknown", "parked", "eshop"],
        }
    )
    found = category_groups(labels, ["a.cz", "b.cz", "c.cz", "d.cz", "e.cz", "f.cz", "g.cz", "new.cz"], min_sites=2)
    assert found.index.tolist() == ["a.cz", "b.cz", "c.cz", "d.cz", "e.cz", "f.cz", "g.cz", "new.cz"]
    assert found.tolist()[:5] == ["eshop", "eshop", "eshop", "other", "other"]
    assert found.iloc[5:].isna().all()  # unknown, parked and not labelled
    # only the given sites count: h.cz would make eshop big enough
    assert category_groups(labels, ["a.cz", "d.cz"], min_sites=2).tolist() == ["other", "other"]
    assert category_groups(labels, iter(["a.cz", "b.cz"]), min_sites=2).tolist() == ["eshop", "eshop"]  # any iterable
    assert category_groups(labels, [], min_sites=2).empty


def test_flags_sites_that_load_from_shoptet():
    requests = pd.DataFrame(
        [
            ("shop.cz", "https://shop.cz/"),
            ("shop.cz", "https://cdn.myshoptet.com/usr/shop.cz/user/documents/style.css?v=1"),
            ("pic.cz", "https://cdn.myshoptet.com/usr/www.other.cz/user/shop/orig/1.jpg?6a"),  # a picture
            ("news.cz", "https://news.cz/"),
            ("news.cz", "https://evil.cz/?u=https://cdn.myshoptet.com/"),  # only named in the URL
            ("news.cz", "https://cdn.myshoptet.com.evil.cz/a.js"),  # a different host
            ("news.cz", "data:image/png;base64,AAAA"),
            ("news.cz", "blob:https://cdn.myshoptet.com/1"),  # no host
            ("news.cz", None),
            ("port.cz", "https://CDN.MyShoptet.com:443/a.css"),  # any case, any port
        ],
        columns=["site", "url"],
    )
    assert shoptet(requests).to_dict() == {"news.cz": False, "pic.cz": False, "port.cz": True, "shop.cz": True}
