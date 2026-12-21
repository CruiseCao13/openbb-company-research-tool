"""Fixed EXP-002 assumptions and veto policy, retained for exact replay."""
import math

import numpy as np
import pandas as pd

from research.core.finance import dcf, wacc


def scenarios(cash, tax):
    rows = {}
    for label, g, ke, t in [("low", .02, .115, .015), ("central", .07, .095, .025),
                            ("high", .12, .075, .035)]:
        k = wacc(ke, .05, .10, tax)
        ev, tv = dcf(cash, g, k, t)
        rows[label] = dict(growth=g, wacc=k, terminal_growth=t, ev=float(ev),
                           pv_terminal=float(tv), terminal_share=float(tv / ev))
    rng = np.random.default_rng(20241231)
    g, ke, t = [rng.triangular(*bounds, size=20000) for bounds in
                [(.02, .07, .12), (.075, .095, .115), (.015, .025, .035)]]
    k = wacc(ke, .05, .1, tax)
    ev, _ = dcf(cash, g, k, t)
    grid = [{"wacc": a, "terminal": b, "ev": float(dcf(cash, .07, a, b)[0])}
            for a in (.075, .09, .105) for b in (.015, .025, .035)]
    return dict(scenarios=rows, sensitivity=grid,
                simulated_ev_p05_p50_p95=np.quantile(ev, [.05, .5, .95]).tolist()), pd.DataFrame(
                    dict(g=g, k=k, t=t, ev=ev))


def veto(weights, es, *, evidence, model, liquidity, opportunity):
    """Negative research screen only. Illustrative limits, no positive permission."""
    reasons = ["execution_disabled"]
    for label, ok in [("evidence", evidence), ("model_uncertainty", model),
                      ("liquidity", liquidity), ("opportunity_cost", opportunity)]:
        if ok is not True:
            reasons.append(label)
    def valid(x):
        return type(x) in (float, int) and math.isfinite(x)
    if not weights or not all(valid(x) and 0 <= x <= .30 for x in weights) or sum(weights) > 1:
        reasons.append("weight_limits")
    if not valid(es) or es > .03:
        reasons.append("tail_risk")
    return dict(action="NO_ACTION", blockers=reasons, execution_allowed=False)
