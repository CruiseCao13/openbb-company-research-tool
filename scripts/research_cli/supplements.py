"""Narrow, auditable statement supplements. Values in millions of USD, no disk edits."""
from inputs import check

# Net cash proceeds less explicit repayments, not differences in debt balances.
# Microsoft excludes the exchange premium. NVIDIA excludes equipment financing.
ANNUALS = {
    ("MSFT", "0000789019", "0001564590-21-039151", "2021-06-30"): (
        "https://www.sec.gov/Archives/edgar/data/789019/000156459021039151/msft-10k_20210630.htm",
        dict(pretax=71102, gross_debt=8072 + 50074, net_borrowing=-3750),
        3749 + 59578,
    ),
    ("AAPL", "0000320193", "0000320193-21-000105", "2021-09-25"): (
        "https://www.sec.gov/Archives/edgar/data/320193/000032019321000105/aapl-20210925.htm",
        dict(gross_debt=6000 + 9613 + 109106, net_borrowing=20393 - 8750 + 1022),
        4996 + 8773 + 98667,
    ),
    ("NVDA", "0001045810", "0001045810-21-000010", "2021-01-31"): (
        "https://www.sec.gov/Archives/edgar/data/1045810/000104581021000010/nvda-20210131.htm",
        dict(pretax=4409, gross_debt=999 + 5964, net_borrowing=4968),
        1991,
    ),
}
# Keyed by ex date in the archive. Issuer corroborates cash and record date.
DIVIDENDS = {
    "2020-12-03": (0.16, "https://nvidianews.nvidia.com/news/nvidia-announces-financial-results-for-third-quarter-fiscal-2021"),
    "2021-03-09": (0.16, "https://nvidianews.nvidia.com/news/nvidia-announces-financial-results-for-fourth-quarter-and-fiscal-2021"),
    "2021-06-09": (0.16, "https://nvidianews.nvidia.com/news/nvidia-announces-financial-results-for-first-quarter-fiscal-2022"),
    "2021-08-31": (0.04, "https://nvidianews.nvidia.com/news/nvidia-announces-financial-results-for-second-quarter-fiscal-2022"),
}


def supplement(ticker, history):
    import pandas as pd

    last = history.iloc[-1]
    source = ANNUALS.get((ticker, last.cik, last.accession, str(last.fiscal_end.date())))
    if not source:
        return []
    url, current, previous = source
    log = []

    def add(index, field, value):
        amount = float(value * 1e6)
        existing = history.at[index, field]
        if pd.notna(existing):
            check(existing == amount, "Conflicting 10-K field: " + field)
            return
        history.at[index, field] = amount
        history.at[index, field + "_tag"] = "10-K statement / " + last.accession
        history.at[index, field + "_status"] = "derived"
        log.append(dict(source=url, field=field, value_usd=amount,
                        fiscal_end=str(history.at[index, "fiscal_end"].date())))

    for field, value in current.items():
        add(history.index[-1], field, value)
    if len(history) > 1:
        add(history.index[-2], "gross_debt", previous)
    if ticker == "NVDA":
        broad = {"2019-01-27": 600, "2020-01-26": 489, "2021-01-31": 1128}
        for index, end in history.fiscal_end.items():
            add(index, "capex", broad[str(end.date())])
    return log
