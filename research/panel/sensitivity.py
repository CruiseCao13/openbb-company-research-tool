"""Post-estimation diagnostics only. No reselection of models or thresholds."""

from .statistics import ranked, slopes, hac


def downside(x, predictions):
    if predictions.empty:
        return {"status": "no evaluation rows"}
    f = ranked(x, ["impact"])
    y = predictions.dropna(subset=["actual"]).copy()
    y["mse_diff"] = (y.base - y.actual) ** 2 - (y.plus - y.actual) ** 2
    per_date = y.groupby("day", as_index=False).mse_diff.mean()
    by_yr = y.groupby("year").mse_diff.mean()
    info = dict(
        observed_months=len(per_date),
        years_helped=int((by_yr > 0).sum()),
        years_scored=len(by_yr),
        equal_month_mean_reduction=float(per_date.mse_diff.mean()),
    )
    if len(per_date) >= 12:
        info.update(hac(per_date.day, per_date.mse_diff, 6))
    result = {"forecast_error": info}
    # The return comparison is available only for 2013–17. Requiring a full 80
    # days of coverage does not establish the separate upstream of the two feeds.
    current = f.seen_days.eq(80) & (f.day < "2017-12-01")
    biggest = f.sic2.value_counts().index[0]
    for label, subset in {
        "full_lookback_in_audit_period": f[current],
        "also_remove_flagged": f[current & ~f.bad1],
        "omit_largest_sic2_" + str(biggest): f[f.sic2 != biggest],
        "omit_2020_outcomes": f[(f.day.dt.to_period("M") + 1).dt.year != 2020],
    }.items():
        result[label] = slopes(subset, "impact", "loss", 1)[0]
    return result
