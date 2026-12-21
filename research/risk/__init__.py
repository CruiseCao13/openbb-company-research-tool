"""Risk policy and synthetic subproblem have separate dependencies."""


def __getattr__(name):
    if name in {"POLICY_VERSION", "assess_risk"}:
        from . import review
        return getattr(review, name)
    raise AttributeError(name)


__all__ = ["POLICY_VERSION", "assess_risk"]
