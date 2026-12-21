"""Retrospective monthly observations. Keep eligibility separate from outcome availability."""

from pathlib import Path
import numpy as np
import pandas as pd


def quarantine(frame):
    """Ex post quality exclusions only. No returns across identified discontinuities."""
    x = frame.copy()
    x["transition"] = pd.NaT
    changes = pd.read_csv(Path(__file__).with_name("transitions.csv"), dtype=str)
    for row in changes.itertuples():
        hit = x.ticker.eq(row.ticker) & x.cik.eq(row.panel_cik)
        date = pd.Timestamp(row.event_date)
        x.loc[hit, "transition"] = date
        block = hit & x.day.ge(date)
        if row.status == "same_cik_old_cusip":
            # Admit only a newly reported class identifier with a post-event mark.
            before = x.loc[hit & x.mark.lt(date), "cusip"].dropna()
            block &= x.mark.lt(date) | x.cusip.isin(before)
        x.loc[block & x.stage.eq("eligible"), "stage"] = "issuer_transition"
    return x


def eligible(db):
    # 13F filing dates are local dates. Same-day disclosures are never used.
    x = db.sql("""with links_kept as (
      select security_id,cik,quarter_end::date as mark,timezone('America/New_York',accepted)::date as seen,
        timezone('America/New_York',valid_until)::date as expires,accession as holder_ref,shares as manager_shares
      from links), revised as (
      select cik,period,min(available_after) as amended from annual where form='10-K/A' group by all)
      select f.*,l.mark,l.expires,l.holder_ref,l.manager_shares,v.amended from formation f
      asof left join links_kept l on f.security_id=l.security_id and f.cik=l.cik and f.day>l.seen
      left join revised v on f.cik=v.cik and f.period=v.period
      order by f.day,f.security_id""").df()
    x["stage"] = np.select(
        [
            x.cik.isna(),
            x.collision.fillna(True).astype(bool),
            x.available_after < x.start_date,
            (x.day - x.period).dt.days > 550,
            x.amended.lt(x.day),
            ~x.assets.gt(0),
            x.mark.isna(),
            (x.day - x.mark).dt.days > 550,
            x.expires.le(x.day),
        ],
        [
            "no_original",
            "collision",
            "pre_spell",
            "stale",
            "amended",
            "assets",
            "no_13f_link",
            "old_13f",
            "withdrawn",
        ],
        default="eligible",
    )
    x.loc[x.manager_filing != x.holder_ref, "manager_delta"] = np.nan
    if x.duplicated(["security_id", "day"]).any():
        raise ValueError("duplicate issuer month")
    mask = x.stage.eq("eligible")
    ambiguous = x[mask].duplicated(["cik", "day"], keep=False)
    x.loc[ambiguous[ambiguous].index, "stage"] = "multiple_classes"
    if (x.available_after[mask] >= x.day[mask]).any():
        raise ValueError("future document")
    return quarantine(x)


def market(db):
    data = db.sql("""select d.security_id,d.day,d.px_close,d.volume,d.dividend,d.archive_close,
         c.price_bp,c.reinvest_bp,c.adjusted_bp,c.volume_rel
         from daily d left join comparisons c on c.ticker=d.ticker and c.date=d.day
         where d.security_id in (select distinct security_id from links)
         order by d.security_id,d.day""").df()
    sessions = db.sql("select day from calendar order by day").df().day
    ends = sessions.groupby(sessions.dt.to_period("M")).max()
    panels = []
    for sid, t in data.groupby("security_id"):
        q = t.set_index("day").reindex(sessions)
        px = q.px_close.where(q.px_close > 0)
        vol = q.volume.where(q.volume > 0)
        dollars = px * vol
        ret = (px + q.dividend.fillna(0)) / px.shift() - 1
        valid = ret.where(np.isfinite(ret) & (ret > -1))
        log = np.log1p(valid)
        bad = (
            q.price_bp.gt(5)
            | q.reinvest_bp.gt(5)
            | q.adjusted_bp.gt(5)
            | q.volume_rel.gt(0.001)
        )
        sample = pd.DataFrame(index=sessions)
        sample["close"] = px
        sample["archive_close"] = q.archive_close
        sample["activity"] = np.log(
            dollars.rolling(20).median() / dollars.shift(20).rolling(60).median()
        )
        sample["lag_ret"] = np.expm1(log.rolling(20).sum().dropna())
        sample["vol"] = valid.rolling(20).std()
        sample["impact"] = (valid.abs() / dollars * 1e6).rolling(20).median()
        sample["flag"] = bad.rolling(80, min_periods=1).max().gt(0)
        sample["seen_days"] = q.price_bp.notna().rolling(80, min_periods=1).sum()
        sample["log_index"] = log.fillna(0.0).cumsum()
        sample["missing"] = log.isna().cumsum()
        sample["bad_count"] = bad.cumsum()
        sample["session_downside"] = -valid
        m = sample.loc[ends].copy()
        for h in [1, 12]:
            clean = m.missing.shift(-h).eq(m.missing) & m.close.notna()
            m[f"r{h}"] = np.expm1(
                (m.log_index.shift(-h) - m.log_index).where(clean).dropna()
            )
            m[f"bad{h}"] = m.flag | m.bad_count.shift(-h).gt(m.bad_count)
        m["loss"] = sample.session_downside.resample("ME").max().shift(-1).to_numpy()
        m.loc[m.r1.isna(), "loss"] = np.nan
        m["security_id"] = sid
        panels.append(m.reset_index())
    return pd.concat(panels, ignore_index=True)


def attach_value(db, x):
    # USD market cap proxy with historical share units on the 2020-04-02 price basis.
    splits = db.sql("""select ticker,day,ratio from corporate_actions
        where kind='factor' and day<='2020-04-02'""").df()
    scale = pd.Series(1.0, index=x.index)
    other = scale.copy()
    for t, date, ratio in splits.itertuples(index=False, name=None):
        a, b = map(float, ratio.split(":"))
        scale.loc[(x.ticker == t) & (x.period < date)] *= (
            a / b if min(a, b) == 1 else np.nan
        )
        other.loc[(x.ticker == t) & (x.mark < date)] *= (
            a / b if min(a, b) == 1 else np.nan
        )
    cap = x.archive_close * x.shares * scale
    ok = (
        (cap > 0)
        & (x.day <= "2020-04-02")
        & (x.shares_date == x.period)
        & x.equity.notna()
    )
    x["unit_conflict"] = ok & ~(
        (x.shares * scale >= x.manager_shares * other) & (x.equity <= x.assets)
    )
    ok = ok & ~x.unit_conflict
    x["book_to_market"] = (x.equity / cap).where(ok)
    x["market_value_proxy"] = cap.where(ok)
    return x


def features(db):
    all_rows = eligible(db)
    x = all_rows.loc[all_rows.stage.eq("eligible")].merge(
        market(db), how="left", on=["security_id", "day"], validate="one_to_one"
    )
    for h in [1, 12]:
        # Last trading day is often earlier than calendar month end.
        dates = (
            db.sql("select max(day) as day from calendar group by year(day),month(day)")
            .df()
            .day
        )
        actual = (x.day.dt.to_period("M") + h).map(
            pd.Series(dates.to_numpy(), index=dates.dt.to_period("M"))
        )
        cross = x.day.lt(x.transition) & actual.ge(x.transition)
        x.loc[cross, f"r{h}"] = np.nan
    x.loc[x.r1.isna(), "loss"] = np.nan
    x = attach_value(db, x)
    x["size"] = np.log(x.assets)
    x["fcf"] = x.fcf_proxy / x.assets
    x["quality"] = (x.cfo - x.net_income) / x.assets
    x["safety"] = -x.liabilities / x.assets
    x["cash_score"] = (
        x.groupby("day")[["fcf", "quality", "safety"]]
        .rank(pct=True)
        .mean(axis=1, skipna=False)
    )
    ff = db.sql("select * from ff_ff5 order by date").df().set_index("date")
    ff.index = ff.index.to_period("M")
    for h in (1, 12):
        for label, arr in [("market", ff["Mkt-RF"] + ff.RF), ("cash", ff.RF)]:
            forward = (1 + arr).rolling(h).apply(np.prod, raw=True).shift(-h) - 1
            x[f"{label}{h}"] = x.day.dt.to_period("M").map(forward)
        x[f"excess{h}"] = x[f"r{h}"] - x[f"market{h}"]
    return all_rows, x
