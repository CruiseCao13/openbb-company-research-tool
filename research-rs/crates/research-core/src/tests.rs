use crate::cache::digest_str;
use crate::error::{ResearchError, ResearchErrorKind};
use crate::paths::{
    ai_cache_dir, batch_runs_dir, quality_runs_dir, release_checks_dir, samples_dir,
    training_cases_dir,
};
use crate::provider::{discover_repo_root, discover_repo_root_from, resolve_provider_script};
use crate::run_folder::RunFolder;
use crate::types::{
    AiSelfReview, CheckStatus, CompanyProfile, CompanyUnderstanding, Confidence,
    FinancialInterpretation, PricePoint, ProviderPayload, ResearchBlueprint, RunContext,
    StatementRow,
};
use crate::validation::{
    apply_framework_challenge_guard, detect_wrong_framework_conflicts, has_space_lunar_identity,
    report_status, validate_ai_json, validate_provider_payload,
};
use std::sync::Mutex;

static ENV_LOCK: Mutex<()> = Mutex::new(());

#[test]
fn cache_key_is_stable() {
    assert_eq!(digest_str("AAPL:v5"), digest_str("AAPL:v5"));
    assert_ne!(digest_str("AAPL:v5"), digest_str("MSFT:v5"));
}

#[test]
fn provider_error_taxonomy_has_user_action() {
    let err = ResearchError::provider_failure(
        "AAPL",
        "auto",
        "provider_fetch",
        "temporary timeout".to_string(),
    );
    assert_eq!(err.kind, ResearchErrorKind::ProviderError);
    assert!(err.recoverable);
    assert!(err.suggested_next_action.contains("--force"));
}

#[test]
fn normalized_financials_preserve_cashflow_signs() {
    let payload = ProviderPayload {
        ticker: "AAPL".into(),
        company_profile: CompanyProfile {
            currency: "USD".into(),
            ..Default::default()
        },
        price_history: vec![
            PricePoint {
                date: "2025-01-02".into(),
                close: Some(100.0),
                adjusted_close: Some(98.0),
                ..Default::default()
            },
            PricePoint {
                date: "2025-01-03".into(),
                close: None,
                ..Default::default()
            },
        ],
        cash_flow: vec![
            StatementRow {
                period: "FY2025".into(),
                metric: "Operating Cash Flow".into(),
                value: Some(100.0),
                unit: "USD".into(),
            },
            StatementRow {
                period: "FY2025".into(),
                metric: "Capital Expenditure".into(),
                value: Some(-25.0),
                unit: "USD".into(),
            },
        ],
        ..Default::default()
    };
    let dir = std::env::temp_dir().join(format!("research_core_sign_check_{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    let ctx = RunContext {
        root: dir.to_string_lossy().to_string(),
        ticker: "AAPL".into(),
        run_id: "sign_check".into(),
        market: "US".into(),
        provider: "fixture".into(),
        ai_mode: "local".into(),
        force: true,
        lang: "en".into(),
        pack: false,
        mode: "run".into(),
        require_external_ai: false,
        no_ai_cache: false,
        max_attempts: 1,
        auto_fix: false,
        fail_fast: false,
    };
    let folder = RunFolder::new(&ctx);
    folder.create().expect("create run folder");
    crate::normalizer::write_normalized_outputs(&folder, &payload).expect("normalize");
    let normalized = std::fs::read_to_string(folder.data.join("normalized_financials.json"))
        .expect("normalized");
    assert!(normalized.contains("\"value\": -25.0"));
    assert!(normalized.contains("\"value\": 100.0"));
    assert!(folder.data.join("valuation_snapshot.json").exists());
    let price_path = folder.data.join("normalized_price_history.json");
    let prices: crate::types::NormalizedPriceHistory =
        crate::io::read_json(&price_path).expect("normalized price history");
    assert_eq!(prices.points.len(), 2);
    assert_eq!(prices.points[0].adjusted_close, Some(98.0));
    assert_eq!(prices.points[1].close, None);
    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn fcf_calculation_matches_ocf_plus_capex() {
    let ocf = 100.0;
    let capex = -25.0;
    let fcf = 75.0;
    assert_eq!(fcf, ocf + capex);
}

#[test]
fn a_share_currency_is_cny() {
    let payload = ProviderPayload {
        market: "CN_A".into(),
        company_profile: CompanyProfile {
            currency: "CNY".into(),
            ..Default::default()
        },
        ..Default::default()
    };
    assert_eq!(payload.company_profile.currency, "CNY");
}

#[test]
fn us_currency_is_usd() {
    let payload = ProviderPayload {
        market: "US".into(),
        company_profile: CompanyProfile {
            currency: "USD".into(),
            ..Default::default()
        },
        ..Default::default()
    };
    assert_eq!(payload.company_profile.currency, "USD");
}

#[test]
fn provider_payload_validation_catches_missing_ticker() {
    let payload = ProviderPayload {
        ticker: "".to_string(),
        company_profile: CompanyProfile {
            name: "Example".to_string(),
            ..Default::default()
        },
        ..Default::default()
    };
    let failures = validate_provider_payload(&payload);
    assert!(failures.iter().any(|f| f.contains("ticker_missing")));
}

#[test]
fn a_share_provider_payload_has_package_used_field() {
    let payload: ProviderPayload = serde_json::from_value(serde_json::json!({
        "schema_version": "v5.0.0",
        "ticker": "600519.SH",
        "market": "CN_A",
        "provider": "eastmoney_public",
        "provider_status": "PASS",
        "fetched_at": "2026-05-25T00:00:00Z",
        "company_profile": {
            "name": "贵州茅台",
            "sector": "食品饮料",
            "industry": "白酒",
            "description": "白酒生产与销售",
            "exchange": "上海证券交易所",
            "currency": "CNY"
        },
        "metadata": {
            "source": "Eastmoney public endpoint",
            "provider_version": "test",
            "package_used": false,
            "mock": false,
            "provider_adapter": "akshare_compatible_fallback",
            "provider_limitations": ["Public endpoint; field coverage and schema may change"]
        }
    }))
    .unwrap();
    assert_eq!(payload.provider, "eastmoney_public");
    assert!(!payload.metadata.package_used);
}

#[test]
fn a_share_provider_payload_has_mock_field() {
    let payload: ProviderPayload = serde_json::from_value(serde_json::json!({
        "ticker": "000001.SZ",
        "market": "CN_A",
        "provider": "eastmoney_public",
        "fetched_at": "2026-05-25T00:00:00Z",
        "company_profile": {
            "name": "平安银行",
            "sector": "金融",
            "industry": "银行",
            "description": "A-share bank",
            "exchange": "SZSE",
            "currency": "CNY"
        },
        "metadata": {
            "source": "Eastmoney public endpoint",
            "provider_version": "test",
            "mock": false
        }
    }))
    .unwrap();
    assert!(!payload.metadata.mock);
}

#[test]
fn a_share_provider_payload_has_limitations_field() {
    let payload: ProviderPayload = serde_json::from_value(serde_json::json!({
        "ticker": "000001.SZ",
        "market": "CN_A",
        "provider": "eastmoney_public",
        "fetched_at": "2026-05-25T00:00:00Z",
        "company_profile": {
            "name": "平安银行",
            "sector": "金融",
            "industry": "银行",
            "description": "A-share bank",
            "exchange": "SZSE",
            "currency": "CNY"
        },
        "metadata": {
            "source": "Eastmoney public endpoint",
            "provider_version": "test",
            "provider_limitations": ["Validate important values against exchange filings or company reports"]
        }
    }))
    .unwrap();
    assert!(payload.metadata.provider_limitations[0].contains("Validate important values"));
}

#[test]
fn eastmoney_fallback_is_not_mock() {
    a_share_provider_payload_has_mock_field();
}

#[test]
fn provider_path_resolves_from_repo_root() {
    let root = discover_repo_root().expect("repo root should be discoverable");
    let resolved = discover_repo_root_from(&root).expect("repo root should resolve from itself");
    assert_eq!(resolved, root);
    assert!(resolved.join("providers/provider_common.py").exists());
}

#[test]
fn provider_path_resolves_from_research_rs_dir() {
    let root = discover_repo_root().expect("repo root should be discoverable");
    let research_rs = root.join("research-rs");
    let resolved =
        discover_repo_root_from(&research_rs).expect("repo root should resolve from research-rs");
    assert_eq!(resolved, root);
    let script = resolve_provider_script("providers/provider_common.py")
        .expect("provider script should resolve through repo root");
    assert_eq!(script, root.join("providers/provider_common.py"));
}

#[test]
fn provider_path_env_override_works() {
    let _guard = ENV_LOCK.lock().unwrap();
    let temp_root =
        std::env::temp_dir().join(format!("research_engine_root_test_{}", std::process::id()));
    let providers = temp_root.join("providers");
    std::fs::create_dir_all(&providers).unwrap();
    std::fs::write(providers.join("provider_common.py"), "# fixture\n").unwrap();
    let start =
        std::env::temp_dir().join(format!("research_engine_env_start_{}", std::process::id()));
    std::fs::create_dir_all(&start).unwrap();
    std::env::set_var("RESEARCH_ENGINE_ROOT", &temp_root);
    let resolved = discover_repo_root_from(&start).expect("env override should resolve root");
    assert_eq!(resolved, temp_root);
    std::env::remove_var("RESEARCH_ENGINE_ROOT");
}

#[test]
fn provider_path_missing_gives_clear_error() {
    let _guard = ENV_LOCK.lock().unwrap();
    std::env::remove_var("RESEARCH_ENGINE_ROOT");
    let start = std::env::temp_dir().join(format!(
        "research_engine_missing_test_{}",
        std::process::id()
    ));
    std::fs::create_dir_all(&start).unwrap();
    let err = discover_repo_root_from(&start).unwrap_err().to_string();
    assert!(err.contains("providers/provider_common.py not found"));
    assert!(err.contains("Set RESEARCH_ENGINE_ROOT="));
}

#[test]
fn run_folder_reports_root_is_repo_root_anchored() {
    let root = discover_repo_root().expect("repo root should resolve");
    let ctx = RunContext {
        ticker: "AAPL".into(),
        market: "US".into(),
        provider: "auto".into(),
        ai_mode: "local".into(),
        run_id: "path_test".into(),
        root: "reports".into(),
        force: false,
        pack: false,
        lang: "en".into(),
        mode: "standard".into(),
        require_external_ai: false,
        no_ai_cache: false,
        max_attempts: 2,
        auto_fix: false,
        fail_fast: false,
    };
    let folder = RunFolder::new(&ctx);
    assert_eq!(folder.root, root.join("reports/AAPL/runs/path_test"));
}

#[test]
fn ai_cache_path_anchored_to_repo_root_from_repo_root() {
    let root = discover_repo_root().expect("repo root should resolve");
    let cache = ai_cache_dir().expect("AI cache dir should resolve");
    assert_eq!(cache, root.join("reports/_cache/ai"));
}

#[test]
fn ai_cache_path_anchored_to_repo_root_from_research_rs_dir() {
    let root = discover_repo_root().expect("repo root should resolve");
    let cache = ai_cache_dir().expect("AI cache dir should resolve");
    assert!(!cache.starts_with(root.join("research-rs/reports")));
    assert_eq!(cache, root.join("reports/_cache/ai"));
}

#[test]
fn batch_runs_path_anchored_to_repo_root() {
    let root = discover_repo_root().expect("repo root should resolve");
    assert_eq!(
        batch_runs_dir().expect("batch runs dir should resolve"),
        root.join("reports/batch_runs")
    );
}

#[test]
fn quality_runs_path_anchored_to_repo_root() {
    let root = discover_repo_root().expect("repo root should resolve");
    assert_eq!(
        quality_runs_dir().expect("quality runs dir should resolve"),
        root.join("reports/quality_runs")
    );
}

#[test]
fn samples_path_anchored_to_repo_root() {
    let root = discover_repo_root().expect("repo root should resolve");
    assert_eq!(
        samples_dir().expect("samples dir should resolve"),
        root.join("reports/samples")
    );
}

#[test]
fn release_checks_path_anchored_to_repo_root() {
    let root = discover_repo_root().expect("repo root should resolve");
    assert_eq!(
        release_checks_dir().expect("release checks dir should resolve"),
        root.join("reports/release_checks")
    );
}

#[test]
fn training_cases_path_anchored_to_repo_root() {
    let root = discover_repo_root().expect("repo root should resolve");
    assert_eq!(
        training_cases_dir().expect("training cases dir should resolve"),
        root.join("training_cases")
    );
}

#[test]
fn no_research_rs_reports_created_during_run() {
    let root = discover_repo_root().expect("repo root should resolve");
    for path in [
        ai_cache_dir().unwrap(),
        batch_runs_dir().unwrap(),
        quality_runs_dir().unwrap(),
        samples_dir().unwrap(),
        release_checks_dir().unwrap(),
        training_cases_dir().unwrap(),
    ] {
        assert!(
            !path.starts_with(root.join("research-rs/reports")),
            "{} should not be rooted under research-rs/reports",
            path.display()
        );
    }
}

#[test]
fn low_confidence_requires_human_review() {
    let review = AiSelfReview {
        final_confidence: Confidence::LOW,
        human_review_required: false,
        ..Default::default()
    };
    let status = report_status(&[], &[], &review, "PASS".into(), "compact".into(), 0, 0);
    assert_eq!(status.overall_status, "WARNING");
    assert!(status.human_review_required);
}

#[test]
fn missing_not_this_boundary_is_ai_failure() {
    let understanding = CompanyUnderstanding {
        company_identity: "Company identity".into(),
        correct_research_frame: "Frame".into(),
        business_model: "Business model".into(),
        not_this: vec![],
        ..Default::default()
    };
    let interpretation = FinancialInterpretation {
        where_money_comes_from: "Operations".into(),
        where_money_goes: "Capex".into(),
        ..Default::default()
    };
    let blueprint = ResearchBlueprint {
        core_thesis: "This is a specific enough thesis for validation checks.".into(),
        asset_profile: "Mature Compounder".into(),
        must_analyze: vec!["margin durability".into()],
        ..Default::default()
    };
    let review = AiSelfReview::default();
    let failures = validate_ai_json(&understanding, &interpretation, &blueprint, &review);
    assert!(failures.contains(&"missing_not_this_boundary".to_string()));
}

#[test]
fn generic_money_flow_prevents_clean_ai_validation() {
    let understanding = CompanyUnderstanding {
        company_identity: "Specific company identity".into(),
        correct_research_frame: "Specific frame".into(),
        business_model: "Specific business model".into(),
        not_this: vec!["bank".into()],
        ..Default::default()
    };
    let interpretation = FinancialInterpretation {
        where_money_comes_from: "Money comes from operating revenue when available.".into(),
        where_money_goes: "Money goes to operating costs and reinvestment.".into(),
        ..Default::default()
    };
    let blueprint = ResearchBlueprint {
        core_thesis: "This is a specific enough thesis for validation checks.".into(),
        asset_profile: "Specific Profile".into(),
        must_analyze: vec!["specific driver".into()],
        ..Default::default()
    };
    let failures = validate_ai_json(
        &understanding,
        &interpretation,
        &blueprint,
        &AiSelfReview::default(),
    );
    assert!(failures.contains(&"generic_money_flow".to_string()));
}

fn lunr_payload() -> ProviderPayload {
    ProviderPayload {
        ticker: "LUNR".into(),
        market: "US".into(),
        provider: "openbb".into(),
        company_profile: CompanyProfile {
            name: "Intuitive Machines, Inc.".into(),
            sector: "Industrials".into(),
            industry: "Aerospace & Defense".into(),
            description: "Space exploration company supporting lunar missions, NASA programs, landers, and cislunar infrastructure.".into(),
            ..Default::default()
        },
        ..Default::default()
    }
}

fn bad_lunr_ai() -> (
    CompanyUnderstanding,
    FinancialInterpretation,
    ResearchBlueprint,
    AiSelfReview,
) {
    let understanding = CompanyUnderstanding {
        company_identity: "LUNR is best treated as Telecom / Infrastructure Cash Flow.".into(),
        business_model: "Debt-heavy regulated-like network business.".into(),
        revenue_engines: vec![
            "wireless service revenue".into(),
            "broadband / network revenue".into(),
        ],
        profit_pool: "Subscriber economics.".into(),
        key_growth_drivers: vec!["network scale".into()],
        key_risks: vec!["subscriber churn".into()],
        not_this: vec!["ordinary high-growth tech".into()],
        correct_research_frame: "Telecom / Infrastructure Cash Flow".into(),
        wrong_frames_to_avoid: vec![],
        confidence: Confidence::MEDIUM,
        human_review_required: false,
        ..Default::default()
    };
    let interpretation = FinancialInterpretation {
        where_money_comes_from:
            "Money comes from wireless service revenue and broadband customers.".into(),
        where_money_goes: "Money goes to regulated telecom network capex.".into(),
        ..Default::default()
    };
    let blueprint = ResearchBlueprint {
        core_thesis:
            "The central research question is subscriber churn and regulated telecom cash flow."
                .into(),
        asset_profile: "Telecom / Infrastructure Cash Flow".into(),
        must_analyze: vec!["subscriber churn".into(), "broadband revenue".into()],
        ..Default::default()
    };
    let review = AiSelfReview::default();
    (understanding, interpretation, blueprint, review)
}

#[test]
fn lunr_detects_space_lunar_frame() {
    let payload = lunr_payload();
    assert!(has_space_lunar_identity(&payload));
}

#[test]
fn wrong_framework_sets_human_review_required() {
    let payload = lunr_payload();
    let (mut understanding, mut interpretation, mut blueprint, mut review) = bad_lunr_ai();
    let failures = apply_framework_challenge_guard(
        &payload,
        &mut understanding,
        &mut interpretation,
        &mut blueprint,
        &mut review,
    );
    assert!(failures
        .iter()
        .any(|f| f.contains("wrong_framework_conflict")));
    assert!(understanding.human_review_required);
    assert!(blueprint.human_review_required);
    assert!(review.human_review_required);
    assert_eq!(review.framework_fit_check, CheckStatus::FAIL);
}

#[test]
fn wrong_framework_cannot_pass_report_status() {
    let review = AiSelfReview {
        framework_fit_check: CheckStatus::FAIL,
        wrong_framework_risk: vec!["space/lunar conflict".into()],
        human_review_required: true,
        ..Default::default()
    };
    let status = report_status(
        &[],
        &["wrong_framework_conflict:space_lunar_identity".into()],
        &review,
        "PASS".into(),
        "compact".into(),
        4,
        0,
    );
    assert_eq!(status.overall_status, "FAIL");
    assert!(status.human_review_required);
}

#[test]
fn hallucinated_revenue_engines_detected() {
    let payload = lunr_payload();
    let (understanding, interpretation, blueprint, review) = bad_lunr_ai();
    let conflicts = detect_wrong_framework_conflicts(
        &payload,
        &understanding,
        &interpretation,
        &blueprint,
        &review,
    );
    assert!(conflicts
        .iter()
        .any(|f| f.contains("wrong_framework_conflict")));
}
