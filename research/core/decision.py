"""Source-checkout compatibility for the historical decision study."""


def __getattr__(name):
    if name in {"CUTOFF", "RISK_RESERVES", "compare_risk_reserves", "screen", "evaluate"}:
        from research.legacy import replay
        return getattr(replay, name)
    raise AttributeError(name)
