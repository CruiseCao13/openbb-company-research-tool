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
