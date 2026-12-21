"""Retrospective diagnostics only. No data loading, ledger generation or trading."""

import warnings

import numpy as np
import pandas as pd
from statsmodels.genmod.families import Binomial
from statsmodels.genmod.generalized_linear_model import GLM
from statsmodels.regression.linear_model import OLS
from statsmodels.tools.sm_exceptions import PerfectSeparationWarning

from ..panel import risk, statistics as frozen
from ..panel.integrity.choices import BUDGET, CAP


_KEYS = ["security_id", "cik", "sic2", "day", "features_known_at"]
_VALUATION_KEYS = ["security_id", "day", "cik", "accession"]
_ESTIMATES = ["fcff_per_share", "price", "available_from", "status"]
_LEDGER = [
    "date", "name", "history_end", "ex_ante_vol", "gross", "turnover", "fee",
    "net", "RF", "label_known_at",
]
_MEANING = {
    "H1": "Log change in median dollar activity, 20 vs prior 60 sessions on declines. Sentiment unobserved.",
    "H2": "One manager's disclosed consecutive quarterly share change. Flows unobserved.",
    "H3": "Mean ranks of FCF/assets, (CFO - net income)/assets and negative liabilities/assets.",
    "H4": "FCFF DCF scenario equity value per share / same-basis price minus one. Book ratios excluded.",
    "H5": "20-session median absolute return per dollar volume. Downside only, no execution-cost inference.",
}


def contracts():
    """Required columns per independent slot. Dates use the same market clock."""
    result = {}
    for key, (signal, label, horizon) in frozen.SPECS.items():
        downside = key == "H5"
        if key == "H4":
            signal = "fcff_gap"
        inputs = ["accession", *_ESTIMATES] if key == "H4" else [signal]
        result[key] = dict(
            required=_KEYS + frozen.CONTROLS + inputs + [label, label + "_known_at"],
            signal=signal,
            interpretation=_MEANING[key],
            horizon_months=horizon,
            target=label,
            units="negative worst daily return" if downside else "market-relative return",
            role="risk_only" if downside else "return_proxy",
            null="mean within-industry rank slope <= 0",
            baseline=[*frozen.CONTROLS, "sic2"],
            enhanced=[*frozen.CONTROLS, "sic2", signal],
            event=f"loss > {BUDGET / CAP:g}" if downside else "excess > round-trip assumption",
        )
    result["H6"] = dict(
        required=_LEDGER.copy(),
        role="industry_portfolios_only",
        signal="inverse trailing volatility vs equal weights",
        horizon_months=1,
        target="matched monthly certainty-equivalent gap after fees and RF",
        null="mean minus 1.5 times sample variance improves by <= 0",
        primary="vol",
        secondary="gross",
    )
    return result


def _select(data, columns):
    if data is None:
        raise ValueError("no input supplied")
    if not isinstance(data, pd.DataFrame) or not data.columns.is_unique:
        raise ValueError("expected a DataFrame with unique columns")
    missing = sorted(set(columns) - set(data.columns))
    if missing:
        raise ValueError("missing " + ", ".join(missing))
    return data.loc[:, columns].reset_index(drop=True).copy()


def _dates(series):
    if pd.api.types.is_numeric_dtype(series):
        raise ValueError("calendar dates required")
    values = pd.to_datetime(series, errors="raise")
    if values.dt.tz is not None:
        raise ValueError("convert to market-local calendar dates first")
    return values.dt.normalize()


def attach_valuations(panel, estimates):
    """Left join estimates on exact security, issuer, session and filing.

    Keep unresolved origins. Ambiguous and incomplete evidence keys cannot
    contribute a value. Input frames must agree on identifier types and units.
    """
    if set(panel.columns).intersection(_ESTIMATES):
        raise ValueError("rename overlapping panel columns before attaching estimates")
    left = panel.copy()
    right = _select(estimates, _VALUATION_KEYS + _ESTIMATES)
    left["day"] = _dates(left.day)
    right["day"] = _dates(right.day)
    right = right.dropna(subset=_VALUATION_KEYS)
    right = right[~right.duplicated(_VALUATION_KEYS, keep=False)]
    return left.merge(right, how="left", on=_VALUATION_KEYS, validate="many_to_one")


def _issuer_frame(data, spec, end):
    signal, label, h = spec["signal"], spec["target"], spec["horizon_months"]
    x = _select(data, spec["required"])
    x["day"] = _dates(x.day)
    if x.day.isna().any():
        raise ValueError("undated origin")
    x = x.loc[x.day.between("2010-01-01", end)].copy()
    if x.empty:
        raise ValueError("no eligible dates")
    month = x.day.dt.to_period("M")
    if (
        x[["security_id", "cik"]].isna().any().any()
        or x.duplicated(["day", "security_id"]).any()
        or x.duplicated(["day", "cik"]).any()
        or x.day.groupby(month).nunique().max() > 1
    ):
        raise ValueError("require one origin per month and one observation per issuer and issue")
    # Data eligibility must not depend on whether the subsequent return exists.
    x["ready"] = _dates(x.features_known_at)
    x["completed"] = _dates(x[label + "_known_at"])
    prior = x.ready.le(x.day)
    if signal == "fcff_gap":
        available = _dates(x.available_from)
        value = pd.to_numeric(x.fcff_per_share, errors="coerce").astype(float)
        price = pd.to_numeric(x.price, errors="coerce").astype(float)
        usable = (
            x.status.isin(["both", "fcff_only"])
            & x.accession.notna()
            & available.le(x.day)
            & np.isfinite(value)
            & np.isfinite(price)
            & price.gt(0)
        )
        x[signal] = value.where(usable) / price.where(usable) - 1
    mature = (
        (x.completed.dt.to_period("M") >= month + h)
        & (month + h).dt.to_timestamp("M").le(end)
        & x.completed.le(end)
    )
    x[label] = x[label].where(mature)
    for col in [*frozen.CONTROLS, signal, label]:
        x[col] = pd.to_numeric(x[col], errors="raise").astype(float)
        if np.isinf(x[col]).any():
            raise ValueError("nonfinite input in " + col)
    # No independent price audit is inferred from feature or label dates.
    x["seen_days"] = np.nan
    frame = frozen.ranked(x.loc[prior], [signal])
    if frame.empty:
        raise ValueError("no eligible 30-issuer origin with available predictors")
    coverage = dict(
        input_rows=len(x),
        unavailable_predictors=int((~prior).sum()),
        ranked_rows=len(frame),
        unknown_or_incomplete_outcomes=int(frame[label].isna().sum()),
    )
    if signal == "fcff_gap":
        coverage["unusable_valuations"] = int((~usable).sum())
    return frame, coverage


def _conditional(x, y, z, model):
    if len(y) <= x.shape[1] or np.linalg.matrix_rank(x) != x.shape[1]:
        raise ValueError("underidentified design")
    with warnings.catch_warnings(), np.errstate(over="raise", invalid="raise"):
        warnings.simplefilter("error", PerfectSeparationWarning)
        if model == "linear":
            fit = OLS(y, x).fit()
        else:
            if np.unique(y).size != 2:
                raise ValueError("single training class")
            fit = GLM(y, x, family=Binomial()).fit()
            if not fit.converged:
                raise ValueError("logistic fit did not converge")
        pred = fit.predict(z)
    if not np.isfinite(pred).all():
        raise ValueError("nonfinite forecast")
    return pred


def _uncertainty(series, lag):
    result = dict(months=len(series), mean=float(series.mean()))
    if len(series) >= 12:
        result.update(frozen.hac(series.index, series.to_numpy(), lag))
    return result


def _forecast(frame, spec, model, start, end, round_trip):
    signal, label = spec["signal"], spec["target"]
    downside = spec["role"] == "risk_only"
    hurdle = BUDGET / CAP if downside else round_trip
    outcome = frame[label]
    if model == "logistic":
        outcome = outcome.gt(hurdle).astype(float).where(outcome.notna())
    frame = frame.assign(response=outcome)
    years = {}
    pairs = []
    for year in range(start, end.year + 1):
        boundary = pd.Timestamp(year, 1, 1)
        train = frame.loc[
            frame.day.lt(boundary) & frame.completed.lt(boundary) & frame.response.notna()
        ]
        test = frame[frame.day.dt.year == year]
        record = years[str(year)] = dict(training=len(train), eligible=len(test))
        if train.day.nunique() < 6 or test.empty:
            record.update(blocked="need six completed training origins and test rows")
            continue
        record.update(last_completion=str(train.completed.max().date()))
        a, b = frozen.design(train, test, frozen.CONTROLS + [signal])
        # Centered sector columns sum to zero. Drop one redundant column.
        a, b = np.delete(a, 1, axis=1), np.delete(b, 1, axis=1)
        y = train.response.to_numpy()
        pred = test[["day", "sic2", "response", label]].copy()
        try:
            pred["base"] = _conditional(a[:, :-1], y, b[:, :-1], model)
            pred["plus"] = _conditional(a, y, b, model)
        except (ValueError, FloatingPointError, np.linalg.LinAlgError, PerfectSeparationWarning) as exc:
            record.update(blocked=str(exc))
            continue
        scored = pred.dropna(subset=["response"]).copy()
        record.update(attempted=len(pred), scored=len(scored))
        if scored.empty:
            continue
        scored["before"] = (scored.base - scored.response) ** 2
        scored["after"] = (scored.plus - scored.response) ** 2
        scored["delta"] = scored.before - scored.after
        record.update(mean_error_reduction=float(scored.delta.mean()))
        pairs.append(scored)
    result = dict(years=years, scored=0, score="Brier" if model == "logistic" else "MSE")
    if not pairs:
        return result
    p = pd.concat(pairs)
    lag = 12 if spec["horizon_months"] == 12 else 6
    monthly = p.groupby("day").delta.mean()
    sector = p.groupby(["day", "sic2"]).delta.mean().groupby(level=0).mean()
    result.update(
        scored=len(p),
        baseline=float(p.before.mean()),
        enhanced=float(p.after.mean()),
        gain=float(1 - p.after.sum() / p.before.sum()) if p.before.sum() else None,
        monthly_error_reduction=_uncertainty(monthly, lag),
        equal_industry_monthly_reduction=_uncertainty(sector, lag),
        mean_prediction_change=float((p.plus - p.base).mean()),
        event_frequency=float((p[label] > hurdle).mean()),
        mean_observed=float(p[label].mean()),
    )
    if model == "logistic":
        from sklearn.calibration import calibration_curve

        reliability = {}
        for name in ("base", "plus"):
            observed, predicted = calibration_curve(
                p.response.astype(int), p[name], n_bins=5, strategy="uniform", pos_label=1
            )
            reliability[name] = dict(observed=observed.tolist(), predicted=predicted.tolist())
        result["reliability_nonempty_bins"] = reliability
        result.update(mean_probability=float(p.plus.mean()), calibrated=False)
    if not downside:
        result.update(mean_excess_less_assumed_cost=float(p[label].mean() - round_trip))
    return result


def _matched(data, start, end):
    """Read already-net paired ledger series. Never rescale using realized volatility."""
    x = _select(data, _LEDGER)
    x["date"] = _dates(x.date)
    if x.date.isna().any():
        raise ValueError("undated ledger rows")
    dates = pd.date_range(pd.Timestamp(start, 1, 1), end, freq="ME")
    x = x[x.date.between(pd.Timestamp(start, 1, 1), end)].copy()
    names = ["vol_inverse", "vol_equal", "gross_inverse", "gross_equal"]
    x = x[x.name.isin(names)]
    if x.duplicated(["date", "name"]).any() or not len(dates):
        raise ValueError("duplicate ledger rows or no evaluation months")
    history = _dates(x.history_end)
    completed = _dates(x.label_known_at)
    if not (
        history.eq(x.date - pd.offsets.MonthEnd(1))
        & completed.ge(x.date) & completed.le(end)
    ).all():
        raise ValueError("late risk inputs or unobserved outcomes")
    for col in ("net", "RF", "fee", "gross", "turnover", "ex_ante_vol"):
        x[col] = pd.to_numeric(x[col], errors="raise").astype(float)
        if not np.isfinite(x[col]).all():
            raise ValueError("nonfinite ledger values")
    if (
        not x.gross.between(0, risk.CAP + 1e-12).all()
        or (x.turnover < 0).any()
        or (x.ex_ante_vol <= 0).any()
        or (x[["net", "RF"]] <= -1).any().any()
        or not np.allclose(x.fee, x.turnover * risk.FEE, rtol=0, atol=1e-12)
        or x.groupby("date").RF.nunique().gt(1).any()
    ):
        raise ValueError("invalid ledger exposure, fee or benchmark")
    books = {k: g.set_index("date").sort_index() for k, g in x.groupby("name")}
    if any(k not in books or not books[k].index.equals(dates) for k in names):
        raise ValueError("need four aligned series on every calendar month end")
    comparisons = {}
    for scale, field in (("vol", "ex_ante_vol"), ("gross", "gross")):
        a, b = books[scale + "_inverse"], books[scale + "_equal"]
        if not np.allclose(a[field], b[field], rtol=0, atol=1e-12):
            raise ValueError("unmatched " + field)
        if scale == "gross" and not np.allclose(a.gross, risk.CAP, rtol=0, atol=1e-12):
            raise ValueError("expected fixed gross cap")
        comparisons[scale] = risk.paired(
            (a.net - a.RF).to_numpy(), (b.net - b.RF).to_numpy()
        )
    primary = comparisons["vol"]
    return dict(
        status="retrospective_only",
        role="industry_portfolios_only",
        months=len(dates),
        comparisons=comparisons,
        mean=primary["ce_gap"],
        ci95=primary["bootstrap95"],
        p=primary["bootstrap_p_two_sided"],
        one_way_cost_bps=risk.FEE * 1e4,
        mean_fee={k: float(book.fee.mean()) for k, book in books.items()},
    )


def evaluate(
    panel=None, *, matched=None, model="linear", first_test_year=2015,
    holdout_year=2022, as_of="2021-12-31", cost_bps=10.0,
):
    """Return aggregate research diagnostics on explicitly supplied private inputs.

    The caller supplies the PIT-screened universe and evidence timestamps described
    in contracts(). No inference is made about data provenance or external validity.
    A holdout is an exclusive boundary. This API cannot unseal 2022 onward.
    """
    if model not in ("linear", "logistic", "both"):
        raise ValueError("model must be linear, logistic or both")
    if not 2010 < first_test_year < holdout_year <= 2022:
        raise ValueError("invalid study window")
    if not np.isfinite(cost_bps) or not 0 <= cost_bps < 1e4:
        raise ValueError("invalid one-way cost assumption")
    cutoff = pd.Timestamp(as_of)
    if pd.isna(cutoff) or cutoff.tz is not None:
        raise ValueError("as_of must be a market-local calendar date")
    end = min(cutoff.normalize(), pd.Timestamp(holdout_year, 1, 1) - pd.Timedelta(days=1))
    specs = contracts()
    tests = {}
    for key, spec in specs.items():
        try:
            if key == "H6":
                tests[key] = _matched(matched, first_test_year, end)
                continue
            frame, coverage = _issuer_frame(panel, spec, end)
            stats, _ = frozen.slopes(
                frame, spec["signal"], spec["target"], spec["horizon_months"]
            )
            # Coverage is not an independent audit of market data.
            stats.pop("zero_audited_lookback")
            def predict(kind):
                return _forecast(frame, spec, kind, first_test_year, end, 2 * cost_bps / 1e4)

            forecast = predict("linear" if model == "both" else model)
            if model == "both":
                stats["event_diagnostic"] = predict("logistic")
            blockers = []
            if "p" not in stats:
                blockers.append("slope inference unavailable")
            if not forecast["scored"]:
                blockers.append("no scored annual folds")
            elif "ci95" not in forecast["monthly_error_reduction"]:
                blockers.append("paired forecast uncertainty unavailable")
            status = "limited" if blockers else "retrospective_only"
            if not stats["observed"]:
                status = "blocked"
                blockers.append("no completed outcomes at cutoff")
            tests[key] = dict(
                **stats, role=spec["role"], signal=spec["signal"], coverage=coverage,
                forecast=forecast, blockers=blockers, status=status,
            )
        except (TypeError, ValueError, FloatingPointError, np.linalg.LinAlgError) as exc:
            tests[key] = dict(status="blocked", role=spec["role"], blockers=[str(exc)])

    return dict(
        decision="NO_ACTION",
        evidence="caller_supplied_unverified",
        blockers=["independent data integrity unverified", "prospective validation absent"],
        model=model,
        first_test_year=first_test_year,
        holdout_year=holdout_year,
        last_permitted_date=str(end.date()),
        issuer_one_way_cost_bps=float(cost_bps),
        family="Holm on five continuous slopes and volatility-matched CE only",
        results=frozen.adjust(tests),
    )
