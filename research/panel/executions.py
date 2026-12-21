"""Post-hoc EDGA Rule 605 cost check. No orders or portfolio decisions.

Use --capture only for a fresh raw directory. Local replay requires the
captured archive and metadata for each month, plus the private panel.
Legacy data layout https://cdn.cboe.com/resources/regulation/Rule605Plan.pdf
"""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import json
from urllib.request import urlopen
from zipfile import ZipFile

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf

BASE = "https://cdn.cboe.com/resources/us/equities/regulation/605/edga/EDGJ"
MONTHS = tuple(
    str(p).replace("-", "") for p in pd.period_range("2018-07", "2021-06", freq="M")
)
COLUMNS = [
    "participant",
    "mic",
    "report",
    "ticker",
    "kind",
    "bucket",
    "received",
    "ordered",
    "cancelled",
    "local",
    "routed",
    "t0",
    "t1",
    "t2",
    "t3",
    "t4",
    "realized",
    "effective",
    "better",
    "amount",
    "secs",
    "at_quote",
    "at_secs",
    "outside",
    "outside_amt",
    "outside_secs",
]


def utc():
    return datetime.now(timezone.utc).isoformat()


def capture(folder, month):
    url = BASE + month + ".zip"
    file = folder / ("edga" + month)
    rec = dict(method="GET", url=url, start=utc())
    if file.exists() or file.with_suffix(".json").exists():
        raise FileExistsError(file)
    try:
        with urlopen(url, timeout=60) as f:
            raw = f.read()
            rec.update(
                status=f.status,
                url_final=f.url,
                modified=f.headers.get("Last-Modified"),
                sha256=sha256(raw).hexdigest(),
                size=len(raw),
            )
        file.write_bytes(raw)
    except Exception as exc:
        rec["error"] = str(exc)
        raise
    finally:
        rec["end"] = utc()
        file.with_suffix(".json").write_text(json.dumps(rec, indent=2) + "\n")


def read_rows(raw, month):
    with ZipFile(BytesIO(raw)) as z:
        (member,) = z.namelist()
        if not member.lower().endswith(month + ".dat"):
            raise ValueError("wrong report file")
        data = z.read(member)
    df = pd.read_csv(
        BytesIO(data),
        sep="|",
        header=None,
        quoting=3,
        keep_default_na=False,
        dtype={3: str},
    )
    if df.shape[1] != 26:
        raise ValueError("unexpected schema")
    df.columns = COLUMNS
    if (
        df.empty
        or not (
            (df.report == int(month))
            & (df.participant == "J")
            & df.mic.isin(["EDGJ", "JEDGJ"])
        ).all()
    ):
        raise ValueError("incorrect venue or month")
    n = len(df)
    d = df[
        df.kind.isin([11, 12])
        & (df.bucket == 21)
        & ~df.ticker.isin(["AAPL", "MSFT", "NVDA"])
    ].copy()
    if d.duplicated(["ticker", "kind"]).any():
        raise ValueError("duplicate covered-order bucket")
    for field in (
        "local",
        "routed",
        "ordered",
        "received",
        "better",
        "at_quote",
        "outside",
        "t0",
        "t1",
        "t2",
        "t3",
        "t4",
    ):
        d[field] = pd.to_numeric(d[field], errors="raise")
    d["executed"] = d.local + d.routed
    positive = d.executed > 0
    d["effective"] = pd.to_numeric(d.effective, errors="coerce")
    d["realized"] = pd.to_numeric(d.realized, errors="coerce")
    timing = d.executed == d[["t0", "t1", "t2", "t3", "t4"]].sum(axis=1)
    price = d.executed == d.better + d.at_quote + d.outside
    counts = (
        d[["local", "routed", "received", "ordered", "better", "at_quote", "outside"]]
        >= 0
    ).all(axis=1)
    usable = (
        positive
        & timing
        & price
        & counts
        & (d.ordered >= d.executed)
        & np.isfinite(d.effective)
    )
    summary = dict(
        source_rows=n,
        scope_cells=len(d),
        no_fill=int((~positive).sum()),
        excluded_inconsistent=int((positive & ~usable).sum()),
        accepted=int(usable.sum()),
        dat_member=member,
        dat_sha256=sha256(data).hexdigest(),
    )
    return d.loc[
        usable,
        [
            "ticker",
            "report",
            "kind",
            "bucket",
            "received",
            "ordered",
            "executed",
            "local",
            "routed",
            "better",
            "at_quote",
            "outside",
            "effective",
            "realized",
        ],
    ], summary


def read_month(folder, month):
    file = folder / ("edga" + month)
    rec = json.loads(file.with_suffix(".json").read_text())
    raw = file.read_bytes()
    if (
        rec["url"] != BASE + month + ".zip"
        or rec["status"] != 200
        or rec["sha256"] != sha256(raw).hexdigest()
    ):
        raise ValueError("untrusted EDGA source")
    data, stats = read_rows(raw, month)
    return data, {**rec, **stats}


def eligible(panel):
    # Require original ticker, one active spell across the entire next month.
    p = panel[~panel.ticker.isin(["AAPL", "MSFT", "NVDA"])].copy()
    p["end_of_next"] = p.day + pd.offsets.MonthEnd(0) + pd.offsets.MonthEnd(1)
    p["report"] = p.end_of_next.dt.strftime("%Y%m").astype(int)
    p = p[p.report.between(int(MONTHS[0]), int(MONTHS[-1]))]
    if p.duplicated(["ticker", "report"]).any():
        raise ValueError("ambiguous ticker-month")
    valid = (
        (p.start_date <= p.day)
        & (p.end_date.isna() | (p.end_date >= p.end_of_next))
        & ~p.collision.fillna(True)
    )
    return p.loc[
        valid,
        [
            "security_id",
            "cik",
            "sic2",
            "ticker",
            "day",
            "report",
            "impact",
            "close",
            "vol",
            "size",
            "flag",
        ],
    ]


def estimate(block, weighted=False):
    """Compare next-month one-way USD cents vs prior-month price-impact rank."""
    q = block.dropna(subset=["impact", "close", "vol", "size", "sic2"]).copy()
    q = q[
        (q.close > 0)
        & (q.impact >= 0)
        & (~q.flag)
        & np.isfinite(q[["impact", "close", "vol", "size"]]).all(axis=1)
    ]
    q = q.groupby("report").filter(lambda x: len(x) >= 30).copy()
    if q.report.nunique() < 12 or q.sic2.nunique() < 10:
        return {"status": "insufficient"}
    q["log_price"] = np.log(q.close)
    q["impact_iqr"] = 2 * q.groupby("report").impact.rank(pct=True)
    q["half_cents"] = q.effective * 50
    clusters = np.column_stack([pd.factorize(q[c])[0] for c in ["report", "sic2"]])
    model = "half_cents ~ impact_iqr + log_price + vol + size + C(report) + C(sic2)"
    estimator = (
        smf.wls(model, data=q, weights=q.executed)
        if weighted
        else smf.ols(model, data=q)
    )
    fit = estimator.fit(cov_type="cluster", cov_kwds={"groups": clusters}, use_t=True)
    if fit.model.rank != len(fit.params):
        raise ValueError("rank deficient")
    # Two-way cluster covariance may be indefinite. Inspect the selected
    # contrast only and flag nonpositive nuisance variances.
    bad = int((np.diag(fit.cov_params()) <= 0).sum())
    if fit.cov_params().loc["impact_iqr", "impact_iqr"] <= 0:
        return dict(status="unidentified covariance", nonpositive_variances=bad)
    effect = fit.t_test("impact_iqr = 0")
    return dict(
        nonpositive_variances=bad,
        weighted_by_executed_shares=weighted,
        status="exploratory",
        rows=len(q),
        months=int(q.report.nunique()),
        issuers=int(q.cik.nunique()),
        industries=int(q.sic2.nunique()),
        coefficient_cents_per_percentile_25_to_75=float(fit.params["impact_iqr"]),
        cluster_ci95=effect.conf_int()[0].tolist(),
        p_unadjusted=float(effect.pvalue),
    )


def run(raw, panel_dir, out):
    out.mkdir(parents=True, exist_ok=False)
    files = []
    audit = {}
    for m in MONTHS:
        data, audit[m] = read_month(raw, m)
        files.append(data)
    cells = pd.concat(files, ignore_index=True)
    (out / "sources.json").write_text(json.dumps(audit, indent=2) + "\n")
    cells.to_parquet(out / "selected_cells.parquet", index=False)
    panel = panel_dir / "issuer_months.parquet"
    origins = eligible(pd.read_parquet(panel))
    forecasts = panel_dir / "H5_forecasts.parquet"
    h5 = pd.read_parquet(forecasts, columns=["security_id", "day"]).assign(
        prior_test=True
    )
    origins = origins.merge(h5, on=["security_id", "day"], how="left", validate="1:1")
    joined = origins.merge(cells, on=["ticker", "report"], validate="1:m")
    joined.to_parquet(out / "issuer_executions.parquet", index=False)
    report = dict(
        venue="Cboe EDGA",
        period=[MONTHS[0], MONTHS[-1]],
        reports=len(MONTHS),
        action="NO_ACTION",
        verification="venue aggregate only; symbol links provisional",
        panel_sha256=sha256(panel.read_bytes()).hexdigest(),
        forecasts_sha256=sha256(forecasts.read_bytes()).hexdigest(),
        eligible=len(origins),
        prior_forecast_keys=int(origins.prior_test.count()),
        source_counts={
            k: sum(r[k] for r in audit.values())
            for k in [
                "source_rows",
                "scope_cells",
                "no_fill",
                "excluded_inconsistent",
                "accepted",
            ]
        },
    )
    for kind, label in [(12, "marketable_limit"), (11, "market")]:
        d = joined[joined.kind == kind]
        report[label] = dict(
            issuer_months=len(d),
            issuers=int(d.cik.nunique()),
            securities=int(d.security_id.nunique()),
            months=int(d.report.nunique()),
            prior_h5_overlap=int(d.prior_test.count()),
            covered_orders=int(d.received.sum()),
            executed_shares=int(d.executed.sum()),
            routed_shares=int(d.routed.sum()),
            share_weighted_half_spread_cents=float(
                np.average(d.effective * 50, weights=d.executed)
            ),
            median_cell_half_spread_cents=float(d.effective.median() * 50),
            half_spread_cents_p10_p90=np.quantile(
                d.effective * 50, [0.1, 0.9]
            ).tolist(),
        )
    report["H5_posthoc_marketable_limit"] = estimate(joined[joined.kind == 12])
    report["sensitivity_share_weighted"] = estimate(
        joined[joined.kind == 12], weighted=True
    )
    report["max_marketable_limit_half_cents"] = float(
        joined[joined.kind == 12].effective.max() * 50
    )
    (out / "summary.json").write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n"
    )
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("raw", type=Path)
    p.add_argument("panel_dir", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--capture", action="store_true")
    a = p.parse_args()
    if a.capture:
        a.raw.mkdir(exist_ok=False, parents=True)
        for month in MONTHS:
            capture(a.raw, month)
    print(json.dumps(run(a.raw, a.panel_dir, a.output), indent=2))
