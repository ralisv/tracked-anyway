import pandas as pd

from tracked_anyway.ml.stats import encode


def test_encode_lumps_rare_options_and_drops_thin_columns():
    answers = pd.DataFrame(
        {
            "video": [True, False, True, False, True, False],
            "always": [True] * 6,
            "kind": ["shop", "shop", "shop", "news", "news", "blog"],
        }
    )
    x = encode(answers, min_sites=2)
    assert list(x.columns) == ["video", "kind: news"]  # "shop" is the baseline; "blog" alone is too rare
    assert x["kind: news"].tolist() == [0, 0, 0, 1, 1, 0]
