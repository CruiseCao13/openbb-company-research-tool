"""Exploratory rolling forecasts only, no orders and no tradable P&L."""
import numpy as np
import pandas as pd


def folds(path):
    # At end t observe momentum. Predict t+1 close to t+2 close.
    # When predicting at t, labels are available only through origin t-2.
    if not path.index.is_monotonic_increasing or not path.index.is_unique:
        raise ValueError("invalid time index")
    data = pd.DataFrame({"signal": path.pct_change(126, fill_method=None),
                         "target": path.pct_change(fill_method=None).shift(-2)})
    data = data.iloc[126:-2]
    if not np.isfinite(data.to_numpy()).all():
        raise ValueError("missing observation")
    for i in range(505, len(data)):
        yield data.iloc[i-505:i-1], data.iloc[i]


def probe(path):
    from statsmodels.regression.linear_model import OLS
    from scipy.stats import beta
    rows = []
    for train, test in folds(path):
        x = np.column_stack([np.ones(len(train)), train.signal])
        model = OLS(train.target.to_numpy(), x).fit()
        pred = model.params @ [1, test.signal]
        rows.append((test.name, test.target, pred, train.target.mean()))
    if len(rows) < 30:
        raise ValueError("insufficient forecast origins")
    df = pd.DataFrame(rows, columns=["origin", "actual", "pred", "baseline"])
    delta = (df.actual-df.pred)**2 - (df.actual-df.baseline)**2
    fit = OLS(delta, np.ones((len(df), 1))).fit(cov_type="HAC", cov_kwds={"maxlags": 5})
    wins = int((delta < 0).sum())
    return dict(origins=len(df), first=str(df.origin.min().date()), last=str(df.origin.max().date()),
                excess_mse=float(delta.mean()), hac95=fit.conf_int().iloc[0].tolist(),
                iid_beta11_win_mean=float(beta.mean(1+wins, 1+len(df)-wins)))
