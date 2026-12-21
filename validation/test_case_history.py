import pandas as pd
from research.panel.case_history import candidates


def test_exclude_after_cutoff_duplicated_rows_and_known_symbol_conflict():
    feed = pd.DataFrame(
        dict(
            day=[1, 2, 2, 3, 4, 5, 6],
            ticker=["X"] * 6 + ["Y"],
            close=[5.0, 4.0, 4.0, -1.0, float("inf"), 7.0, 10.0],
            volume=[10] * 7,
        )
    )
    dates = [1, 2, 3, 4, 6]
    assert candidates(feed, "X", dates).day.tolist() == [1]
    assert candidates(feed, "X", dates, True).empty
