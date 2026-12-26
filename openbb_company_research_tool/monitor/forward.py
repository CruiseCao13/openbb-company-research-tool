"""Prospective, funded long-only comparisons. Never generate a decision."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import random

import exchange_calendars as xc
import pandas as pd

from research.core.finance import total_wealth
from .store import rows, append, now


def window(decision):
    # First full session after the decision's NY calendar date. Never use
    # that day's close even if it has already been captured.
    start = datetime.fromisoformat(decision["time"]).astimezone(ZoneInfo("America/New_York")).date()
    calendar = xc.get_calendar("XNYS",start=start,end=start+timedelta(days=550))
    days = [str(d.date()) for d in calendar.sessions if d.date()>start]
    return days[:1+decision["horizon"]]


def realized(db, ticker, days):
    data = {r["event_at"]:r for r in rows(db,"prices",ticker,1000)
            if not r["payload"].get("provisional") and r["event_at"] in days}
    if set(data) != set(days):
        return None
    feeds = {r["payload"].get("feed") for r in data.values()}
    if len(feeds)!=1 or any(r["payload"].get("basis")!="split_adjusted" for r in data.values()):
        return None
    actions = [r for r in rows(db,"corporate_actions",ticker,1000)
               if r["event_at"] in days[1:] and r["payload"]["kind"]=="dividend"]
    if any(r["payload"]["feed"] not in feeds for r in actions):
        return None
    cash = {r["event_at"]:r["payload"]["value"] for r in actions}
    df = pd.DataFrame([dict(close=data[d]["payload"]["close"], dividend=cash.get(d,0.), split_ratio=1.)
                       for d in days], index=days)
    wealth = total_wealth(df,basis="split_adjusted")
    return dict(ticker=ticker, gross=float(wealth.iloc[-1])-1,
                price_digests=[data[d]["digest"] for d in days],actions=[r["digest"] for r in actions])


def settle(db, ticker):
    for row in rows(db,"ai_decisions",ticker,5000):
        key = row["entity_key"]
        if db.execute("SELECT 1 FROM forward_outcomes WHERE entity_key=?",(key,)).fetchone():
            continue
        decision = row["payload"]
        days = window(decision)
        if len(days) != decision["horizon"]+1 or days[-1] >= now()[:10]:
            continue
        assets = [s for s in decision["universe"] if s not in (ticker,decision["benchmark"])]
        if not assets:
            continue
        random_asset = random.Random(decision["random_seed"]).choice(assets)
        symbols = {"buy_hold":ticker,"benchmark":decision["benchmark"],"random":random_asset}
        observations = {k:realized(db,t,days) for k,t in symbols.items()}
        if any(v is None for v in observations.values()):
            continue
        weight = decision["exposure"]
        costs = decision["round_trip_bps"]/10000
        for obj in observations.values():
            obj["net"] = weight*(obj["gross"]-costs)
        # Exposure is the submitted funded fraction, never inferred from an action.
        body = dict(decision_id=key, snapshot_id=decision["snapshot"]["digest"], first=days[0], last=days[-1],
                    exposure=weight, cash_return=0., round_trip_bps=decision["round_trip_bps"],
                    decision_net=observations["buy_hold"]["net"], comparisons=observations,
                    limitations=["external_static_exposure_equals_same_weight_buy_hold",
                                 "cash_zero_interest","single_price_upstream","no_shorting"])
        append(db,"forward_outcomes",ticker,key,body,"prospective_close_v1",event=days[-1],computed=now())
