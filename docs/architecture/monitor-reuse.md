# Research monitor dependency review

The installed base stays offline. These additions are confined to an optional monitor environment. They do not grant data redistribution rights.

| Reviewed source | Pin and license | Scope and alternative |
| --- | --- | --- |
| [FinanceToolkit](https://pypi.org/project/financetoolkit/2.1.4/) | 2.1.4 MIT | Local model functions on normalized arrays. 2.4.5 requires pandas 3, outside the existing pandas 2 contract. Compare against the existing Python kernel and R. No FMP access or Toolkit controllers. |
| [Python MCP SDK](https://github.com/modelcontextprotocol/python-sdk) | 1.30.0 MIT | Local stdio tools and actual SDK client. Prefer the SDK over manual JSON-RPC framing. No remote listener. |
| [DuckDB](https://duckdb.org/) | 1.4.3 MIT | Existing bounded Parquet scan. Standard-library SQLite for persistence. |
| [exchange calendars](https://github.com/gerrymanoim/exchange_calendars) | 4.11.1 Apache-2.0 | Existing XNYS session validation, no weekday guess. |

Install upstream distributions with their licenses intact. No third-party source is vendored. Check input basis, alignment and provider terms independently of package licensing.

PyYAML 6.0.3 (MIT) is needed by the FinanceToolkit 2.1.4 portfolio import, even for the low-level model API. Its distribution omits this unconditional requirement. Pin the [parser](https://pypi.org/project/PyYAML/6.0.3/) explicitly instead of modifying upstream modules.

## Scope of upstream review

- Reviewed the model functions in the installed Toolkit distribution, including intrinsic value, profitability, WACC, drawdown and historic CVaR, plus the Python MCP SDK client and server. The SDK needs typed dictionary outputs for structured responses. The [OpenBB Yahoo provider](https://github.com/OpenBB-finance/OpenBB/tree/develop/openbb_platform/providers/yfinance) remains optional. A connector that routes to the same source cannot increase independence. No OpenBB Platform source is copied or bundled.
- [GammaSig](https://gammasig.com/ai) and [Vigil](https://trustvigil.com/) describe external research interfaces, monitoring and evidence records. Reviewed their public product surfaces. No reusable implementation or source license for those commercial products was established. No private API is invoked.
- Reviewed [Alpha Bazaar methodology](https://www.alphabazaar.ai/arena/methodology) and its [published data repository](https://github.com/alphabazaar/ai-stock-league) for evaluation concepts. No league data, proprietary scoring implementation or branding is imported. The time window and equal-exposure controls here are specified independently.
- The existing NumPy, pandas, SciPy and base R implementations remain the calculation and reference layers. No change to the historical statistical protocols or Rust orchestration. NumPy and pandas are required even without monitor extras. The optional research environment used NumPy 2.3.5, SciPy 1.17.0 and pandas 2.2.3. Keep provider captures, retrieval metadata and decision logs local. Rights for public market data must be reviewed separately before redistribution.
