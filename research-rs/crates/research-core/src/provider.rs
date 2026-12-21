use crate::cache::digest_str;
use crate::config::EngineConfig;
use crate::io::{ensure_dir, read_json, write_if_changed, write_json};
use crate::types::{ProviderPayload, ProviderStatus, RunContext};
use anyhow::{anyhow, Result};
use chrono::{Local, NaiveDate};
use std::path::{Path, PathBuf};
use std::process::Command;

const PROVIDER_COMMON: &str = "providers/provider_common.py";

pub fn discover_repo_root() -> Result<PathBuf> {
    let current_dir = std::env::current_dir()?;
    discover_repo_root_from(&current_dir)
}

pub fn discover_repo_root_from(start: &Path) -> Result<PathBuf> {
    if start.join(PROVIDER_COMMON).exists() {
        return Ok(start.to_path_buf());
    }
    for parent in start.ancestors().skip(1) {
        if parent.join(PROVIDER_COMMON).exists() {
            return Ok(parent.to_path_buf());
        }
    }
    if let Ok(root) = std::env::var("RESEARCH_ENGINE_ROOT") {
        let root = PathBuf::from(root);
        if root.join(PROVIDER_COMMON).exists() {
            return Ok(root);
        }
    }
    Err(anyhow!(
        "providers/provider_common.py not found. Set RESEARCH_ENGINE_ROOT=/path/to/openbb-company-research-tool"
    ))
}

pub fn resolve_repo_path(relative: &str) -> Result<PathBuf> {
    let root = discover_repo_root()?;
    Ok(root.join(relative))
}

pub fn resolve_provider_script(configured: &str) -> Result<PathBuf> {
    let root = discover_repo_root()?;
    let configured_path = Path::new(configured);
    if configured_path.is_absolute() {
        return Ok(configured_path.to_path_buf());
    }
    let file_name = configured_path
        .file_name()
        .and_then(|name| name.to_str())
        .unwrap_or("provider_common.py");
    Ok(root.join("providers").join(file_name))
}

pub fn resolve_python() -> Result<PathBuf> {
    let root = discover_repo_root()?;
    let venv_python = root.join(".venv/bin/python");
    if venv_python.exists() {
        Ok(venv_python)
    } else {
        Ok(PathBuf::from("python3"))
    }
}

pub fn fetch_provider_payload(
    ctx: &RunContext,
    config: &EngineConfig,
    out_path: &Path,
) -> Result<ProviderPayload> {
    if out_path.exists() && !ctx.force {
        let payload: ProviderPayload = read_json(out_path)?;
        let status = payload_status(&payload, &ctx.provider);
        write_provider_status(ctx, out_path, true, 0, "", "", status)?;
        if status != "PASS" && payload.error.is_none() {
            return Err(anyhow!(
                "Cached payload failed provenance/history/status validation; retry with --force."
            ));
        }
        return Ok(payload);
    }

    let python = resolve_python()?;
    let provider_script = resolve_provider_script(&config.provider_script)?;
    let output = Command::new(python)
        .arg(&provider_script)
        .arg("--ticker")
        .arg(&ctx.ticker)
        .arg("--market")
        .arg(&ctx.market)
        .arg("--provider")
        .arg(&ctx.provider)
        .arg("--out")
        .arg(out_path)
        .output()?;

    let stdout = String::from_utf8_lossy(&output.stdout);
    let stderr = String::from_utf8_lossy(&output.stderr);
    if !output.status.success() {
        write_provider_status(ctx, out_path, false, 1, &stdout, &stderr, "PROVIDER_ERROR")?;
        return Err(anyhow!(
            "provider script failed for {}: {}",
            ctx.ticker,
            stderr.trim()
        ));
    }
    let payload: ProviderPayload = read_json(out_path)?;
    write_json(out_path, &payload)?;
    let status = payload_status(&payload, &ctx.provider);
    write_provider_status(ctx, out_path, false, 1, &stdout, &stderr, status)?;
    if status != "PASS" && payload.error.is_none() {
        return Err(anyhow!(
            "Provider payload failed provenance/history/status validation."
        ));
    }
    Ok(payload)
}

fn payload_status(payload: &ProviderPayload, requested: &str) -> &'static str {
    if payload.error.is_some() || payload.provider_status != "PASS" || payload.metadata.mock {
        return "PROVIDER_ERROR";
    }
    let Some(provenance) = &payload.metadata.provenance else {
        return "PROVENANCE_UNVERIFIED";
    };
    let Some(price_source) = provenance.dataset_sources.get("price_history") else {
        return "PROVENANCE_UNVERIFIED";
    };
    if !provenance
        .requested_provider
        .eq_ignore_ascii_case(requested)
        || provenance.selected_adapter != payload.provider
        || !provenance.actual_providers.contains(&price_source.provider)
        || price_source.interface.trim().is_empty()
        || provenance.retrieved_at != payload.fetched_at
    {
        return "PROVENANCE_UNVERIFIED";
    }
    if !history_contract_valid(payload) {
        return "HISTORY_UNVERIFIED";
    }
    "PASS"
}

fn history_contract_valid(payload: &ProviderPayload) -> bool {
    let Some(scope) = &payload.metadata.price_history_scope else {
        return false;
    };
    let rows = &payload.price_history;
    if rows.len() < 2
        || scope.contract_version != "observed-history-v2"
        || scope.returned_count != rows.len()
        || scope.first_date.as_deref() != rows.first().map(|row| row.date.as_str())
        || scope.last_date.as_deref() != rows.last().map(|row| row.date.as_str())
        || scope.requested_range.trim().is_empty()
        || scope.price_basis.trim().is_empty()
        || scope.calendar_verified
        || scope.adjustment_verified
    {
        return false;
    }
    let mut previous = None;
    for row in rows {
        let Ok(date) = NaiveDate::parse_from_str(&row.date, "%Y-%m-%d") else {
            return false;
        };
        if date.format("%Y-%m-%d").to_string() != row.date
            || previous.is_some_and(|last| date <= last)
            || !row
                .close
                .is_some_and(|close| close.is_finite() && close > 0.0)
        {
            return false;
        }
        if [row.open, row.high, row.low, row.adjusted_close]
            .into_iter()
            .flatten()
            .any(|value| !value.is_finite() || value <= 0.0)
            || row
                .volume
                .is_some_and(|value| !value.is_finite() || value < 0.0)
            || row
                .split_ratio
                .is_some_and(|value| !value.is_finite() || value < 0.0)
            || row.dividend.is_some_and(|value| !value.is_finite())
        {
            return false;
        }
        for value in [row.open, row.close, row.high, row.low]
            .into_iter()
            .flatten()
        {
            if row.high.is_some_and(|high| high < value) || row.low.is_some_and(|low| low > value) {
                return false;
            }
        }
        previous = Some(date);
    }
    true
}

fn excerpt(text: &str) -> String {
    let trimmed = text.trim();
    if trimmed.len() > 600 {
        format!("{}...", &trimmed[..600])
    } else {
        trimmed.to_string()
    }
}

fn write_provider_status(
    ctx: &RunContext,
    out_path: &Path,
    cache_hit: bool,
    attempts: usize,
    stdout: &str,
    stderr: &str,
    status: &str,
) -> Result<()> {
    let root = out_path
        .parent()
        .and_then(|p| p.parent())
        .ok_or_else(|| anyhow!("invalid provider output path"))?;
    let metadata = root.join("metadata");
    let audit = root.join("audit");
    ensure_dir(&metadata)?;
    ensure_dir(&audit)?;
    let cache_key = digest_str(&format!(
        "{}:{}:{}:{}:{}",
        ctx.ticker, ctx.market, ctx.provider, ctx.run_id, ctx.force
    ));
    let payload = read_json::<ProviderPayload>(out_path).ok();
    let provider_name = payload
        .as_ref()
        .map(|payload| payload.provider.clone())
        .filter(|provider| !provider.trim().is_empty())
        .unwrap_or_else(|| ctx.provider.clone());
    let source = payload
        .as_ref()
        .map(|payload| payload.metadata.source.clone())
        .unwrap_or_default();
    let provider_adapter = payload
        .as_ref()
        .map(|payload| payload.metadata.provider_adapter.clone())
        .unwrap_or_default();
    let package_used = payload
        .as_ref()
        .map(|payload| payload.metadata.package_used)
        .unwrap_or(false);
    let mock = payload
        .as_ref()
        .map(|payload| payload.metadata.mock)
        .unwrap_or(false);
    let currency = payload
        .as_ref()
        .map(|payload| payload.company_profile.currency.clone())
        .unwrap_or_default();
    let market = payload
        .as_ref()
        .map(|payload| payload.market.clone())
        .unwrap_or_else(|| ctx.market.clone());
    let missing_fields = payload
        .as_ref()
        .map(|payload| payload.missing_fields.clone())
        .unwrap_or_default();
    let provider_limitations = payload
        .as_ref()
        .map(|payload| payload.metadata.provider_limitations.clone())
        .unwrap_or_default();
    let provider_status = ProviderStatus {
        provenance: payload
            .as_ref()
            .and_then(|value| value.metadata.provenance.clone()),
        ticker: ctx.ticker.clone(),
        provider: provider_name,
        source,
        provider_adapter,
        package_used,
        mock,
        currency,
        market,
        missing_fields,
        provider_limitations,
        status: status.to_string(),
        cache_hit,
        attempts,
        stdout_excerpt: excerpt(stdout),
        stderr_excerpt: excerpt(stderr),
        user_message: if status == "PASS" {
            "Provider payload is available and parsed into the locked-data contract.".to_string()
        } else {
            "Provider fetch failed; this ticker should be isolated and classified without crashing the batch.".to_string()
        },
        suggested_next_action: if status == "PASS" {
            "Continue to validation and report rendering.".to_string()
        } else {
            "Retry with --force, inspect provider stderr, or try a fallback provider.".to_string()
        },
    };
    write_json(&metadata.join("provider_status.json"), &provider_status)?;
    write_if_changed(
        &metadata.join("provider_cache_info.json"),
        &format!(
            "{{\n  \"cache_key\": \"{}\",\n  \"cache_hit\": {},\n  \"created_at\": \"{}\",\n  \"requested_provider\": \"{}\"\n}}\n",
            cache_key,
            cache_hit,
            Local::now().to_rfc3339(),
            ctx.provider
        ),
    )?;
    write_if_changed(
        &audit.join("provider_validation.md"),
        &format!(
            "# Provider Validation\n\nStatus: {}\n\nProvider: {}\nSource: {}\nProvider adapter: {}\nRequested provider: {}\nActual dataset providers: {}\nPackage used: {}\nMock: {}\nCurrency: {}\nMarket: {}\nMissing fields: {}\nProvider limitations: {}\nCache hit: {}\nAttempts: {}\n\n## User Message\n\n{}\n\n## Suggested Next Action\n\n{}\n\n## stderr excerpt\n\n```text\n{}\n```\n",
            provider_status.status,
            provider_status.provider,
            provider_status.source,
            provider_status.provider_adapter,
            ctx.provider,
            provider_status
                .provenance
                .as_ref()
                .map(|value| value.actual_providers.join(", "))
                .unwrap_or_else(|| "unverified".to_string()),
            provider_status.package_used,
            provider_status.mock,
            provider_status.currency,
            provider_status.market,
            if provider_status.missing_fields.is_empty() {
                "none".to_string()
            } else {
                provider_status.missing_fields.join(", ")
            },
            if provider_status.provider_limitations.is_empty() {
                "none".to_string()
            } else {
                provider_status.provider_limitations.join("; ")
            },
            provider_status.cache_hit,
            provider_status.attempts,
            provider_status.user_message,
            provider_status.suggested_next_action,
            provider_status.stderr_excerpt
        ),
    )?;
    Ok(())
}

#[cfg(test)]
mod provenance_tests {
    use super::*;
    use crate::types::{
        PriceHistoryScope, PricePoint, ProviderDatasetSource, ProviderError, ProviderProvenance,
    };

    fn verified_payload() -> ProviderPayload {
        let mut payload = ProviderPayload {
            provider: "yfinance".into(),
            provider_status: "PASS".into(),
            fetched_at: "2026-01-01T00:00:00Z".into(),
            ..Default::default()
        };
        payload.price_history = vec![
            PricePoint {
                date: "2025-12-30".into(),
                close: Some(101.0),
                ..Default::default()
            },
            PricePoint {
                date: "2025-12-31".into(),
                close: Some(100.0),
                ..Default::default()
            },
        ];
        payload.metadata.price_history_scope = Some(PriceHistoryScope {
            contract_version: "observed-history-v2".into(),
            requested_range: "5y".into(),
            returned_count: 2,
            first_date: Some("2025-12-30".into()),
            last_date: Some("2025-12-31".into()),
            price_basis: "provider_close_auto_adjust_false".into(),
            ..Default::default()
        });
        payload.metadata.provenance = Some(ProviderProvenance {
            requested_provider: "openbb".into(),
            selected_adapter: "yfinance".into(),
            actual_providers: vec!["yfinance".into()],
            fallback_used: true,
            fallback_reason: Some("OpenBB adapter unimplemented".into()),
            retrieved_at: payload.fetched_at.clone(),
            dataset_sources: [(
                "price_history".into(),
                ProviderDatasetSource {
                    provider: "yfinance".into(),
                    interface: "Ticker.history".into(),
                    package_version: Some("test-fixture".into()),
                },
            )]
            .into(),
            ..Default::default()
        });
        payload
    }

    #[test]
    fn provenance_survives_rust_round_trip() {
        let payload = verified_payload();
        let encoded = serde_json::to_string(&payload).unwrap();
        let restored: ProviderPayload = serde_json::from_str(&encoded).unwrap();
        assert_eq!(payload_status(&restored, "openbb"), "PASS");
        assert_eq!(
            restored.metadata.provenance.unwrap().actual_providers,
            vec!["yfinance"]
        );
        assert_eq!(
            payload_status(&payload, "yfinance"),
            "PROVENANCE_UNVERIFIED"
        );
    }

    #[test]
    fn old_or_error_cache_cannot_be_marked_pass() {
        let mut payload = verified_payload();
        payload.metadata.provenance = None;
        assert_eq!(payload_status(&payload, "openbb"), "PROVENANCE_UNVERIFIED");
        payload.error = Some(ProviderError::default());
        assert_eq!(payload_status(&payload, "openbb"), "PROVIDER_ERROR");
    }

    #[test]
    fn truncated_legacy_cache_and_mismatched_scope_are_rejected() {
        let mut payload = verified_payload();
        payload.metadata.price_history_scope = None;
        assert_eq!(payload_status(&payload, "openbb"), "HISTORY_UNVERIFIED");
        let mut payload = verified_payload();
        let scope = payload.metadata.price_history_scope.as_mut().unwrap();
        scope.returned_count = 260;
        assert_eq!(payload_status(&payload, "openbb"), "HISTORY_UNVERIFIED");
    }

    #[test]
    fn invalid_or_duplicate_prices_cannot_pass_history_gate() {
        let mut payload = verified_payload();
        payload.price_history[0].close = None;
        assert_eq!(payload_status(&payload, "openbb"), "HISTORY_UNVERIFIED");
        let mut payload = verified_payload();
        payload.price_history.push(payload.price_history[0].clone());
        let scope = payload.metadata.price_history_scope.as_mut().unwrap();
        scope.returned_count = 3;
        assert_eq!(payload_status(&payload, "openbb"), "HISTORY_UNVERIFIED");
    }

    #[test]
    fn malformed_ohlcv_cannot_pass_cached_history_gate() {
        let mut payload = verified_payload();
        payload.price_history[0].high = Some(50.0);
        payload.price_history[0].low = Some(150.0);
        payload.price_history[0].volume = Some(-2.0);
        assert_eq!(payload_status(&payload, "openbb"), "HISTORY_UNVERIFIED");
    }

    #[test]
    fn mock_payload_cannot_be_marked_pass() {
        let mut payload = verified_payload();
        payload.metadata.mock = true;
        assert_eq!(payload_status(&payload, "openbb"), "PROVIDER_ERROR");
    }
}
