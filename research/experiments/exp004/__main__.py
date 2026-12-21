"""Run with SNAPSHOT NEW_OUTPUT [EXTERNAL]."""

from pathlib import Path
from hashlib import sha256
import json
import sys
import duckdb
from research.experiments.exp003.vintages import build, history
from .inputs import inputs
from .study import replay
from .kelly import simulate
from .fundamentals import valuation
from .evidence import SOURCE, verify, macro, corroborate


def experiment(snapshot, out, external=None):
    frames, gate, load = inputs(snapshot)
    out.mkdir(exist_ok=False, parents=True)
    result = dict(
        protocol="045d62c",
        action="NO_ACTION",
        execution_allowed=False,
        prospective="untouched",
        preflight=gate,
        symbol_order=list(frames),
        replay=replay(frames, out),
        external_status="not supplied",
    )
    kelly = simulate()

    def save(name, data):
        (out / name).write_text(json.dumps(data, allow_nan=False, indent=2) + "\n")

    save("synthetic.json", kelly)
    save("results.json", result)
    if external is not None:
        verify(external)
        panel = macro(external, out)
        with duckdb.connect() as db:
            history(db, build(load, out))
            estimate = valuation(db, load, frames, external, panel)
        result.update(
            external_status="partial, daily quotes unverified",
            sources_digest=sha256(SOURCE.read_bytes()).hexdigest(),
            corroboration=corroborate(external, frames),
            valuation=estimate,
            macro=panel,
        )
        save("results.json", result)


if __name__ == "__main__":
    experiment(*map(Path, sys.argv[1:]))
