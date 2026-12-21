# EXP-004 v1 | decision experiment

Parent 1b4349f. Freeze before computing EXP-004 outcomes. Preserve EXP-003.
No tuning. 2020–22 warmup, 2023–24 previously seen replay only. Keep 2027
untouched for prospective testing pending fresh vintages and independent
price/action verification. Never route orders or infer authorization.

At each month end retain names with positive trailing 126-session total
return and individual daily ES95 at most 6%. At each close use last 126
synchronized sessions for all sizing. Equal eligible targets, 25% each.
At next open reset fractional total-return index units to targets as a
fraction of combined post-fee NAV. This idealized simultaneous auction
assumes exact fills. Start USD 100000, no interest, long only, 10 bp each
side, include initial cost, mark final holdings without liquidation.
Observe passive overnight, intraday and updated-estimate breaches
separately. Correct at the next scheduled open. Reject invalid inputs
and any post-fill breach. No substitute for real execution controls.

All admissible targets: 25% per name, 75% gross, 1.5% daily joint
historical ES95 and 1.5% sum of weighted nonnegative standalone ES95.
Worst stress loss <= 15% of NAV across a common 20% fall and each
single name falling 40% while peers fall 10%. Scale proportionally.

Primary contrast: active against equally allocated three-name basket
at identical ex ante joint ES. Secondary: same gross exposure. Where
necessary reduce BOTH paired arms to the highest common feasible level.
Include cash and a fixed 25% each target subject to the same limits.
Report realized risk, exposure, drift and fees. Decompose compounded
differences by daily market, exposure, name selection and cost terms.
Never fit reference weights to realized average exposure.

Diagnostic probabilities: trailing empirical next-session outcomes,
no fitted coefficients. Score positive-return events with Brier loss
against 0.5 and record magnitude errors. No claim of independent edge.
Kelly tests synthetic only: even payoff, true p 0.48/0.55, estimate bias
-0.05/0/+0.05, paired independent vs shared shocks and a rare 5x loss.
Compare cash, fixed 5%, full and half Kelly, and a conservative
drawdown-constrained rule. Macro observations and valuation diagnostics
are excluded from trading rules. No production approval in this study.
