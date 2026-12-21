"""Pin EXP-001 snapshot and preserve its blocking gate."""

import json
from hashlib import sha256
import pandas as pd
import exchange_calendars as xc
from research.experiments.exp003.__main__ import VALID
from research.experiments.exp002 import PIN
from research.experiments.first_us_dataset import START, END, COMPANIES
from research.decision_gate import assess_snapshot


def inputs(root):
    def read(name, digest):
        raw = (root / name).read_bytes()
        if sha256(raw).hexdigest() != digest:
            raise ValueError(name)
        return json.loads(raw)

    sources = read("manifest.json", PIN)["sources"]

    def load(name):
        return read(name, sources[name]["sha256"])

    gate = assess_snapshot(
        read("validation.json", VALID),
        symbols=COMPANIES,
        manifest_sha256=PIN,
        validation_sha256=VALID,
    )
    if gate["execution_allowed"] is not False:
        raise ValueError("offline only")
    sessions = xc.get_calendar("XNAS").sessions_in_range(START, END)
    frames = {}
    for s in COMPANIES:
        frame = pd.DataFrame(load(s + "_sdk.json")).set_index("date")
        frame.index = pd.to_datetime(frame.index)
        if not frame.index.equals(sessions):
            raise ValueError("session mismatch")
        frames[s] = frame
    return frames, gate, load
