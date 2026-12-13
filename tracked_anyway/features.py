"""Site features: each site's category and whether it is a Shoptet shop.

Categories come from categories.csv next to this file: Claude labelled each site from the text of its front
page. The file has one row per site with site, category and confidence (high, medium, low); read it with
pd.read_csv(CATEGORIES). "unknown" (no usable page) and "parked" (no real site) give no category.
"""

from collections.abc import Iterable
from pathlib import Path

import pandas as pd

CATEGORIES = Path(__file__).with_name("categories.csv")
NO_CATEGORY = ["unknown", "parked"]
SHOPTET = "cdn.myshoptet.com"  # the host Shoptet shops load their scripts and styles from


def category_groups(categories: pd.DataFrame, sites: Iterable[str], min_sites: int = 40) -> pd.Series:
    """Each given site's category for a chart, indexed by site in the order given: categories with fewer than
    min_sites of these sites become "other", and sites without a category (unknown, parked or not labelled) get
    NA. categories is categories.csv; give each site once, as a site given twice counts twice."""
    known = categories.loc[~categories["category"].isin(NO_CATEGORY)].set_index("site")["category"]
    groups = known.reindex(pd.Index(sites, name="site"))
    return groups.mask(groups.map(groups.value_counts()) < min_sites, "other")


def shoptet(requests: pd.DataFrame) -> pd.Series:
    """Whether each site in requests (columns site and url) loaded a script or stylesheet from the host SHOPTET
    (in any case, on any port), indexed by site, sorted. Images don't count: other sites show pictures stored
    on a Shoptet shop."""
    hosts = requests["url"].str.extract(r"^\w+://([^/?#:]+)", expand=False).str.lower()
    code = requests["url"].str.contains(r"\.(?:js|css)(?:[?#]|$)", case=False, na=False)
    return ((hosts == SHOPTET) & code).groupby(requests["site"]).any()
