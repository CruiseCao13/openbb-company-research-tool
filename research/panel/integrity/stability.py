"""Paired H5 evaluation on unchanged annual-fold forecasts."""

import pandas as pd
from ..statistics import hac


def link(db, predictions, quality):
    # Build windows on the exchange calendar, not on the rows surviving a match.
    db.register("predictions", predictions)
    db.register(
        "reviewed",
        pd.read_parquet(
            quality,
            columns=["security_id", "date", "r_y_adj_close", "linked_day", "d_amount"],
        ),
    )
    return db.sql("""with origins as (
      select security_id,day,year,actual,base,plus,train_origin_max,
        (select count(*) from calendar c where date_trunc('month',c.day)=date_trunc('month',p.day)+interval 1 month) expected
        from predictions p
      ), days as (
        select day,row_number() over(order by day) as i from calendar
      ), raw as (
        select r.security_id,d.i,d.day,r.r_y_adj_close,
          (r.linked_day and r.d_amount is null) as clear,
          r.d_amount>0 as has_distribution from reviewed r join days d on r.date=d.day
      ), paired as (
        select o.*,count(r.i) filter (r.i<=d.i) as lookback,
         count(r.i) filter(r.i>d.i) as next_count,
         count(r.i) filter(r.i<=d.i and r.clear) as clean_prior,
         count(r.i) filter(r.i>d.i and r.clear) as clean_next,
         count(r.r_y_adj_close) filter(r.i>d.i) as later_marks,
         -min(r.r_y_adj_close) filter(r.i>d.i) as legacy_downside
        from origins o join days d on d.day=o.day
        left join raw r on r.security_id=o.security_id and r.i between d.i-19 and d.i+o.expected
        group by all)
      select * exclude(legacy_downside),
        case when later_marks=expected and expected>0 and actual is not null then legacy_downside end legacy,
        clean_prior=20 screened,clean_prior=20 and clean_next=expected and expected>0 joint
      from paired order by day,security_id""").df()


def effect(frame, label="actual"):
    score = frame.dropna(subset=[label]).copy()
    if score.empty:
        return {"rows": 0, "months": 0}, pd.DataFrame()
    score["base_sq"] = (score.base - score[label]) ** 2
    score["plus_sq"] = (score.plus - score[label]) ** 2
    score["gain_sq"] = score.base_sq - score.plus_sq
    m = (
        score.groupby("day")
        .agg(
            n=("gain_sq", "size"),
            baseline=("base_sq", "mean"),
            plus=("plus_sq", "mean"),
            improvement=("gain_sq", "mean"),
        )
        .reset_index()
    )
    d = dict(
        rows=len(score),
        months=len(m),
        securities=score.security_id.nunique(),
        relative_mse_gain=1 - score.plus_sq.sum() / score.base_sq.sum()
        if score.base_sq.sum() > 0
        else None,
        monthly_delta=m.improvement.mean(),
        months_improved=int((m.improvement > 0).sum()),
    )
    if len(m) >= 12:
        d.update(hac(m.day, m.improvement, 6))
    return d, m


def run(db, predictions, quality, x, out):
    if (
        predictions.train_origin_max.dt.to_period("M") + 1
        >= predictions.day.dt.to_period("Y").dt.asfreq("M", "start")
    ).any():
        raise ValueError("unresolved training outcome")
    u = link(db, predictions, quality)
    if len(u) != len(predictions) or u.duplicated(["security_id", "day"]).any():
        raise ValueError("alignment")
    u = u.merge(
        x[["security_id", "day", "sic2"]],
        on=["security_id", "day"],
        validate="one_to_one",
    )
    u.to_parquet(out / "paired_h5.parquet", index=False)
    overlapping = u[u.legacy.notna()]
    sets = {
        "all": u,
        "2015_17": u[u.year <= 2017],
        "2018_21": u[u.year > 2017],
        "common_history": overlapping,
        "clean_lookback": u[u.screened],
        "both_windows": u[u.joint],
    }
    stats = {}
    monthly = []
    for name, f in sets.items():
        e, m = effect(f)
        if len(m):
            monthly.append(m.assign(group_name=name))
        stats[name] = e
        if name in ("common_history", "both_windows"):
            stats[name + "_legacy"], m = effect(f, "legacy")
            if len(m):
                monthly.append(m.assign(group_name=name + "_legacy"))
    stats["omitting_year"] = {
        str(int(k)): effect(u[u.year != k])[0]["relative_mse_gain"]
        for k in sorted(u.year.unique())
    }
    stats["omitting_sic2"] = {
        str(k): effect(u[u.sic2 != k])[0]["relative_mse_gain"]
        for k in sorted(u.sic2.unique())
    }
    pd.concat(monthly).to_csv(out / "paired_months.csv", index=False)
    return stats
