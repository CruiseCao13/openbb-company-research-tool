//! Presentation only. Policy and financial calculations live in Python.
use serde_json::Value;
const ARMS: [(&str, &str); 6] = [
    ("buy", "买入"),
    ("hold", "持有"),
    ("reduce", "减仓"),
    ("sell", "卖出"),
    ("wait", "等待"),
    ("market", "增配市场"),
];
fn s(v: &Value) -> &str {
    v.as_str().unwrap_or("—")
}
fn date(v: &Value) -> &str {
    s(v).get(..10).unwrap_or("—")
}
fn list(v: &Value) -> &[Value] {
    v.as_array().map(Vec::as_slice).unwrap_or_default()
}
fn number(v: &Value, k: f64, unit: &str) -> String {
    v.as_f64()
        .map(|x| format!("{:.2}{unit}", x * k))
        .unwrap_or_else(|| "—".into())
}
fn pct(v: &Value) -> String {
    number(v, 100., "%")
}
fn usd(v: &Value) -> String {
    number(v, 1., "")
}
fn bn(v: &Value) -> String {
    number(v, 1e-9, "")
}
fn bp(v: &Value) -> String {
    number(v, 1e4, "")
}
fn label(v: &Value) -> String {
    list(v)
        .iter()
        .filter_map(|x| ARMS.iter().find(|a| a.0 == s(x)).map(|a| a.1))
        .collect::<Vec<_>>()
        .join(" / ")
}
fn verdict(j: &Value) -> String {
    match s(&j["state"]) {
        "CONDITIONAL" => format!("条件偏好  {}", label(&j["preference"])),
        "ABSTAIN" => format!("排序不稳  ·  名义领先 {}", label(&j["nominal"])),
        "ALL_BLOCKED" => "全部被否决".into(),
        _ => format!("证据不足  ·  {}", s(&j["reason"])),
    }
}
struct Screen {
    out: String,
    width: usize,
    color: bool,
    verbose: bool,
}
impl Screen {
    fn line(&mut self, text: impl AsRef<str>) {
        self.paint(text.as_ref(), "0");
    }
    fn paint(&mut self, text: &str, style: &str) {
        let ansi = self.color && style != "0";
        if ansi {
            self.out.push_str(&format!("\x1b[{style}m"));
        }
        let mut column = 0;
        let cells = |c: char| if c as u32 >= 0x2e80 { 2 } else { 1 };
        for (i, part) in text.split("  ").enumerate() {
            let width = part.chars().map(cells).sum::<usize>();
            if i > 0 && column > 0 && column + 2 + width > self.width {
                self.out.push_str("\n  ");
                column = 2;
            } else if i > 0 {
                self.out.push_str("  ");
                column += 2;
            }
            for c in part.chars().filter(|c| !c.is_control()) {
                if column + cells(c) > self.width {
                    self.out.push_str("\n  ");
                    column = 2;
                }
                self.out.push(c);
                column += cells(c);
            }
        }
        if ansi {
            self.out.push_str("\x1b[0m");
        }
        self.out.push('\n');
    }
    fn section(&mut self, title: &str) {
        self.line("");
        self.paint(&format!("  ──  {title}"), "1;36");
    }
    fn doctor(&mut self, v: &Value) {
        let e = &v["environment"];
        self.paint(
            &format!(
                "  {}   Python {}   内核 {}",
                s(&e["health"]),
                s(&e["python"]),
                date(&v["engine"])
            ),
            "1",
        );
        for (key, name) in [
            ("python", "Python 版本"),
            ("packages", "研究依赖"),
            ("kernel", "固定版本研究内核"),
            ("sources", "原始来源清单"),
            ("ledger", "检查点账本"),
            ("annuals", "年报现金流"),
            ("prices", "历史行情"),
            ("actions", "股息与拆股事件"),
            ("holdings", "13F 持仓证据"),
            ("scores", "封存案例收益"),
        ] {
            let ok = e["checks"][key] == true;
            self.paint(
                &format!("  {}  {name}", if ok { " ✓ " } else { " × " }),
                if ok { "32" } else { "33" },
            );
        }
        self.line(if e["rscript"] == true {
            "   ✓   R 独立复核可用"
        } else {
            "   ·   未找到可选的 Rscript"
        });
        for name in list(&e["missing_packages"]) {
            self.line(format!("  缺少依赖   {}", s(name)));
        }
        self.line(format!(
            "  默认信号日  {}   ·   计算时复核文件摘要",
            s(&v["default_as_of"])
        ));
        self.line("  环境配置    RESEARCH_HOME / RESEARCH_PYTHON");
    }
    fn status(&mut self, a: &Value) {
        self.paint(
            &format!(
                "  {} 个检查点完成   ·   {} 待处理   ·   {} 失败",
                a["completed"],
                a["pending"],
                list(&a["failed"]).len()
            ),
            "1",
        );
        self.line("  账本快照，不能据此推断进程仍在运行");
        self.section("历史样本");
        self.line(format!(
            "  候选 {} 家   ·   计分 {} 家   ·   {} 个完整案例",
            a["candidate_firms"], a["firms"], a["outcomes"]
        ));
        self.line(format!(
            "  行动 {} 次   ·   对照 {} 个   ·   现金流配对 {}",
            a["actions"], a["selection_controls"], a["cash_pairs"]
        ));
        self.section("证据缺口");
        let clocks = &a["annual_clocks"];
        self.line(format!(
            "  原始年报时点   {} / {}     预算漏判   {}",
            clocks["originals_checked"], clocks["originals"], a["budget_misses"]
        ));
        self.line(format!(
            "  独立行情认证   {}     退市结算认证   {}",
            a["independent_certifications"], a["authenticated_exit_returns"]
        ));
        self.line(format!(
            "  科学验收       {}     独立 R 复核   {}",
            s(&a["scientific_review"]),
            s(&a["roster_r"])
        ));
    }
    fn market(&mut self, c: &Value) {
        let m = &c["market"];
        if m.is_null() {
            return;
        }
        let st = &m["risk"]["assets"]["stock"];
        let ex = &m["daily_excess"];
        let a = &m["activity"];
        self.section("市场与风险  /  126 个交易日");
        self.line(format!(
            "  含息收益 {}   基准 {}   年化波动 {}   最大回撤 {}",
            pct(&st["total"]),
            pct(&m["risk"]["assets"]["market"]["total"]),
            pct(&st["volatility"]),
            pct(&st["max_drawdown"])
        ));
        self.line(format!(
            "  单日 VaR95 {}   ES95 {}   20 日成交额中位数 {} B",
            pct(&st["var95"]),
            pct(&st["es95"]),
            bn(&a["turnover_proxy20"])
        ));
        self.line(format!(
            "  日均超额 {} bp   HAC 95% 区间 [{}, {}] bp",
            bp(&ex["mean"]),
            bp(&ex["ci95"][0]),
            bp(&ex["ci95"][1])
        ));
        if self.verbose {
            self.line(format!(
                "  20 日含息收益 {}   成交额相对前 60 日 {} 倍",
                pct(&a["return20"]),
                usd(&a["activity_ratio"])
            ));
            self.line(format!(
                "  除息事件 {}   股价换算 ×{}   财报股数换算 ×{}",
                c["units"]["dividend_count"],
                usd(&c["units"]["price_multiplier"]),
                usd(&c["share_multiplier"])
            ));
        }
    }
    fn valuation(&mut self, c: &Value) {
        let e = &c["estimate"];
        if e.is_null() {
            return;
        }
        self.section("现金流  /  十亿美元");
        self.line(format!(
            "  财年末 {}    当时可用日 {}",
            date(&e["fiscal_end"]),
            date(&e["available_from"])
        ));
        self.line(format!(
            "  收入 {}    经营现金流 {}    资本开支 {}",
            bn(&e["revenue"]),
            bn(&e["cfo"]),
            bn(&e["capex"])
        ));
        self.line(format!(
            "  经营现金流减资本开支 {}    FY+2 预测 {}",
            bn(&e["cash_proxy"]),
            bn(&e["cash_forecast"])
        ));
        self.line(format!(
            "  FCFF {}    FCFE {}    净借款 {}",
            bn(&e["fcff"]),
            bn(&e["fcfe"]),
            bn(&e["net_borrowing"])
        ));
        self.section("估值  /  USD 每股");
        self.line(format!(
            "  增长假设 {}   WACC {}   股权成本 {}",
            pct(&e["growth"]),
            pct(&e["wacc"]),
            pct(&e["equity_cost"])
        ));
        if self.width >= 66 {
            self.line("  路径       P05       P50       P95     基准值    反推增长");
        }
        for name in ["fcff", "fcfe"] {
            let path = name.to_uppercase();
            let val = |key: &str| usd(&e[format!("{name}_{key}")]);
            let rate = pct(&e[format!("implied_growth_{name}")]);
            if e[format!("{name}_status")] != "priced" {
                self.line(format!(
                    "  {path}   缺失  ·  {}",
                    s(&e[format!("{name}_status")])
                ));
            } else if self.width >= 66 {
                self.line(format!(
                    "  {path} {:>9} {:>9} {:>9}   {:>8}    {:>8}",
                    val("p05"),
                    val("p50"),
                    val("p95"),
                    val("per_share"),
                    rate
                ));
            } else {
                self.line(format!("  {path}  中位 {}  隐含 {}", val("p50"), rate));
                self.line(format!("        P05 {}  P95 {}", val("p05"), val("p95")));
            }
        }
        if let Some(draws) = c["draws"].as_u64() {
            self.line(format!(
                "  {draws} 次模拟  ·  分位数描述假设情景，未作预测校准"
            ));
        }
        if self.verbose {
            for row in list(&c["scenarios"]) {
                self.line(format!(
                    "  {} {:<4}  终值占比 {:>8}    每股 {}",
                    s(&row["path"]),
                    s(&row["scenario"]),
                    pct(&row["terminal_fraction"]),
                    usd(&row["per_share"])
                ));
            }
        }
    }
    fn thesis(&mut self, c: &Value) {
        let e = &c["record"]["evidence"];
        for path in list(&e["bounded_paths"]) {
            let name = s(path);
            let flag = |group: &str, end: &str| {
                list(&e[group])
                    .iter()
                    .any(|v| s(v) == format!("{name}_{end}"))
            };
            let text = if flag("against_ownership", "price_above_assumed_interval") {
                "收盘价高于 P95，估值不支持加仓"
            } else if flag("for_ownership", "price_below_assumed_interval") {
                "收盘价低于 P05，存在情景折价"
            } else {
                "收盘价在情景区间内"
            };
            let growth = if flag("against_ownership", "required_growth_above_assumption") {
                "，隐含增长偏高"
            } else {
                ""
            };
            self.line(format!("  {}  {text}{growth}", name.to_uppercase()));
        }
    }
    fn decision(&mut self, c: &Value) {
        let r = &c["record"];
        if r.is_null() {
            return;
        }
        self.section("六种行动  /  21 个交易日");
        self.line(format!(
            "  {} → {}    起始个股 10%   现金 90%",
            date(&r["as_of"]),
            date(&r["horizon_end"])
        ));
        self.line("  六段情景等权，亏损概率未经校准。  单边成本 10 bp。");
        self.line(format!(
            "  示例本金 USD {}   现金底线 {}   组合 ES 上限 {}",
            c["budgets"]["nav_usd"],
            c["budgets"]["cash_reserve_usd"],
            pct(&c["budgets"]["max_joint_es"])
        ));
        let wide = self.width >= 80;
        if wide {
            self.line(
                "  行动      净收益%   效用bp    亏损%     ES%   压力%  成本bp  机会bp   审查",
            );
        }
        for (name, display) in ARMS {
            let a = &r["alternatives"][name];
            let vetos = list(&a["hard_vetoes"]);
            let gate = if vetos.is_empty() {
                "可比"
            } else if vetos
                .iter()
                .any(|k| s(k).contains("es_contribution") || s(k).contains("all_in:"))
            {
                "超预算"
            } else {
                "否决"
            };
            let es = &a["all_in_loss"]["joint_es"];
            let worst = a["all_in_loss"]["stress_loss"]
                .as_object()
                .and_then(|x| x.values().filter_map(|v| v.as_f64()).max_by(f64::total_cmp))
                .map(Value::from)
                .unwrap_or(Value::Null);
            let net = &a["expected_return"];
            let log = bp(&a["expected_log_utility"]);
            let loss = &a["assumed_loss_mass"];
            let cost = bp(&a["funding"]["assumed_cost"]);
            let opp = bp(&a["opportunity_cost"]);
            if wide {
                let p = |v: &Value| number(v, 100., "");
                let space = if name == "market" { "" } else { "    " };
                self.line(format!(
                    "  {display}{space} {:>8} {:>8} {:>8} {:>7} {:>7} {:>7} {:>7}   {gate}",
                    p(net),
                    log,
                    p(loss),
                    p(es),
                    p(&worst),
                    cost,
                    opp
                ));
            } else {
                self.line(format!("  {display}  {}  效用 {log} bp  {gate}", pct(net)));
                self.line(format!(
                    "    亏损 {}   ES {}   压力 {}",
                    pct(loss),
                    pct(es),
                    pct(&worst)
                ));
                self.line(format!("    成本 {cost} bp   机会 {opp} bp"));
            }
            if self.verbose {
                for key in vetos {
                    self.line(format!("    × {}", s(key)));
                }
                for key in ["support", "against"] {
                    for arg in list(&a[key]) {
                        self.line(format!("    {key}  {}", s(arg)));
                    }
                }
            }
        }
        self.line("  效用为期望对数增值，机会成本相对增配市场。  持有与等待仓位相同。");
        if let Some(b) = r["alternatives"]["buy"]["budget_usage"]
            .as_object()
            .and_then(|m| {
                m.iter()
                    .find(|(k, _)| k.starts_with("all_in:contribution:provisional:"))
                    .map(|(_, v)| v)
            })
        {
            self.line(format!(
                "  买入后个股 ES 贡献 {}   预留后上限 {}   硬上限 {}",
                pct(&b["used"]),
                pct(&b["reserved_limit"]),
                pct(&b["limit"])
            ));
        }
        self.line("  独立优势未证实，禁止增加风险。详见 --verbose 或 --json。");
        if self.verbose {
            for key in list(&r["alternatives"]["wait"]["execution_blockers"]) {
                self.line(format!("  执行限制  {}", s(key)));
            }
        }
    }
    fn company(&mut self, c: &Value, task: &str) {
        let j = &c["judgment"];
        self.paint(
            &format!(
                "  {}   USD {}    {}",
                s(&c["ticker"]),
                usd(&c["price"]),
                verdict(j)
            ),
            "1;36",
        );
        if c["seal_match"] == true {
            self.line("  封存复核通过  ·  与原始六项比较完全一致");
        }
        match s(&j["reason"]) {
            "only_feasible_book" => self.line("  仅一组仓位满足约束，无法比较优势"),
            "ranking_sensitive_to_block_weights" => {
                self.line("  情景权重变化可能推翻排序，保留判断")
            }
            "robust_paired_utility" => {
                self.line(format!(
                    "  权重可移动 {}，效用仍领先",
                    pct(&j["probability_radius"])
                ));
                if self.verbose {
                    if let Some(bounds) = j["lower_log_gaps"].as_object() {
                        for (key, v) in bounds {
                            self.line(format!("  相对 {key} 的效用差下界  {} bp", bp(v)));
                        }
                    }
                }
            }
            _ => (),
        }
        self.thesis(c);
        let corrections = list(&c["units"]["corrections"]);
        if !corrections.is_empty() {
            self.paint(
                &format!("  注  按发行人公告修正 {} 笔零股息", corrections.len()),
                "33",
            );
        }
        if list(&c["record"]["evidence"]["auxiliary"])
            .iter()
            .any(|a| a == "capex_includes_intangibles")
        {
            self.line("  注  资本开支含无形资产购置");
        }
        if task != "decision" {
            self.valuation(c);
        }
        if task != "valuation" {
            self.market(c);
            self.decision(c);
        }
        if self.verbose {
            self.section("来源  /  仅供历史研究");
            self.line(format!("  10-K   {}", s(&c["estimate"]["accession"])));
            if !c["identity"].is_null() {
                self.line(format!(
                    "  13F    {} 家管理人，普通股映射待独立核实",
                    c["identity"]["managers"]
                ));
            }
            self.line(format!("  输入   {}", s(&c["record"]["input_sha256"])));
        }
    }
    fn compare(&mut self, items: &[Value]) {
        let wide = self.width >= 86;
        if wide {
            self.line("  代码       收盘价  FCFF 中位  FCFE 中位    126日     ES95    组合判断");
        }
        for c in items {
            let st = &c["market"]["risk"]["assets"]["stock"];
            let e = &c["estimate"];
            let v = verdict(&c["judgment"]);
            if wide && !e.is_null() {
                self.line(format!(
                    "  {:<7} {:>9} {:>10} {:>10} {:>9} {:>8}    {}",
                    s(&c["ticker"]),
                    usd(&c["price"]),
                    usd(&e["fcff_p50"]),
                    usd(&e["fcfe_p50"]),
                    pct(&st["total"]),
                    pct(&st["es95"]),
                    v
                ));
            } else {
                self.line(format!("  {}   {v}", s(&c["ticker"])));
                if !e.is_null() {
                    self.line(format!(
                        "    收盘 {}   ES95 {}",
                        usd(&c["price"]),
                        pct(&st["es95"])
                    ));
                    self.line(format!(
                        "    中位 FCFF {}  FCFE {}",
                        usd(&e["fcff_p50"]),
                        usd(&e["fcfe_p50"])
                    ));
                }
            }
            if self.verbose {
                self.thesis(c);
            }
        }
        self.line("  每股 USD  ·  126 日含息收益  ·  ES95 为单日尾部损失");
        self.line("  各自从 10% 仓位出发。估值区间与短期组合偏好可能相反。");
    }
    fn evaluation(&mut self, a: &Value) {
        self.paint(
            &format!(
                "  {}   ·   信号日判断   {}",
                s(&a["ticker"]),
                verdict(&a["judgment"])
            ),
            "1;36",
        );
        if let Some(why) = a["withheld"].as_str() {
            self.paint(&format!("  结果未计分  ·  {why}"), "33");
            return;
        }
        self.line(format!(
            "  封存复核一致    {} → {}",
            date(&a["record"]["as_of"]),
            date(&a["record"]["horizon_end"])
        ));
        self.section("21 日事后评价  /  含成本");
        if self.width >= 68 {
            self.line("  行动        预期净值变动   实际收益   误差 bp    对等待 bp   审查");
        }
        for (name, display) in ARMS {
            let r = &a["realized"][name];
            let space = if name == "market" { "" } else { "    " };
            let gate = if r["vetoed"] == true {
                "否决"
            } else {
                "可比"
            };
            if self.width >= 68 {
                self.line(format!(
                    "  {display}{space}      {:>9}   {:>9}   {:>8}   {:>10}   {gate}",
                    pct(&r["forecast"]),
                    pct(&r["net"]),
                    bp(&r["error"]),
                    bp(&r["versus_wait"])
                ));
            } else {
                self.line(format!(
                    "  {display}  实际 {}  预期 {}  {gate}",
                    pct(&r["net"]),
                    pct(&r["forecast"])
                ));
                self.line(format!(
                    "    误差 {} bp   对等待 {} bp",
                    bp(&r["error"]),
                    bp(&r["versus_wait"])
                ));
            }
            if self.verbose {
                for day in list(&r["miss_days"]) {
                    self.line(format!("    超出个股预算  {}", s(day)));
                }
            }
        }
        self.line("  误差为实际减预期。事后收益未参与信号日判断。");
    }
    fn events(&mut self, a: &Value) {
        self.paint(
            &format!(
                "  {} 次漏判   ·   {} 个匹配对照位置",
                a["pairs"], a["control_slots"]
            ),
            "1;36",
        );
        self.line("  8-K 业绩披露  ·  申报与受理均完成后的下一个交易日可用");
        for (name, title) in [
            ("actual", "风险日"),
            ("placebo", "对照日  /  提前五个交易日"),
        ] {
            let r = &a[name];
            self.section(title);
            for (key, label) in [("cases", "漏判"), ("controls", "对照")] {
                let n = |k: &str| r[key][k].as_u64().unwrap_or(0);
                self.line(format!(
                    "  {label}   更早 {}   当日 {}   之后 {}   未知 {}   无对应项 {}",
                    n("earlier"),
                    n("same"),
                    n("later"),
                    n("unknown"),
                    n("none")
                ));
            }
            self.line(format!(
                "  可见比例差范围   [{}, {}] 个百分点",
                number(&r["bounds"][0], 100., ""),
                number(&r["bounds"][1], 100., "")
            ));
            if self.verbose {
                self.line(format!(
                    "  原始时点关联 {} 次  ·  镜像时点关联 {} 次",
                    r["primary_links"], r["provisional_links"]
                ));
            }
        }
        self.section("扣除对照日差值");
        self.line(format!(
            "  差值范围   [{}, {}] 个百分点",
            number(&a["difference_bounds"][0], 100., ""),
            number(&a["difference_bounds"][1], 100., "")
        ));
        self.line("  范围来自未知记录的两种极端归类。对照可能重复使用。");
        self.line("  申报时点与首次发布时点可能不同，不能据此推断因果。");
        if a["r_check"] == "VERIFIED" {
            self.paint("  ✓ R 复核了交易日归类及匹配差值", "32");
        }
    }
    fn backtest(&mut self, a: &Value) {
        self.paint(
            &format!(
                "  {} 个案例   ·   {} 家企业   ·   {} 个日期   ·   {} 个行动",
                a["observed"], a["issuers"], a["dates"], a["actions"]
            ),
            "1;36",
        );
        self.line(format!(
            "  {} → {}    封存 {}   行情冲突剔除 {}",
            s(&a["start"]),
            s(&a["end"]),
            a["sealed"],
            a["missing"]["material_return_conflict"]
        ));
        self.section("21 日净收益  /  日期等权");
        if self.width >= 64 {
            self.line("  行动          收益     相对等待 bp   亏损样本占比    否决数");
        }
        for (name, display) in ARMS {
            let r = &a["by_action"][name];
            if self.width < 64 {
                self.line(format!(
                    "  {display}  {}   对等待 {} bp",
                    pct(&r["net"]),
                    bp(&r["versus_wait"]["mean"])
                ));
                self.line(format!(
                    "    亏损占比 {}   否决 {} 次",
                    pct(&r["loss_fraction"]),
                    r["hard_vetoes"]
                ));
                continue;
            }
            let space = if name == "market" { "" } else { "    " };
            self.line(format!(
                "  {display}{space}  {:>8}    {:>10}      {:>9}     {:>5}",
                pct(&r["net"]),
                bp(&r["versus_wait"]["mean"]),
                pct(&r["loss_fraction"]),
                r["hard_vetoes"].to_string()
            ));
        }
        self.line("  含被否决的假设仓位，非可交易组合。");
        self.section("条件判断复盘");
        let p = &a["conditional"];
        if !p.is_null() {
            let d = &p["versus_wait"];
            self.line(format!(
                "  {} 次有偏好   ·   {} 次排序不稳   ·   {} 个偏好日期",
                p["n"], a["states"]["ABSTAIN"], p["dates"]
            ));
            self.line(format!(
                "  相对等待 {} bp    相对增配市场 {} bp",
                bp(&d["mean"]),
                bp(&p["versus_market"])
            ));
            self.line(format!(
                "  对等待的差值  HAC 95% 区间 [{}, {}] bp",
                bp(&d["ci95"][0]),
                bp(&d["ci95"][1])
            ));
        }
        self.line(format!(
            "  预算内持有 {} 次，事后漏判 {} 次，其中 {} 次邻近业绩披露",
            a["compliant_holds"], a["budget_misses"], a["event_details"]["results_item"]
        ));
        self.paint("  样本经筛选，披露关联不代表因果。未验证样本外优势。", "33");
        if a["r_check"] == "VERIFIED" {
            self.paint("  ✓ R 独立复核通过  ·  净收益、效用与 36 种权重调整", "32");
        }
        if self.verbose {
            self.line(format!("  逐笔净收益最大绝对误差  {}", a["max_net_error"]));
            self.line(format!("  偏好次数  {}", a["preferences"]));
        }
    }
}
pub(crate) fn render(v: &Value, width: usize, color: bool, verbose: bool) -> String {
    let mut ui = Screen {
        out: String::new(),
        width,
        color,
        verbose,
    };
    let task = s(&v["command"]);
    let asof = v["as_of"].as_str().unwrap_or("离线");
    let title = match task {
        "doctor" => "环境诊断",
        "status" => "研究状态",
        "events" => "披露时点",
        "backtest" => "历史回测",
        "compare" => "企业对照",
        "valuation" => "企业估值",
        "decision" => "行动比较",
        "replay" => "封存复核",
        _ => "公司研究",
    };
    ui.paint(&format!("  OPENBB   /   {title}    {asof}"), "1;36");
    ui.paint(&"─".repeat(width), "2");
    match task {
        "doctor" => ui.doctor(v),
        "status" => ui.status(&v["status"]),
        "events" => ui.events(&v["events"]),
        "backtest" if v["evaluation"].is_object() => ui.evaluation(&v["evaluation"]),
        "backtest" => ui.backtest(&v["backtest"]),
        "compare" => ui.compare(list(&v["companies"])),
        _ => ui.company(&v["companies"][0], task),
    }
    ui.line("");
    ui.paint("  历史 USD  ·  无实时行情  ·  执行关闭", "2");
    ui.out
}
