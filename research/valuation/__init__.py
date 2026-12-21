"""Importing pure pricing functions does not load the historical panel."""


def __getattr__(name):
    if name == "evaluate":
        from .model import evaluate
        return evaluate
    raise AttributeError(name)


__all__ = ["evaluate"]
