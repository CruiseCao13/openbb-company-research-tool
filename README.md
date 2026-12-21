# OpenBB Company Research Tool

On **main**, the Rust CLI runs Python data providers and produces company research reports. Build from the repository root with `cargo build --manifest-path research-rs/Cargo.toml --bin research-rs`, then run `research-rs/target/debug/research-rs --help`.

## Development preview · PR #4

The three figures below come from a separate research branch. The snapshot tools, financial experiments and risk preflight shown here are not included in main.

[Study notes](https://github.com/CruiseCao13/openbb-company-research-tool/blob/73613b5e1406ff029674828a0576dba5d569c5c5/research/experiments/README.first-us-dataset.md) · [Reproduce the study](#reproduce-the-study) · [Development CLI guide](https://github.com/CruiseCao13/openbb-company-research-tool/blob/73613b5e1406ff029674828a0576dba5d569c5c5/README.v5.md)

![Daily price drawdowns from 2020 through 2024. Apple reached −31.4%, Microsoft −37.6% and NVIDIA −66.4%.](docs/assets/experiment-001.png)

NVIDIA closed 66.4% below its previous peak on 14 October 2022. The calculation uses the highest close **within the sample**. Move the start date past that peak and the same fall can look smaller.

The [drawdown calculation](https://github.com/CruiseCao13/openbb-company-research-tool/blob/73613b5e1406ff029674828a0576dba5d569c5c5/scripts/research_math.py) runs on the full series before the chart is cropped. Each series contains 1,258 daily closes from Yahoo Finance via yfinance. Dividends are excluded.

## What was public at the time?

Apple’s fiscal year ended on 28 September 2024. The SEC accepted the annual report 34 days later. A backtest using that filing in October would have looked ahead.

![Calendar days from fiscal year end to SEC acceptance in 2024. Apple 34, Microsoft 30, NVIDIA 24.](docs/assets/research-architecture.png)

The [snapshot builder](https://github.com/CruiseCao13/openbb-company-research-tool/blob/73613b5e1406ff029674828a0576dba5d569c5c5/research/experiments/first_us_dataset.py) matches financial facts to filings by accession number and filters on acceptance time. The resulting 780 rows cover five selected accounting concepts. This is **not a full vintage point-in-time database**. Earlier earnings releases and every historical revision would need separate tracking.

## Which date belongs to a dividend?

For seven Microsoft distributions, the event in the price feed fell one day before the shareholder record date. In August 2024 the two dates coincided.

![Eight Microsoft dividends from November 2022 to August 2024. Seven one-day gaps and one same-day observation.](docs/assets/risk-preflight.png)

All eight amounts matched [Note 16 of Microsoft’s annual report](https://www.sec.gov/Archives/edgar/data/789019/000095017024087843/msft-20240630.htm). The [audit script](https://github.com/CruiseCao13/openbb-company-research-tool/blob/73613b5e1406ff029674828a0576dba5d569c5c5/research/experiments/msft_dividends.py) checks amounts only. Inferring every ex-dividend date by subtracting a day would get the last observation wrong.

## Reproduce the study

Use a separate checkout of the experiment revision. Run the following commands in the same shell.

```bash
git clone https://github.com/CruiseCao13/openbb-company-research-tool.git openbb-study-code
cd openbb-study-code
git checkout --detach 73613b5e1406ff029674828a0576dba5d569c5c5
python3.11 -m venv .venv
source .venv/bin/activate
```

Use Python 3.11 in a virtual environment. Set `SNAPSHOT` to a new directory outside the repository and supply your own contact for SEC requests.

```bash
python -m pip install -r requirements-research.txt
export SNAPSHOT="$HOME/openbb-study"
python research/experiments/first_us_dataset.py --out "$SNAPSHOT" \
  --user-agent "Your research project contact@example.com"
```

To replay an existing capture offline, set `SNAPSHOT` to its directory and run

```bash
python research/experiments/first_us_dataset.py --out "$SNAPSHOT" --replay
```

Replay checks input hashes and package versions, then writes Parquet files, `validation.json` and `decision_gate.json`. A fresh download can differ. The [figure script](https://github.com/CruiseCao13/openbb-company-research-tool/blob/73613b5e1406ff029674828a0576dba5d569c5c5/docs/assets/render_research_figures.py) requires Matplotlib and the original private EXP-001 snapshot. The repository includes the figures and source hashes only.

## Research limits

The [preflight check](https://github.com/CruiseCao13/openbb-company-research-tool/blob/73613b5e1406ff029674828a0576dba5d569c5c5/research/decision_gate.py) returns **BLOCKED / NO_ACTION** for all three companies. Comparing Yahoo’s response with yfinance checks the conversion, **not independent price confirmation**. The Nasdaq request returned no comparable prices. Complete total returns remain unverified.

The Rust CLI still supports company reports. This study runs separately. Paper execution is disabled and live trading is prohibited.

[Quantitative Research & Decision Science Engine roadmap](https://github.com/CruiseCao13/openbb-company-research-tool/blob/73613b5e1406ff029674828a0576dba5d569c5c5/docs/roadmap/research-and-decision-science.md) · [Contributor guidelines](https://github.com/CruiseCao13/openbb-company-research-tool/blob/73613b5e1406ff029674828a0576dba5d569c5c5/AGENTS.md) · [Earlier versions](https://github.com/CruiseCao13/openbb-company-research-tool/blob/73613b5e1406ff029674828a0576dba5d569c5c5/docs/history_v2_v4.md)

Independent research project. No affiliation with OpenBB. No investment advice.
