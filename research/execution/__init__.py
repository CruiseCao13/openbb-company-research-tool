"""Accounting for offline alternatives. There is no order or broker interface."""
from math import fsum, isfinite


def funding(current, target, one_way_bps):
    """Pre-cost weights in units of current NAV. Cash pays both sides' assumed cost."""
    if current.keys() != target.keys() or not 0 <= one_way_bps < 10000:
        raise ValueError("inconsistent funding inputs")
    for weights in (current, target):
        if not all(isfinite(v) and 0 <= v <= 1 for v in weights.values()):
            raise ValueError("invalid exposure")
        if fsum(weights.values()) > 1:
            raise ValueError("unfunded exposure")
    turnover = fsum(abs(target[k] - current[k]) for k in target)
    drag = turnover * one_way_bps / 10000
    cash = 1 - fsum(target.values()) - drag
    if cash < 0 or drag >= 1:
        raise ValueError("insufficient cash after assumed costs")
    return dict(turnover=turnover, assumed_cost=drag, residual_cash=cash,
                post_cost_weights={k: w / (1 - drag) for k, w in target.items()})


def outcome(record, *, observed_on, holding_end, asset_returns, cash_return):
    """Attach a separately dated historical outcome to a frozen comparison.

    Complete same-horizon simple total returns only, including all distributions
    and any terminal proceeds. No reinvestment across names or assumed fills.
    """
    from datetime import date

    if not (date.fromisoformat(record["as_of"]) < date.fromisoformat(holding_end)
            <= date.fromisoformat(observed_on)) or holding_end != record["horizon_end"]:
        raise ValueError("unavailable or misaligned outcome")
    if set(record["assets"]) != set(asset_returns) or not all(
        isinstance(v, (float, int)) and not isinstance(v, bool) and isfinite(v) and v >= -1
        for v in [cash_return, *asset_returns.values()]
    ):
        raise ValueError("complete finite returns required")
    results = {}
    for name, item in record["alternatives"].items():
        if item["expected_return"] is None:
            continue
        net = mark(item["weights"], item["funding"], asset_returns, cash_return)
        results[name] = dict(net=net, error=net - item["expected_return"])
    if "market" in results:
        for item in results.values():
            gap = results["market"]["net"] - item["net"]
            item.update(market_gap=gap, market_shortfall=max(gap, 0.), relative_gain=max(-gap, 0.))
    return dict(action="NO_ACTION", input_sha256=record["input_sha256"],
                observed_on=observed_on, holding_end=holding_end, outcomes=results)


def mark(target, ledger, asset_returns, cash_return):
    return (fsum(w * asset_returns[k] for k, w in target.items())
            + ledger["residual_cash"] * cash_return - ledger["assumed_cost"])
