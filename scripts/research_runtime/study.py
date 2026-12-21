"""Secondary chronological comparisons for the locked 2015–19 origins."""
import numpy as np
import pandas as pd
from scipy.stats import beta
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
import statsmodels.api as sm
from statsmodels.stats.multitest import multipletests

EXTRA = ("illiquidity", "gap", "activity", "manager_change")


def split(data, year):
    cutoff = f"{year}-01-01"
    train = data[(data.day < cutoff) & (data.end < cutoff)]
    test = data[data.day.str.startswith(str(year) + "-")]
    if train.loss.nunique() != 2 or test.empty:
        raise ValueError("insufficient annual cohort")
    return train, test


def fit(root, out):
    data = pd.read_parquet(root / "score/scored.parquet")
    if not np.isfinite(data[["volatility", *EXTRA]]).all().all() or (data.day >= data.end).any():
        raise ValueError("invalid common sample or horizon")
    parts, folds = [], {}
    for year in range(2017, 2020):
        train, test = split(data, year)
        result = test[["cik", "day", "loss"]].copy()
        for feature in ("base", *EXTRA):
            x = ["volatility"] if feature == "base" else ["volatility", feature]
            model = make_pipeline(StandardScaler(), LogisticRegression())
            model.fit(train[x], train.loss)
            result[feature] = model.predict_proba(test[x])[:, 1]
        parts.append(result)
        folds[year] = dict(train=len(train), last_maturity=train.end.max(), test=len(test),
                           first_origin=test.day.min(), losses=int(test.loss.sum()))
    pred = pd.concat(parts).sort_values(["day", "cik"])
    pred.to_parquet(out / "probabilities.parquet", index=False)
    models = {}
    for key in EXTRA:
        gain = (pred.loss - pred.base)**2 - (pred.loss - pred[key])**2
        by_date = gain.groupby(pred.day).mean()
        res = sm.OLS(by_date.values, np.ones(len(by_date))).fit(
            cov_type="HAC", cov_kwds={"maxlags": 1, "use_correction": True}, use_t=True)
        if not np.isfinite(res.pvalues).all():
            raise ValueError("degenerate date clusters")
        models[key] = dict(brier=brier_score_loss(pred.loss, pred[key]), gain=gain.mean(),
                           date_gain=res.params[0], hac95=res.conf_int()[0].tolist(), p=res.pvalues[0])
    for key, adj in zip(EXTRA, multipletests([models[k]["p"] for k in EXTRA], method="holm")[1]):
        models[key]["holm"] = adj
    a, b = data.loss.sum() + 1, len(data) - data.loss.sum() + 1
    calibration = data.groupby("frequency").loss.agg(["size", "mean"]).reset_index()
    return dict(folds=folds, n=len(pred), dates=pred.day.nunique(), firms=pred.cik.nunique(),
                base_brier=brier_score_loss(pred.loss, pred.base), additions=models,
                loss_count=int(a-1), posterior_mean=a/(a+b), naive_beta95=beta.interval(.95, a, b),
                scenario_bins=calibration.to_dict("records"), status="exploratory", action="NO_ACTION")
