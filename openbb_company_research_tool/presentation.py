"""Render the fixed 2025 two-instrument exhibit from aggregate statistics only."""
import json
from pathlib import Path

from .figures import FIGURES


def report(d):
    stock, fund = d["AAPL"], d["SPY"]
    grid = stock["grid"]
    multiples = stock["multiples"]
    capital = stock["capital"]
    share = stock["share_record"]
    paired = d["paired_daily"]
    lines = [
        "# Apple and SPY | 2025",
        "",
        f'{d["start"]} through {d["end"]} · {d["returns"]} close-to-close observations · USD · '
        f'package {d["version"]} · formulas {d["formula"]}',
        "",
        "## Apple filings",
        "",
        "USD billions. Capital expenditure is a positive cash outlay. Debt includes commercial paper.",
        "",
        "| Fiscal end | Filed | Revenue | Net income | CFO | Capex | FCF | Cash | Debt |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for r in stock["statements_usd_bn"]:
        amounts = " | ".join(f"{r[k]:.3f}" for k in ("revenue","income","cfo","capex","fcf","cash","debt"))
        lines.append(f'| {r["period"]} | {r["filed"]} | {amounts} |')
    lines += ["", f'FY2025 operating margin was {multiples["operating_margin"]:.2%} and net margin '
              f'was {multiples["net_margin"]:.2%}. At year-end, market capitalization was approximately '
              f'USD {capital["market_cap"]/1e9:,.2f} billion and enterprise value was '
              f'USD {capital["enterprise_value"]/1e9:,.2f} billion, using {share["shares"]:,.0f} shares '
              f'as of {share["period"]}. P/E was {multiples["pe"]:.2f}×, P/B {multiples["pb"]:.2f}×, '
              f'P/S {multiples["ps"]:.2f}× and EV/EBITDA {multiples["ev_ebitda"]:.2f}×.',
              "", "## Conditional equity valuation", "",
              f'Cash flow after capex plus USD {capital["borrow"]/1e9:.3f} billion issued less '
              f'USD {capital["repay"]/1e9:.3f} billion repaid gives an equity proxy of '
              f'USD {grid["cash_proxy"]/1e9:.3f} billion. Only long-term borrowing flows are included. '
              'The capture lacks a usable interest expense field. No company WACC was estimated.',
              "", "USD per share by nominal cost of equity and annual growth over five years. "
              "The terminal growth assumption is 2%. The last column solves for growth at the observed equity value.",
              "", "| Cost | −2% | 0% | 4% | 8% | 12% | Implied growth |", "|---:|---:|---:|---:|---:|---:|---:|"]
    for k, values, g in zip(grid["assumptions"]["equity_costs"], grid["usd_per_share"], grid["implied_growth"]):
        lines.append(f"| {k:.0%} | " + " | ".join(f"{v:.2f}" for v in values) + f" | {g:.2%} |")
    lines += ["", "## Matched daily returns", "",
              "The benchmark is the SPY fund. Prices exclude distributions. Total returns reinvest at the ex-date close. "
              f'Annualization uses {d["annualization"]} periods and a constant {d["rate"]:.2%} annual yield proxy. '
              "Sortino uses a zero target. Tail measures are positive daily losses at 95% confidence.",
              "", "| Metric | AAPL | SPY |", "|---|---:|---:|",
              f'| Price return | {stock["price_return"]:.2%} | {fund["price_return"]:.2%} |']
    for key in ("total_return","annualized_return","volatility","max_drawdown","sharpe","sortino","var","expected_shortfall"):
        fmt = ".4f" if key in ("sharpe", "sortino") else ".2%"
        label = "VaR" if key == "var" else key.replace("_"," ").capitalize()
        lines.append(f"| {label} | " + " | ".join(format(a["checks"][key]["value"],fmt) for a in (stock,fund))+" |")
    for t in ("AAPL","SPY"):
        w, peak = d[t]["last_21"], d[t]["peak_vol"]
        lines += ["", f'{t} ended with a 21-session return of {w["total"]:.2%} and annualized volatility of '
                  f'{w["vol"]:.2%}. Rolling volatility peaked at {peak["vol"]:.2%} on {peak["date"]}.']
    lines += ["", f'A portfolio rebalanced daily to equal weights had {d["portfolio_vol"]:.2%} annualized volatility '
              'before costs. The paired mean daily return difference (AAPL less SPY) was '
              f'{paired["mean"]:.4%}, with a 95% t interval of {paired["ci95"][0]:.4%} to '
              f'{paired["ci95"][1]:.4%} and a two-sided p-value of {paired["p"]:.4f}. '
              'Serial dependence or volatility clustering can distort this interval.',
              "", "## Verification", "",
              f'Python {d["python"]} · R {d["r"]} · FinanceToolkit {d["toolkit"]}. '
              'Differences below are primary minus reference in unrounded decimal units. A dash means no R comparison.',
              "", "| Asset | Metric | Python | R difference | R status | Toolkit difference | Toolkit status |",
              "|---|---|---:|---:|---|---:|---|"]
    for t in ("AAPL","SPY"):
        for k, v in d[t]["checks"].items():
            delta = format(v["r_delta"],".3e") if "r" in v else "—"
            lines.append(f'| {t} | {k} | {v["value"]:.8g} | {delta} | {v.get("r_status","—")} | '
                         f'{v["difference"]:.3e} | {v["status"]} |')
    lines += ["", "SPY compared with itself is a control. The second risk contribution in that control "
              "refers to a split of one instrument. The AAPL row uses AAPL and SPY at equal weights. "
              "Toolkit uses negative-only deviation, interpolated VaR and a threshold tail average.",
              "", "## Sources and limits", "",
              "Yahoo Finance and Treasury series from the pinned market archive, with SEC Companyfacts "
              "from the XBRL archive. See the file hashes in examples/sources.json, assumptions in "
              "examples/window.json and per-instrument input digests in examples/study.json. "
              "The historical capture may contain revisions. The market series has a single upstream. "
              "Apple's share count is lagged and SPY event coverage is missing. "
              "All equity scenarios are sensitivities. No corporate valuation is applied to the ETF."]
    return "\n".join(lines)+"\n"


def render(command: str, source: Path, out: Path) -> dict:
    d = json.loads(source.read_text(encoding="utf-8"))
    if (d["start"], d["end"], d["returns"]) != ("2024-12-31","2025-12-31",250):
        raise ValueError("expected the 2025 paired study")
    files = {"study.md":report(d)} if command == "report" else {
        chart.__name__+".svg": chart(d) for chart in FIGURES}
    out.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        (out/name).write_text(content, encoding="utf-8")
    return {"status":"SUCCESS","files":sorted(files)}
