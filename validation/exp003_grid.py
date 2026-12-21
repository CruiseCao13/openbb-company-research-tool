"""Public deterministic grid for R. No quotes, API keys or private inputs."""

import csv
import itertools
import sys
from research.experiments.exp003.valuation import bridge
from research.finance import dcf

writer = csv.writer(sys.stdout)
writer.writerow(["growth", "wacc", "terminal", "unit"])
for g, k, t in itertools.product(
    [-0.08, 0, 0.08, 0.19, 0.25], [0.065, 0.09, 0.12], [0, 0.025, 0.04]
):
    ev, _ = dcf(76470910564.35378, g, k, t)
    writer.writerow([g, k, t, bridge(ev, 75543000000, 51630000000, 7469000000)[1]])

if len(sys.argv) > 1:
    import json
    from pathlib import Path
    import numpy as np
    from research.experiments.exp003.valuation import simulate

    src = (
        Path(__file__).resolve().parents[1] / "research/experiments/exp003/results.json"
    )
    model = json.loads(src.read_text())["msft"]
    f = np.array(list(model["fcff"].values()))
    g = f[1:] / f[:-1] - 1
    out = Path(sys.argv[1])
    out.mkdir(exist_ok=False)
    result = simulate(
        out,
        f[-1],
        model["liquid"],
        model["debt"],
        model["shares"],
        model["kd"],
        model["book_debt_weight"],
        model["tax"],
        min(g),
        np.median(g),
        max(g),
    )
    for key, row in result.items():
        np.testing.assert_allclose(
            row["p05_p50_p95"],
            model["scenario_dependence"][key]["p05_p50_p95"],
            rtol=1e-10,
        )
