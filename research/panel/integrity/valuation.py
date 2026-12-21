"""Historical equity cash-flow scenarios with a document-level acceptance audit."""

import numpy as np
import pandas as pd
from research.core.business import implied_growth
from research.core.finance import dcf
from .valuation_inputs import candidates


def extract_year(f, period):
    # SEC FSDS rounds some fiscal period ends. Do not match a year by calendar year alone.
    flow = f[
        f.field.isin(["cash_generated", "cash_spent"])
        & (f.end - period).dt.days.abs().le(7)
        & (f.end - f.start).dt.days.between(350, 380)
    ]
    pairs = flow.drop_duplicates(["field", "start", "end", "value"])
    if (
        len(pairs) != 2
        or pairs.field.nunique() != 2
        or len(pairs[["start", "end"]].drop_duplicates()) != 1
    ):
        return None
    v = pairs.set_index("field").value
    if not np.isfinite(v).all() or v.cash_spent < 0:
        return None
    return (pairs.end.iloc[0], v.cash_generated, v.cash_spent)


def check(row, f):
    if f is None or not (f.cik.eq(row.cik) & f.filed.eq(row.filed)).all():
        return "document", None
    flows = extract_year(f, row.period)
    if flows is None:
        return "period", None
    end, cfo, capex = flows
    if cfo != row.cfo or capex != row.capex:
        return "different_cash", None
    shares = f.loc[f.field.eq("common") & f.end.eq(end), "value"].unique()
    cover = f[f.field.eq("cover") & f.end.between(end, row.filed)][
        ["end", "value"]
    ].drop_duplicates()
    if len(shares) != 1 or shares[0] != row.shares or len(cover) != 1:
        return "share_basis", None
    if not abs(cover.value.iloc[0] / row.shares - 1) <= 0.10:
        return "cover_scale", None
    if not end <= row.filed < row.day or row.available_after >= row.day:
        return "timing", None
    return "accepted", dict(
        year_end=end, cover_shares=cover.value.iloc[0], cover_date=cover.end.iloc[0]
    )


def later(row, annual, groups, end):
    # Do not skip an incomplete original to find a more convenient future outcome.
    choice = annual[
        (annual.cik == row.cik)
        & (annual.form == "10-K")
        & ((annual.period - row.period).dt.days.between(350, 380))
    ].sort_values("accepted")
    if choice.empty:
        return {}
    v = choice.iloc[0]
    if (
        v.accession not in groups
        or v.ambiguous
        or not v.eligible_date
        or v.filed <= row.day
    ):
        return {}
    doc = groups[v.accession]
    if not doc.filed.eq(v.filed).all() or not doc.cik.eq(row.cik).all():
        return {}
    flow = extract_year(doc, v.period)
    if flow is None:
        return {}
    next_end, cfo, capex = flow
    if (
        next_end <= row.day
        or not 350 <= (next_end - end).days <= 380
        or cfo != v.cfo
        or capex != v.capex
    ):
        return {}
    return dict(
        next_report=v.accession,
        next_end=next_end,
        next_filing=v.filed,
        observed_cash=cfo - capex,
    )


def scenario(cash, shares, price, rate):
    if min(shares, price, cash) <= 0:
        raise ValueError("nonpositive input")
    pv, terminal = dcf(cash, 0.02, rate, 0.02)
    reverse = implied_growth(cash, price * shares, rate, 0.02)
    if reverse is not None and not np.isclose(
        dcf(cash, reverse, rate, 0.02)[0], price * shares, rtol=1e-9, atol=0
    ):
        raise ArithmeticError("reverse DCF failed")
    return dict(
        rate=rate,
        implied_growth=reverse,
        estimated_per_share=pv / shares,
        terminal_share=terminal / pv,
        model_to_price=pv / (price * shares),
    )


def run(db, x, facts, out):
    u = candidates(db, x)
    facts = facts.copy()
    for key in ["start", "end", "filed"]:
        facts[key] = pd.to_datetime(facts[key])
    groups = dict(list(facts.groupby("accession")))
    annual = db.table("annual").df()
    accepted = []
    log = []
    for row in u.itertuples():
        status, fields = check(row, groups.get(row.accession))
        source = dict(
            accession=row.accession, cik=row.cik, day=row.day, ticker=row.ticker
        )
        log.append(dict(**source, status=status))
        if fields is None:
            continue
        label = later(row, annual, groups, fields["year_end"])
        for rate in [0.08, 0.1, 0.12]:
            accepted.append(
                dict(
                    **source,
                    **fields,
                    **label,
                    price=row.archive_close,
                    shares=row.shares,
                    reported_cash=row.fcf_proxy,
                    forecast_cash=row.fcf_proxy * 1.02,
                    **scenario(row.fcf_proxy, row.shares, row.archive_close, rate),
                )
            )
    pd.DataFrame(log).to_csv(out / "valuation_gate.csv", index=False)
    if not accepted:
        raise ValueError("no verified cash observations")
    panel = pd.DataFrame(accepted)
    panel.to_parquet(out / "valuation.parquet", index=False)
    primary = panel[panel.rate.eq(0.1)]
    pairs = primary.dropna(subset=["observed_cash"]).copy()
    err = (pairs.forecast_cash - pairs.observed_cash).abs() / pairs.reported_cash
    flat = (pairs.reported_cash - pairs.observed_cash).abs() / pairs.reported_cash
    return dict(
        eligible_originals=len(u),
        originals=len(primary),
        issuers=primary.cik.nunique(),
        status=pd.DataFrame(log).status.value_counts().to_dict(),
        paired_cash_forecasts=len(pairs),
        median_abs_error_over_start_cash=err.median(),
        flat_median=flat.median(),
        mean_paired_error_difference=(err - flat).mean(),
        growth_beats_flat=int((err < flat).sum()),
        growth_underperforms_flat=int((err > flat).sum()),
        known_next_period_only=True,
        cases={
            str(rate): dict(
                median_value_price=d.model_to_price.median(),
                median_implied_growth=d.implied_growth.median(),
                reverse_observations=int(d.implied_growth.count()),
                median_terminal_share=d.terminal_share.median(),
            )
            for rate, d in panel.groupby("rate")
        },
    )
