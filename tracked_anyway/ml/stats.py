from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy.stats import false_discovery_control
from sklearn.linear_model import LogisticRegressionCV
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedGroupKFold, cross_val_predict
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from tracked_anyway import analysis, cookies, features, outcomes, parties

SITUATIONS = {"done": "rejected", "no dialog": "no dialog", "stuck": "no way to reject"}
FIRST_SCREEN = [("choice", "=", "reject"), ("order", "=", 0), ("screen", "in", ["before", "step-0"])]


@dataclass(frozen=True)
class Design:
    """What a model is fit on: x, the outcome y, the columns held fixed, and the groups errors cluster by."""

    x: pd.DataFrame
    y: np.ndarray
    fixed: pd.DataFrame
    groups: np.ndarray


def sites(crawl: Path) -> pd.DataFrame:
    """One row per site whose reject branch is usable: situation, group, whether the reload after the choice passed
    a tracking ID to a third party (outcomes.uses), and the column group "found"."""
    tables = crawl / "tables"
    visits = pd.read_parquet(tables / "visits.parquet")
    branches = pd.read_parquet(tables / "branches.parquet")
    chosen = (
        analysis.usable(branches, visits) & branches["choice"].eq("reject") & branches["result"].isin(list(SITUATIONS))
    )
    reject = branches.loc[chosen].set_index("site").sort_index()
    names = pd.Index(reject.index)

    lists = parties.load()
    requests = pd.read_parquet(
        tables / "requests.parquet", columns=["site", "choice", "phase", "url", "type", "cookies"]
    )
    posts = pd.read_parquet(tables / "posts.parquet", columns=["site", "choice", "phase", "url", "body"])
    jar = cookies.label(pd.read_parquet(tables / "cookies.parquet"), visits, lists)
    used = outcomes.uses(jar, requests, posts, visits, lists)
    tracked = names.isin(used.loc[used["choice"].eq("reject") & used["phase"].eq("after"), "site"].unique().tolist())

    shoptet = features.shoptet(requests)
    on_shoptet = {site for site, shop in shoptet.items() if shop}
    groups = [
        owner if owner != parties.domain(site) else "Shoptet" if site in on_shoptet else site
        for site, owner in zip(names, (parties.owner(site, lists) for site in names), strict=True)
    ]

    buttons = pd.read_parquet(tables / "buttons.parquet", columns=["site", "screen", "kind"], filters=FIRST_SCREEN)
    buttons = buttons.loc[buttons["screen"].eq(buttons.groupby("site")["screen"].transform("min"))]
    dialogs = pd.read_parquet(tables / "dialogs.parquet", columns=["site"], filters=FIRST_SCREEN)
    found = pd.DataFrame(
        {
            "dialog": names.isin(dialogs["site"].to_list()),
            "reject button": names.isin(buttons.loc[buttons["kind"].eq("reject"), "site"].to_list()),
            "settings button": names.isin(buttons.loc[buttons["kind"].eq("settings"), "site"].to_list()),
        },
        index=names,
    )

    situation = reject["result"].map(lambda result: SITUATIONS[result])
    rows = pd.DataFrame({("situation", ""): situation, ("group", ""): groups, ("tracked", ""): tracked}, index=names)
    return pd.concat([rows, pd.concat({"found": found}, axis=1)], axis=1)


def encode(answers: pd.DataFrame, min_sites: int = 20) -> pd.DataFrame:
    """Answers as 0/1 columns against each question's commonest option; rare options lumped, thin columns dropped."""
    choices = answers.columns[answers.dtypes != bool]
    encoder = OneHotEncoder(
        min_frequency=min_sites,
        drop=[answers[c].mode()[0] for c in choices],
        sparse_output=False,
        feature_name_combiner=lambda column, option: (  # pyright: ignore[reportArgumentType]  (sklearn says str only)
            f"{column}: {'rare' if option == 'infrequent_sklearn' else option}"
        ),
    ).set_output(transform="pandas")
    x = pd.concat([answers.drop(columns=choices).astype(float), encoder.fit_transform(answers[choices])], axis=1)
    return x.loc[:, x.sum().between(min_sites, len(x) - min_sites)]


def predict(design: Design, seeds: int = 3) -> np.ndarray:
    """Out-of-fold probabilities of a regularized logistic regression on x and fixed, groups kept within folds."""
    # sklearn 1.10's coming defaults; its types still say str
    regression = LogisticRegressionCV(l1_ratios=(0,), scoring="roc_auc", max_iter=5000, use_legacy_attributes=False)  # pyright: ignore[reportArgumentType]
    model = make_pipeline(StandardScaler(), regression)
    features = pd.concat([design.x, design.fixed], axis=1).to_numpy()
    folds = [StratifiedGroupKFold(5, shuffle=True, random_state=seed) for seed in range(seeds)]
    probabilities = [
        cross_val_predict(model, features, design.y, groups=design.groups, cv=f, method="predict_proba", n_jobs=-1)
        for f in folds
    ]
    return np.mean([np.asarray(p)[:, 1] for p in probabilities], axis=0)


def auc(y: np.ndarray, p: np.ndarray, groups: np.ndarray, resamples: int = 1000) -> tuple[float, float, float]:
    """ROC-AUC and its 95% interval from resampling whole groups."""
    members = list(pd.Series(groups).groupby(groups, sort=False).indices.values())
    rng = np.random.default_rng(0)
    scores = []

    for _ in range(resamples):
        rows = np.concatenate([members[g] for g in rng.integers(len(members), size=len(members))])
        scores.append(roc_auc_score(y[rows], p[rows]))

    low, high = np.percentile(scores, [2.5, 97.5])
    return float(roc_auc_score(y, p)), float(low), float(high)


def odds(design: Design) -> pd.DataFrame:
    """Joint odds ratios of x's columns with fixed held fixed, errors clustered by group, p-values also corrected by
    Benjamini-Hochberg (q); 1 and p = 1 if inestimable."""
    x, fixed = design.x, design.fixed
    varies = x.columns[x.nunique() > 1]
    exog = sm.add_constant(pd.concat([x[varies], fixed.loc[:, fixed.nunique() > 1]], axis=1).astype(float))

    try:
        fit = sm.Logit(design.y, exog).fit(
            disp=0, method="bfgs", maxiter=3000, cov_type="cluster", cov_kwds={"groups": design.groups}
        )
    except np.linalg.LinAlgError:
        return pd.DataFrame(1.0, index=x.columns, columns=["odds ratio", "low", "high", "p", "q"])

    ci = np.exp(fit.conf_int().loc[varies])
    table = pd.DataFrame(
        {"odds ratio": np.exp(fit.params[varies]), "low": ci[0], "high": ci[1], "p": fit.pvalues[varies]}
    )
    table = table.reindex(x.columns).fillna({"odds ratio": 1.0, "low": 1.0, "high": 1.0, "p": 1.0})
    return table.assign(q=false_discovery_control(table["p"]))
