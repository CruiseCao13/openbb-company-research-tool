# OpenBB Company Research Tool

![五个收盘时点的财富序列，累计收益 2%，最大回撤 −10%](docs/homepage/wealth.svg)

[English](README.md) · [公式手册](https://github.com/CruiseCao13/openbb-company-research-tool/blob/2f7b4635320231b27b7840a6c122426756480df2/docs/architecture/return-risk.md) · [独立 R 复算](https://github.com/CruiseCao13/openbb-company-research-tool/blob/2f7b4635320231b27b7840a6c122426756480df2/validation/return_risk.R) · [MCP 使用说明](https://github.com/CruiseCao13/openbb-company-research-tool/blob/2f7b4635320231b27b7840a6c122426756480df2/docs/architecture/research-monitor.md) · [MIT](LICENSE)

一个可以动手验证金融数学的开源学习项目。你可以手算一遍，再用 Python 和 R 分别复算，最后让 AI 解释差异。每一步都能查到输入、公式版本和限制。

> **版本提示**　`main` 保留 4.3.0 的[原有命令行](docs/cli_usage.md)。以下实验固定在 [PR #13](https://github.com/CruiseCao13/openbb-company-research-tool/pull/13) 的 [4.5.0 研究版本](https://github.com/CruiseCao13/openbb-company-research-tool/tree/2f7b4635320231b27b7840a6c122426756480df2)，其中包含 [PR #12](https://github.com/CruiseCao13/openbb-company-research-tool/pull/12) 的离线内核。两个研究分支均待审。

## 第一课　为什么股价从 100 跌到 50，持有人却赚了 2%？

从一股开始。第二天每股拆成两股，最后一天每股分红 1 美元，按收盘价再投资。以下为[可复算的合成样例](https://github.com/CruiseCao13/openbb-company-research-tool/blob/2f7b4635320231b27b7840a6c122426756480df2/examples/verify-returns.json)，忽略税费。

| 收盘时点 | 每股价格 | 持有财富 | 发生了什么 |
| --- | ---: | ---: | --- |
| 1 | 100 | 100 | 买入一股 |
| 2 | 50 | 100 | 拆股后持有两股 |
| 3 | 55 | 110 | 创出新高 |
| 4 | 49.50 | 99 | 从高点回撤 10% |
| 5 | 50 | 102 | 两股市值 100，加现金分红 2 |

累计收益为 `102 / 100 − 1 = 2%`。最大回撤为 `99 / 110 − 1 = −10%`。前者比较起点和终点，后者需要保留整条路径。

## 自己运行

在 macOS 或 Linux 上使用 Python 3.13。安装需要网络。计算本身可以离线运行，无需 API 密钥或私人数据库。

```sh
git clone --no-checkout https://github.com/CruiseCao13/openbb-company-research-tool.git openbb-lab
cd openbb-lab
git checkout --detach 2f7b4635320231b27b7840a6c122426756480df2
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install .
cresearch verify < examples/verify-returns.json
```

```python
import json
from pathlib import Path
from openbb_company_research_tool import verify_returns

request = json.loads(Path("examples/verify-returns.json").read_text())
result = verify_returns(request)
for name, claim in result["comparisons"].items():
    print(name, claim["status"], result["metrics"][name]["value"])
```

| 提交的判断 | 核验结果 | 解释 |
| --- | --- | --- |
| 总收益率 2% | `MATCH` | 持股数和股息均已计入 |
| 最大回撤 −5% | `MISMATCH` | 实际为 −10%，差 −5 个百分点 |
| Sharpe 1.52 | `DEFINITION_MISMATCH` | 提交值使用复合年增长率，内核使用算术超额收益 |

**试一试**　在 Python 示例中将最后一笔 `dividend` 改成 0，保留原始声明重新运行。先想一想，哪个结果会变，哪个不会变？

## 让 AI 复核一次计算

在同一个环境中运行 `python -m pip install ".[monitor]"`。将本地 MCP 客户端的命令设为该环境中 `openbb-research` 的绝对路径，参数为 `["mcp", "serve"]`。默认只读。取出样例 JSON 作为工具输入，无需先启动行情采集。

> 调用 `verify_calculation`，将原始 JSON 作为 `request`。分开列出数值不一致和定义不一致的指标，引用输入摘要，解释数据质量为何仍为 LIMITED。指出还缺哪些证据才能判断行情真实性。

查看[客户端调用示例](https://github.com/CruiseCao13/openbb-company-research-tool/blob/2f7b4635320231b27b7840a6c122426756480df2/validation/monitor/client.py)及[权限测试](https://github.com/CruiseCao13/openbb-company-research-tool/blob/2f7b4635320231b27b7840a6c122426756480df2/validation/monitor/test_mcp.py)。只有查询公司快照时才需要本地研究数据。模型解释计算结果，使用者负责判断。项目不执行交易。

## 继续研究

- [比较两种 DCF 的时间口径](https://github.com/CruiseCao13/openbb-company-research-tool/blob/2f7b4635320231b27b7840a6c122426756480df2/openbb_company_research_tool/monitor/dual.py) · 基期现金流应不应该折现？
- [重看历史实验](https://github.com/CruiseCao13/openbb-company-research-tool/blob/d9276ffc7991fffbf3510c5f5911ecdea4b2a248/README.md) · 保留早期架构、微软估值案例、负面结果与研究限制。
- [源码审计](https://github.com/CruiseCao13/openbb-company-research-tool/blob/2f7b4635320231b27b7840a6c122426756480df2/docs/architecture/kernel-audit.md) · 追溯不同分支里的数学定义与依赖。
