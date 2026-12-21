"""Post-run historical diagnostics. No inputs from this module enter forecasts."""

from pathlib import Path

import numpy as np
import pandas as pd

from research.core.finance import dcf
from research.experiments.exp003.valuation import bridge

from .model import KEY, STOP
from .pricing import PATHS, TERMINAL


def _paired(p):
    if p.empty:
        return dict(pairs=0, issuers=0)
    if not (
        p.day.lt(p.target_start)
        & (p.target_start - p.fiscal_end).dt.days.between(365, 372)
        & (p.target_end - p.target_start).dt.days.between(363, 370)
        & p.target_end.lt(p.target_available_from)
        & p.target_available_from.lt(STOP)
        & p.cash_proxy.gt(0)
    ).all():
        raise ValueError("invalid historical pairing")
    results = dict(pairs=len(p), issuers=int(p.cik.nunique()))
    for method, field in [("model", "cash_forecast"), ("flat", "cash_flat")]:
        error = p[field] - p.observed_cash
        scaled = error.abs() / p.cash_proxy
        if (not np.isfinite(scaled).all()
                or not np.allclose(error, p[method + "_error_usd"], rtol=1e-12, atol=1e-8)
                or not np.allclose(scaled, p[method + "_scaled_abs"], rtol=1e-12, atol=1e-12)):
            raise ValueError("stored error disagrees with prediction and target")
        results[method] = dict(
            mae_usd=float(error.abs().mean()),
            mean_scaled=float(scaled.mean()), median_scaled=float(scaled.median()),
        )
    gain = p.flat_scaled_abs - p.model_scaled_abs
    results.update(
        mean_scaled_gain=float(gain.mean()),
        lower_error=int((gain > 0).sum()), higher_error=int((gain < 0).sum()),
        ties=int((gain == 0).sum()),
        gain_by_origin_year={str(year): dict(n=len(v), gain=float(v.mean()))
                             for year, v in gain.groupby(p.day.dt.year)},
    )
    # A post-hoc concentration diagnostic, never an alternative scoring rule.
    if len(p) > 2:
        results["gain_excluding_two_largest_gains"] = float(gain.sort_values().iloc[:-2].mean())
    groups = gain.groupby(p.cik).agg(["sum", "count", "mean"])
    if len(groups) >= 2:
        loo = (gain.sum() - groups["sum"]) / (len(gain) - groups["count"])
        # Resample issuers as whole clusters. Does not account for common macro shocks.
        draws = np.random.default_rng(7402).integers(len(groups), size=(10000, len(groups)))
        sums = groups["sum"].to_numpy()[draws].sum(axis=1)
        counts = groups["count"].to_numpy()[draws].sum(axis=1)
        results.update(
            equal_issuer_gain=float(groups["mean"].mean()),
            leave_one_issuer_out_range=[float(loo.min()), float(loo.max())],
            issuer_resample_p025_p975=np.quantile(sums / counts, [.025, .975]).tolist(),
        )
    return results


def _sensitivity(a, s, path):
    priced = a.loc[a[path + "_per_share"].notna()]
    if priced.empty:
        return dict(origins=0, issuers=0)
    items = s.loc[s.path.eq(path)]
    table = items.pivot(index=KEY, columns="scenario", values="per_share")
    q = priced.set_index(KEY).join(table, validate="1:1")
    if not np.allclose(q.base, q[path + "_per_share"], rtol=1e-12, atol=1e-10):
        raise ValueError("missing or inconsistent base scenario")
    rate = q.wacc if path == "fcff" else q.equity_cost
    intervals = q[[path + "_" + label for label in ["p05", "p50", "p95"]]]
    if (intervals.notna().any(axis=1) != intervals.notna().all(axis=1)).any():
        raise ValueError("partial scenario interval")
    complete = intervals.dropna().to_numpy(dtype=float)
    if not np.isfinite(complete).all() or (np.diff(complete, axis=1) < 0).any():
        raise ValueError("invalid scenario interval")
    valid = q[["bear", "base", "bull"]].notna().all(axis=1)
    if (intervals.notna().all(axis=1) & ~valid).any():
        raise ValueError("interval present despite inadmissible endpoint")
    result = dict(
        origins=len(q), issuers=int(priced.cik.nunique()), intervals=len(complete),
        implied_growth_count=int(q["implied_growth_" + path].count()),
        median_terminal_fraction=float(items.loc[items.scenario.eq("base"), "terminal_fraction"].median()),
        minimum_discount_spread_bp=float((rate - TERMINAL).min() * 10000),
        coupled_stresses_complete=int(valid.sum()),
    )
    # Only compare positive equity bases on identical origins per stress pair.
    matched = q.loc[valid & q.base.gt(0)]
    if not matched.empty:
        result["coupled_median_moves"] = {
            shock: float((matched[shock] / matched.base - 1).median())
            for shock in ("bear", "bull")
        }
    for label, shift in [("down_100bp", -.01), ("up_100bp", .01)]:
        shifted = rate + shift
        eligible = (shifted > TERMINAL) & (shifted <= 1) & (q.base > 0)
        subset = q.loc[eligible]
        result[label] = dict(n=len(subset), excluded=len(q) - len(subset))
        if subset.empty:
            continue
        pv, _ = dcf(subset[path], subset.growth, shifted.loc[eligible], TERMINAL)
        if path == "fcff":
            unit = np.array([
                bridge(value, row.cash, row.gross_debt, row.share_count)[1]
                for value, row in zip(pv, subset.itertuples(), strict=True)
            ])
        else:
            unit = pv / subset.share_count
        change = unit / subset.base - 1
        result[label].update(median_move=float(change.median()), max_abs_move=float(change.abs().max()))
    return result


def summarize(folder):
    """Inspect the private valuation outputs. Return aggregates only."""
    a, e, s, x = (
        pd.read_parquet(Path(folder) / (name + ".parquet"))
        for name in ("estimates", "errors", "scenarios", "exclusions")
    )
    if (
        a.duplicated(KEY).any() or a[KEY].isna().any().any()
        or not a.action.eq("NO_ACTION").all() or not a.execution_allowed.eq(False).all()
        or not a.available_from.le(a.day).all() or not a.day.lt(STOP).all()
    ):
        raise ValueError("invalid decision key, action or cutoff")
    if "prices_through" in a and (a.prices_through >= a.day).any():
        raise ValueError("quote date leaked into market estimation")
    join = a.merge(e, on=KEY, how="outer", validate="1:1", indicator=True, suffixes=("", "_label"))
    if not join._merge.eq("both").all():
        raise ValueError("incomplete outcome ledger")
    priced = a.loc[a[["fcff_per_share", "fcfe_per_share"]].notna().any(axis=1)]
    return dict(
        action="NO_ACTION", execution_allowed=False, retrospective=True,
        candidates=len(a) + len(x), origins=len(a), issuers=int(a.cik.nunique()),
        priced_origins=len(priced), priced_issuers=int(priced.cik.nunique()),
        exclusions=x.reason.value_counts().to_dict(), labels=e.status.value_counts().to_dict(),
        coverage={k: a[k].value_counts().to_dict() for k in a if k.endswith("_status")},
        errors=_paired(join.loc[join.status_label.eq("paired")]),
        sensitivity={name: _sensitivity(a, s, name) for name in PATHS},
    )
