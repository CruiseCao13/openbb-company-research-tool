"""Historical diagnostics only. No positions, forecasts or execution policy."""
from datetime import date, timedelta
import math
from statistics import median

from research.core.business import implied_growth

from research.core.finance import bridge, dcf, dcf_path
from . import dual
from .store import rows, append, now, fingerprint


def quote_window(db, ticker, cfg, rate):
    prices = [r for r in rows(db,"prices",ticker,600) if not r["payload"].get("provisional")]
    count = cfg.get("window_returns", cfg["periods"])
    prices = prices[:count+1][::-1]
    if not prices:
        return None, None
    latest = prices[-1]
    feed = latest["payload"]["feed"]
    quote = dict(**latest["payload"], date=latest["event_at"], source=latest["source"],
                 collected_at=latest["collected_at"], quality="LIMITED", latency="end_of_day")
    if len(prices) <= count or rate is None or any(r["payload"]["feed"] != feed for r in prices):
        return quote, None
    actions = rows(db,"corporate_actions",ticker,1000)
    dividends = {r["event_at"]:r["payload"]["value"] for r in actions
                 if r["payload"]["kind"] == "dividend" and r["payload"]["feed"] == feed}
    obs = [dict(date=r["event_at"], close=r["payload"]["close"],
                dividend=dividends.get(r["event_at"],0) if i else 0, split_ratio=1)
           for i,r in enumerate(prices)]
    return quote, dict(observations=obs, annual_rf=rate, annual_target=0,
                       basis="split_adjusted", calendar="XNYS", frequency="daily",
                       periods_per_year=cfg["periods"], confidence=cfg["confidence"],
                       source=f"{ticker} {latest['source']} USD; cash reinvested on ex-date")


def reconcile(db, ticker, quote):
    """A rounded mirror can expose feed changes, never provide independence."""
    if not quote:
        return dict(status="MISSING")
    observed = db.execute("""SELECT source, payload FROM prices
        WHERE ticker=? AND entity_key=? ORDER BY seq DESC""", (ticker,quote["date"])).fetchall()
    values = {}
    import json
    for record in observed:
        p = json.loads(record["payload"])
        values.setdefault(p["feed"],p)
    check = dict(upstream="Yahoo", independent=False, date=quote["date"], feeds=list(values))
    if "chart" not in values or "archive" not in values:
        return dict(check,status="UNVERIFIED",reason="one_representation")
    delta = abs(values["chart"]["close"]-values["archive"]["close"])
    return dict(check,close_difference=delta,volume_equal=values["chart"]["volume"]==values["archive"]["volume"],
                status="CONSISTENT" if delta<=.00005 else "LIMITED", limit_usd=.00005)


def fiscal(db, ticker):
    reports = [r for r in rows(db,"financial_statements",ticker,1000,True)
               if r["published_at"] <= now()]
    annual, shares, quarters = {}, [], []
    for row in reports:
        body = row["payload"]
        if body["form"] == "shares":
            shares.append(body)
        elif body["form"].startswith("10-Q"):
            quarters.append(body)
        elif body["form"] == "10-K":
            # Do not let a sparse comparative row in a subsequent filing replace the original.
            days = (date.fromisoformat(body["filed"])-date.fromisoformat(body["period"])).days
            if 0 < days <= 150:
                annual.setdefault(body["period"], body)
    return (sorted(annual.values(), key=lambda r:r["period"], reverse=True),
            max(shares, key=lambda r:r["period"], default=None),
            max(quarters, key=lambda r:r["period"], default=None))


def cash_fields(fields):
    x = dict(fields)
    if "lt_total" in x:
        x["debt"] = x["lt_total"]
    elif "lt" in x and "current_debt" in x:
        x["debt"] = x["lt"]+x["current_debt"]
    if "debt" in x:
        x["debt"] += x.get("short_borrowings",x.get("paper",0.))
    if "capex" in x and "cfo" in x and x["capex"] >= 0:
        x["fcf"] = x["cfo"]-x["capex"]
        if x.get("pretax",0) > 0 and "tax" in x and "interest" in x and 0 <= x["tax"] <= x["pretax"]:
            x["fcff_proxy"] = x["fcf"]+x["interest"]*(1-x["tax"]/x["pretax"])
        if "borrow" in x and "repay" in x:
            x["fcfe_proxy"] = x["fcf"]+x["borrow"]-x["repay"]
    return x


def valuation(x, risk, history, sector):
    output = dict(status="PARTIAL", method="observed_multiples", currency="USD",
                  market_cap_proxy=x.get("market_cap"), enterprise_value_proxy=x.get("enterprise_value"),
                  limitations=["lagged_share_count", "annual_USD_not_TTM", "identified_debt_only",
                               "exclude_noncontrolling_interests_and_preferred_claims"],
                  invalidation=["new_filing", "change_in_capital_structure", "material_cash_flow_change"])
    if x.get("fcf",0) <= 0:
        output["limitations"].append("nonpositive_or_missing_cash_flow_no_perpetuity")
        return output
    if sector == "Financial Services" and "interest" not in x:
        output["limitations"].append("financial_business_review_required")
        return output
    required = ("price","shares","interest","debt","tax","pretax","fcff_proxy","cash")
    missing = [name for name in required if name not in x]
    beta = risk.get("checks",{}).get("beta",{}).get("value")
    market = risk.get("benchmark_annualized")
    if missing or beta is None or market is None:
        output["missing_dcf"] = missing + (["benchmark_or_beta"] if beta is None or market is None else [])
        return output
    rf = risk["assumptions"]["annual_rf"]
    output["inputs"] = dict(annual_rate_proxy=rf, beta=beta, annual_benchmark=market, terminal_growth=0.,
                            years=5, **{k:x[k] for k in required})
    output["limitations"].extend(["historical_benchmark_as_CAPM_sensitivity_only",
                                  "flat_nominal_terminal_cash", "constant_discount_rate"])
    if market <= rf:
        output["limitations"].append("nonpositive_observed_market_premium")
        return output
    try:
        w = dual.capital(x["price"],x["shares"],x["interest"],x["debt"],rf,beta,market,x["tax"],x["pretax"])
        output["wacc"] = w
        if w["status"] != "MATCH" or w["value"] <= 0:
            return output
        k, cash = w["value"], x["fcff_proxy"]
        # Anchor a flat nominal base. Use observed absolute one-year variation as a stress, not a forecast.
        rates = [abs(new["fcff_proxy"]/old["fcff_proxy"]-1) for new,old in zip(history,history[1:])
                 if min(new.get("fcff_proxy",0), old.get("fcff_proxy",0))>0]
        output["growth_stress_sample"] = rates
        scenarios = {"flat":0.}
        if rates and 0 < median(rates) < 1:
            scenarios.update(down=-median(rates), up=median(rates))
        estimates = {}
        for key,growth in scenarios.items():
            pv = dcf_path(cash,[growth]*5,k,0.,cash_flow="FCFF",discount_basis="WACC",
                          cash_units="nominal",rate_units="nominal")
            eq, unit = bridge(pv["value"], x["cash"], x["debt"], x["shares"])
            estimates[key] = dict(growth=growth,enterprise=pv["value"],equity=eq,per_share=unit,
                                  terminal_fraction=pv["discounted_terminal"]/pv["value"])
        output.update(method="historical_FCFF_sensitivity", scenarios=estimates,
                      dcf=dual.discount(cash,0.,k,0.,5))
        output["rate_sensitivity_per_share"] = {
            str(shift): bridge(dcf(cash,0.,k+shift,0.)[0],x["cash"],x["debt"],x["shares"])[1]
            for shift in (-.01,.01) if k+shift>0}
        if x.get("fcfe_proxy",0)>0:
            ke = rf+beta*(market-rf)
            output["flat_fcfe_equity"] = dcf_path(x["fcfe_proxy"],[0.]*5,ke,0.,
                cash_flow="FCFE",discount_basis="cost_of_equity",cash_units="nominal",rate_units="nominal")["value"]
        output["implied_growth"] = implied_growth(cash,x["enterprise_value"],k,0.,years=5)
        if output["implied_growth"] is None:
            output["limitations"].append("no_root_in_bracket")
    except (ValueError, ArithmeticError, RuntimeError) as exc:
        output["limitations"].append("inadmissible_cost_or_unstable_discount:"+type(exc).__name__)
    return output


def equity_grid(fields, scenario):
    """Apply caller-supplied nominal annual sensitivities to an equity cash proxy."""
    cash, shares = fields.get("fcfe_proxy"), fields.get("shares")
    if not cash or cash <= 0 or not shares or shares <= 0:
        return {"status": "INSUFFICIENT_DATA"}
    years, terminal = scenario["years"], scenario["terminal"]
    rates, growth = scenario["equity_costs"], scenario["growth"]
    if (type(years) is not int or not 1 <= years <= 100 or not 1 <= len(rates) <= 20
            or not 1 <= len(growth) <= 20):
        raise ValueError("invalid scenario dimensions")
    grid = []
    for rate in rates:
        row = []
        for g in growth:
            pv = dcf_path(cash, [g]*years, rate, terminal, cash_flow="FCFE",
                          discount_basis="cost_of_equity", cash_units="nominal", rate_units="nominal")
            row.append(pv["value"] / shares)
        grid.append(row)
    return dict(status="SUCCESS", assumptions=scenario, usd_per_share=grid,
                cash_proxy=cash, shares=shares, basis="FCF plus net long-term issuance",
                implied_growth=[implied_growth(cash, fields["market_cap"], rate, terminal, years=years)
                                if fields.get("market_cap") else None for rate in rates])


def analyze(db, ticker, cfg, benchmark, rate_row):
    rate = rate_row["payload"]["value"] if rate_row else None
    quote, request = quote_window(db,ticker,cfg,rate)
    profile = next((r["payload"] for r in rows(db,"companies",ticker,5) if r["entity_key"]=="profile"),{})
    risk = dict(status="INSUFFICIENT_DATA",reason="missing prices, rate, actions or common benchmark")
    if request and benchmark:
        try:
            risk = dual.market(request,benchmark)
        except (ValueError,ArithmeticError) as exc:
            risk["reason"] = str(exc)
    if rate_row:
        risk["rate_source"] = dict(series=rate_row["ticker"], date=rate_row["event_at"],
                                   source=rate_row["source"], convention="constant end-window yield proxy")
    annual, shares, quarter = fiscal(db,ticker)
    missing = []
    agreement = reconcile(db,ticker,quote)
    if quote is None:
        missing.append("prices")
    elif quote["volume"] is None:
        missing.append("volume")
    if agreement.get("status")=="LIMITED":
        missing.append("price_rounding_discrepancy")
    if not risk.get("checks"):
        missing.append("aligned_risk")
    if quote and date.fromisoformat(quote["date"]) < date.fromisoformat(cfg.get("as_of",now()[:10]))-timedelta(days=5):
        missing.append("recent_quote")
    if not annual and ticker != cfg["benchmark"]:
        missing.append("annual_USD_10K")
    base = annual[0] if annual else {}
    history = [cash_fields(r["fields"]) for r in annual]
    x = history[0].copy() if history else {}
    if quote:
        x["price"] = quote["close"]
    if len(history)>1:
        for key in ("debt","assets","equity"):
            if all(key in r for r in history[:2]):
                x["avg_"+key] = (x[key]+history[1][key])/2
    if annual and shares and quote and shares["period"] <= quote["date"]:
        x["shares"] = shares["shares"]
        x["market_cap"] = x["price"]*x["shares"]
        if "equity" in x:
            x["book_per_share"] = x["equity"]/x["shares"]
        if "debt" in x and "cash" in x:
            x["enterprise_value"] = x["market_cap"]+x["debt"]-x["cash"]
    elif annual:
        missing.append("unambiguous_shares")
    metrics = dual.statements(x) if annual else {}
    valuation_result = valuation(x,risk,history,profile.get("sector")) if annual else dict(
        status="UNSUPPORTED",reason="ETF_or_no_comparable_USD_statements")
    scenario = cfg.get("equity_scenarios", {}).get(ticker)
    if annual and scenario and ticker != cfg["benchmark"]:
        try:
            valuation_result["equity_grid"] = equity_grid(x, scenario)
        except (ValueError, KeyError, ArithmeticError, TypeError):
            valuation_result["equity_grid"] = dict(status="INVALID_INPUT")
    event_rows = rows(db,"events",ticker,40)
    if not event_rows:
        missing.append("events")
    if annual:
        missing += [field for field in ("revenue","income","capex","cfo","interest","debt","cash","da",
                                        "repurchases","dividends","fcfe_proxy") if field not in x]
    errors = {r["name"].split("/")[0]: r["error"] for r in db.execute(
        "SELECT name,error FROM schedules WHERE name LIKE ? AND error IS NOT NULL",("%/"+ticker,))}
    changes = {k:x[k]-history[1][k] for k in ("cfo","income","revenue","debt","fcf")
               if len(history)>1 and k in x and k in history[1]}
    newest = max([r["published_at"] for r in event_rows
                  if r["payload"]["event_type"] in ("10-K","10-Q","20-F","10-K/A","10-Q/A")],default=None)
    if newest and newest[:10] > max(base.get("filed",""),(quarter or {}).get("filed","")):
        missing.append("new_filing_not_in_financials")
    return dict(ticker=ticker, company=cfg["companies"][ticker], industry=profile.get("industry"),
                status="PARTIAL" if quote or event_rows or annual else "FAILED",data_quality="LIMITED",
                missing=missing, provider_errors=errors, quote=quote, price_reconciliation=agreement,
                field_inputs=x, fiscal_period=base.get("period"),
                filed=base.get("filed"), accession=base.get("accession"), tags=base.get("tags"),
                latest_quarter=quarter, share_record=shares, annual_changes=changes, risk=risk,
                valuation=valuation_result, metrics=metrics, event_count=len(rows(db,"events",ticker,1000)),
                recent_event_ids=[r["entity_key"] for r in event_rows],
                limitations=["single_market_upstream","no_independent_quote_authentication",
                             "current_snapshot_only", "financial_coverage_incomplete", "no_forecast"])


def publish(db, cfg):
    rates = rows(db,"macro_data","US3M")
    rate = rates[0] if rates else None
    _, benchmark = quote_window(db,cfg["benchmark"],cfg,rate["payload"]["value"] if rate else None)
    batch = {}
    for ticker in cfg["companies"]:
        try:
            batch[ticker] = analyze(db,ticker,cfg,benchmark,rate)
        except (ValueError, TypeError, ArithmeticError, KeyError, IndexError) as exc:
            batch[ticker] = dict(ticker=ticker,status="FAILED",error=type(exc).__name__)
    for ticker,snap in batch.items():
        at = now()
        if snap["status"] != "FAILED":
            peers = {k:s["metrics"]["ps"]["value"] for k,s in batch.items() if k!=ticker and
                     snap["industry"] and s.get("industry")==snap["industry"] and s.get("metrics",{}).get("ps",{}).get("value")}
            v = snap["valuation"]
            v["same_industry_ps"] = peers
            x = snap["field_inputs"]
            if peers and x.get("revenue",0)>0 and x.get("shares",0)>0:
                v["peer_ps_equivalent_per_share"] = median(peers.values())*x["revenue"]/x["shares"]
                if v.get("market_cap_proxy") and len(peers)>=2:
                    v["required_sales_at_peer_median"] = v["market_cap_proxy"]/median(peers.values())
                    v["implied_sales_multiple"] = v["required_sales_at_peer_median"]/x["revenue"]
                v["peer_limitation"] = "watchlist peers differ in growth, scale and fiscal dates"
            checks = {**snap["risk"].get("checks",{}), **{k:v[k] for k in ("wacc","dcf") if k in v}}
            basis = dict(quote=(snap["quote"] or {}).get("date"), fiscal_period=snap["fiscal_period"],
                         accession=snap["accession"], share_record=snap["share_record"],
                         annual_inputs=x, risk_digest=snap["risk"].get("input_digest"),
                         toolkit=dual.TOOLKIT, benchmark=cfg["benchmark"])
            for table,payload in (("verification_results",checks),("valuations",v),
                                  ("financial_metrics",snap["metrics"])):
                if payload:
                    append(db,table,ticker,"current",dict(inputs=basis,results=payload),
                           "local calculation",computed=at)
        append(db,"research_snapshots",ticker,"snapshot",dict(snap,snapshot_day=at[:10]),
               "local snapshot",computed=at,quality="MISSING" if snap["status"]=="FAILED" else "LIMITED")
    return {k:v["status"] for k,v in batch.items()}
