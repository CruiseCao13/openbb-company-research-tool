//! Public checkout contract. Does not require private data or network access.
use serde_json::Value;
use std::process::{Command, Output};

fn run(args: &[&str]) -> Output {
    Command::new(env!("CARGO_BIN_EXE_research-rs"))
        .args(args)
        .env("RESEARCH_HOME", "/nonexistent-research-home")
        .env("RESEARCH_PYTHON", "python3")
        .env("NO_COLOR", "1")
        .env("OPENAI_API_KEY", "fixture-not-a-credential")
        .output()
        .unwrap()
}

#[test]
fn help_exposes_the_offline_command_family() {
    let out = run(&["--help"]);
    assert!(out.status.success());
    let text = String::from_utf8(out.stdout).unwrap();
    for cmd in [
        "doctor",
        "status",
        "analyze",
        "compare",
        "valuation",
        "decision",
        "backtest",
        "replay",
    ] {
        assert!(text.contains(cmd));
    }
}

#[test]
fn narrow_diagnostics_do_not_need_private_packages_or_keys() {
    let out = run(&["doctor", "--width", "40", "--no-color"]);
    assert!(out.status.success());
    let text = String::from_utf8(out.stdout).unwrap();
    assert!(text.contains("LIMITED"));
    assert!(!text.contains("fixture-not-a-credential") && !text.contains('\x1b'));
    assert!(text.lines().all(|l| l
        .chars()
        .map(|c| if c as u32 >= 0x2e80 { 2 } else { 1 })
        .sum::<usize>()
        <= 40));
}

#[test]
fn missing_ledger_has_a_stable_exit_and_payload() {
    let out = run(&["status", "--json"]);
    assert_eq!(out.status.code(), Some(3));
    let obj: Value = serde_json::from_slice(&out.stdout).unwrap();
    assert_eq!(obj["execution_allowed"], false);
    assert!(obj["error"].as_str().unwrap().contains("ledger.json"));
    assert!(out.stderr.is_empty());
}

#[test]
fn invalid_commands_fail_before_calling_python() {
    for args in [
        vec!["replay", "STX", "--json"],
        vec!["compare", "NVDA", "--json"],
        vec!["analyze", "NVDA", "--provider", "live", "--json"],
        vec!["status", "--as-of", "2017-09-29", "--json"],
    ] {
        let out = run(&args);
        assert_eq!(out.status.code(), Some(2));
        let obj: Value = serde_json::from_slice(&out.stdout).unwrap();
        assert!(obj["error"].is_string());
    }
}
