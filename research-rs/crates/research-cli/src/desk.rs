//! Offline transport. Never load a provider, dotenv file or report generator here.
use crate::{terminal, Commands};
use clap::Args;
use serde_json::{json, Value};
use std::env;
use std::io::{self, IsTerminal, Write};
use std::path::PathBuf;
use std::process::Command;

#[derive(Args)]
pub(crate) struct Options {
    /// 完整计算记录与来源，输出单个 JSON 对象
    #[arg(long)]
    json: bool,
    /// 包含证据、否决理由及详细参数
    #[arg(long, short)]
    verbose: bool,
    /// 禁用 ANSI 颜色，也支持 NO_COLOR
    #[arg(long)]
    no_color: bool,
    /// 列宽，低于 80 列自动切换为紧凑模式
    #[arg(long, value_parser = clap::value_parser!(u16).range(40..=240))]
    width: Option<u16>,
    /// 数据根目录，包含 raw 和 derived，与 state 目录相邻
    #[arg(long, value_name = "DIR")]
    data: Option<PathBuf>,
}

#[derive(Args)]
pub(crate) struct Events {
    /// 独立复核可用交易日和匹配差值
    #[arg(long)]
    verify_r: bool,
    #[command(flatten)]
    options: Options,
}

#[derive(Args)]
pub(crate) struct Backtest {
    /// 按股票和信号日期复核一例，省略时回测全部封存样本
    #[arg(requires = "as_of", conflicts_with = "verify_r")]
    ticker: Option<String>,
    #[arg(long, requires = "ticker", value_name = "YYYY-MM-DD")]
    as_of: Option<String>,
    /// 通过 R 独立复算效用、偏好与净收益
    #[arg(long)]
    verify_r: bool,
    #[command(flatten)]
    options: Options,
}

#[derive(Args)]
pub(crate) struct Single {
    ticker: String,
    /// 交易日收盘后，未指定时采用 2021-11-30
    #[arg(long, value_name = "YYYY-MM-DD")]
    as_of: Option<String>,
    #[command(flatten)]
    options: Options,
}

#[derive(Args)]
pub(crate) struct Replay {
    ticker: String,
    /// 已封存的信号日期
    #[arg(long, value_name = "YYYY-MM-DD")]
    as_of: String,
    #[command(flatten)]
    options: Options,
}

#[derive(Args)]
pub(crate) struct Many {
    #[arg(num_args=2..=12, required=true)]
    tickers: Vec<String>,
    /// 同一交易日，默认 2021-11-30
    #[arg(long, value_name = "YYYY-MM-DD")]
    as_of: Option<String>,
    #[command(flatten)]
    options: Options,
}

fn width(opt: &Options, tty: bool) -> usize {
    let columns = opt.width.or_else(|| env::var("COLUMNS").ok()?.parse().ok());
    let cols = columns.or_else(|| {
        if !tty {
            return None;
        }
        let out = Command::new("tput").arg("cols").output().ok()?;
        String::from_utf8(out.stdout).ok()?.trim().parse().ok()
    });
    usize::from(cols.unwrap_or(96).clamp(40, 112))
}

fn failure(text: &str) -> (i32, Value) {
    (
        4,
        json!({"schema":1,"error":text,"execution_allowed":false,"action":"NO_ACTION"}),
    )
}

fn invoke(
    task: &str,
    tickers: &[String],
    day: Option<&str>,
    opt: &Options,
    verify_r: bool,
) -> (i32, Value) {
    let root = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../..");
    let home = env::var_os("RESEARCH_HOME")
        .map(PathBuf::from)
        .unwrap_or_else(|| root.join(".."));
    let local = home.join("research-env/bin/python");
    let python = env::var_os("RESEARCH_PYTHON")
        .map(PathBuf::from)
        .unwrap_or_else(|| {
            if local.is_file() {
                local
            } else {
                "python3".into()
            }
        });
    let mut cmd = Command::new(python);
    cmd.args(["-I", "-B"])
        .arg(root.join("scripts/research_cli/main.py"))
        .arg(task)
        .args(tickers);
    for key in [
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "OMP_NUM_THREADS",
        "VECLIB_MAXIMUM_THREADS",
    ] {
        cmd.env(key, "2");
    }
    if verify_r {
        cmd.arg("--verify-r");
    }
    if let Some(v) = day {
        cmd.arg("--as-of").arg(v);
    }
    if let Some(v) = &opt.data {
        cmd.arg("--data").arg(v);
    }
    let Ok(out) = cmd.output() else {
        return failure("找不到 Python，请检查 RESEARCH_PYTHON");
    };
    let Ok(obj) = serde_json::from_slice::<Value>(&out.stdout) else {
        return failure("研究引擎未返回有效结果，请运行 research-rs doctor 并检查源码目录");
    };
    let code = out.status.code().unwrap_or(4);
    if obj["schema"] != 1
        || obj["command"] != task
        || obj["execution_allowed"] != false
        || obj["action"] != "NO_ACTION"
        || !matches!(code, 0 | 3 | 4)
        || (code == 0 && (obj["mode"] != "historical" || obj["current_feed"] != false))
        || (code != 0 && !obj["error"].is_string() && obj["limited"] != true)
    {
        return failure("研究引擎版本、执行权限或退出码异常");
    }
    (code, obj)
}

pub(crate) fn run(command: &Commands) -> Option<i32> {
    let (task, tickers, day, opt): (&str, &[String], Option<&str>, &Options) = match command {
        Commands::Doctor(o) => ("doctor", &[], None, o),
        Commands::Status(o) => ("status", &[], None, o),
        Commands::Events(a) => ("events", &[], None, &a.options),
        Commands::Backtest(a) => (
            "backtest",
            a.ticker.as_slice(),
            a.as_of.as_deref(),
            &a.options,
        ),
        Commands::Analyze(a) | Commands::Decision(a) | Commands::Valuation(a) => {
            let kind = match command {
                Commands::Analyze(_) => "analyze",
                Commands::Decision(_) => "decision",
                _ => "valuation",
            };
            (
                kind,
                std::slice::from_ref(&a.ticker),
                a.as_of.as_deref(),
                &a.options,
            )
        }
        Commands::Replay(a) => (
            "replay",
            std::slice::from_ref(&a.ticker),
            Some(&a.as_of),
            &a.options,
        ),
        Commands::Compare(a) => ("compare", &a.tickers, a.as_of.as_deref(), &a.options),
        _ => return None,
    };
    let (code, obj) = invoke(
        task,
        tickers,
        day,
        opt,
        matches!(command, Commands::Backtest(a) if a.verify_r)
            || matches!(command, Commands::Events(a) if a.verify_r),
    );
    let tty = io::stdout().is_terminal();
    let color = tty
        && !opt.no_color
        && env::var_os("NO_COLOR").is_none()
        && env::var("TERM").as_deref() != Ok("dumb");
    let result = if opt.json {
        writeln!(io::stdout().lock(), "{obj}")
    } else if let Some(error) = obj["error"].as_str() {
        writeln!(
            io::stderr().lock(),
            "OpenBB  /  {task}  ·  {error}\n请检查 research-rs doctor 或 {task} --help"
        )
    } else {
        write!(
            io::stdout().lock(),
            "{}",
            terminal::render(&obj, width(opt, tty), color, opt.verbose)
        )
    };
    if let Err(e) = result {
        if e.kind() != io::ErrorKind::BrokenPipe {
            return Some(4);
        }
    }
    Some(code)
}
