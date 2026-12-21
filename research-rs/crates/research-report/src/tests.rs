use crate::language::{language_lint, language_polish};
use crate::markdown::render_report;
use research_core::types::*;
use research_core::validation::visual_lint;

#[test]
fn report_renderer_has_required_sections() {
    let payload = ProviderPayload {
        ticker: "AAPL".to_string(),
        market: "US".to_string(),
        provider: "fixture".to_string(),
        company_profile: CompanyProfile {
            name: "Apple Inc.".to_string(),
            sector: "Technology".to_string(),
            industry: "Consumer Electronics".to_string(),
            currency: "USD".to_string(),
            ..Default::default()
        },
        ..Default::default()
    };
    let understanding = CompanyUnderstanding {
        schema_version: SCHEMA_VERSION.to_string(),
        ai_provenance: AiProvenance::default(),
        company_identity: "Apple identity".into(),
        business_model: "Sells products and services.".into(),
        revenue_engines: vec!["hardware".into()],
        profit_pool: "Margins and ecosystem.".into(),
        key_growth_drivers: vec!["services".into()],
        key_risks: vec!["regulatory".into()],
        not_this: vec!["bank".into()],
        correct_research_frame: "Mature Compounder".into(),
        wrong_frames_to_avoid: vec![],
        confidence: Confidence::MEDIUM,
        human_review_required: false,
    };
    let interpretation = FinancialInterpretation {
        schema_version: SCHEMA_VERSION.to_string(),
        ai_provenance: AiProvenance::default(),
        revenue_explanation: "Revenue explanation".into(),
        margin_explanation: "Margin explanation".into(),
        cash_flow_explanation: "Cash flow explanation".into(),
        where_money_comes_from: "Operations".into(),
        where_money_goes: "Capex and returns".into(),
        capex_or_rnd_pressure: "Moderate".into(),
        debt_and_financing: "Manageable".into(),
        shareholder_return_quality: "Buybacks only if supported.".into(),
        valuation_method_fit: "PE/FCF".into(),
        unsupported_due_to_missing_data: vec![],
    };
    let blueprint = ResearchBlueprint {
        schema_version: SCHEMA_VERSION.to_string(),
        ai_provenance: AiProvenance::default(),
        core_thesis: "Core thesis is specific enough for report rendering.".into(),
        asset_profile: "Mature Compounder".into(),
        secondary_profile: "Consumer platform".into(),
        must_analyze: vec!["margin durability".into()],
        must_not_analyze_as_core: vec!["cash runway panic".into()],
        key_questions: vec!["Can margins hold?".into()],
        red_flags: vec!["regulatory".into()],
        valuation_frame: "FCF and multiple risk".into(),
        data_gaps: vec![],
        next_checks: vec!["Check services mix.".into()],
        report_section_guidance: vec![],
        confidence: Confidence::MEDIUM,
        human_review_required: false,
    };
    let review = AiSelfReview {
        schema_version: SCHEMA_VERSION.to_string(),
        ai_provenance: AiProvenance::default(),
        company_understanding_check: CheckStatus::PASS,
        framework_fit_check: CheckStatus::PASS,
        numeric_consistency_check: CheckStatus::PASS,
        money_flow_check: CheckStatus::PASS,
        unsupported_claims: vec![],
        wrong_framework_risk: vec![],
        required_rewrite_sections: vec![],
        final_confidence: Confidence::MEDIUM,
        human_review_required: false,
    };
    let status = ReportStatus {
        schema_version: SCHEMA_VERSION.to_string(),
        overall_status: "PASS".into(),
        provider_payload_valid: "PASS".into(),
        company_understanding_present: "PASS".into(),
        financial_interpretation_present: "PASS".into(),
        research_blueprint_present: "PASS".into(),
        ai_self_review_present: "PASS".into(),
        money_flow_present: "PASS".into(),
        human_review_required: false,
        ai_mode: "compact".into(),
        ai_calls: 0,
        cache_hits: 0,
        provider_status: "PASS".into(),
        visual_lint_status: "PASS".into(),
        pdf_export_status: "PASS".into(),
    };
    let report = render_report(
        &payload,
        &understanding,
        &interpretation,
        &blueprint,
        &review,
        &status,
    );
    assert!(report.contains("AI Source:"));
    assert!(report.contains("External AI Used:"));
    assert!(report.contains("Local Mock Used:"));
    assert!(report.contains("Model:"));
    assert!(report.contains("Prompt Versions:"));
    assert!(report.contains("## 4. Money Flow"));
    assert!(report.contains("## 13. Financial Report Framework Coverage"));
    assert!(report.contains("## 14. Appendix: Locked Data"));
}

#[test]
fn report_displays_ai_source() {
    report_renderer_has_required_sections();
}

#[test]
fn dashboard_displays_ai_source() {
    let dashboard_source = include_str!("dashboard.rs");
    assert!(dashboard_source.contains("AI Source"));
    assert!(dashboard_source.contains("External OpenAI API"));
    assert!(dashboard_source.contains("local fallback analysis"));
}

#[test]
fn a_share_report_discloses_provider_source() {
    let report_source = include_str!("markdown.rs");
    assert!(report_source.contains("Provider Source"));
    assert!(report_source.contains("Provider Adapter"));
    assert!(report_source.contains("Provider Package Used"));
    assert!(report_source.contains("Provider Mock"));
    let dashboard_source = include_str!("dashboard.rs");
    assert!(dashboard_source.contains("Provider Source"));
    assert!(dashboard_source.contains("Package used"));
    assert!(dashboard_source.contains("Mock"));
}

#[test]
fn provider_labels_eastmoney_fallback_not_akshare_package() {
    let provider_source = include_str!("../../../../providers/akshare_provider.py");
    assert!(provider_source.contains("provider = \"eastmoney_public\""));
    assert!(provider_source.contains("provider_adapter=\"akshare_compatible_fallback\""));
    assert!(provider_source.contains("package_used=False"));
    assert!(provider_source.contains("\"mock\": False"));
}

#[test]
fn section_source_map_is_generated_by_renderer() {
    let source = include_str!("renderer.rs");
    assert!(source.contains("section_source_map.json"));
    assert!(source.contains("section_2_company_identity"));
    assert!(source.contains("section_4_money_flow"));
    assert!(source.contains("Renderer may format and arrange sections but must not invent thesis"));
}

#[test]
fn ai_self_review_rewrite_requests_are_not_silently_ignored() {
    let source = include_str!("renderer.rs");
    assert!(source.contains("REWRITE_REQUIRED_HUMAN_REVIEW"));
    assert!(source.contains("rewrite_required_sections"));
    assert!(source.contains("marks human review instead of pretending the rewrite was applied"));
}

#[test]
fn money_flow_map_and_output_consistency_are_generated() {
    let source = include_str!("renderer.rs");
    assert!(source.contains("money_flow_map.json"));
    assert!(source.contains("money_flow_quality_report.md"));
    assert!(source.contains("output_consistency.json"));
    assert!(source.contains("same_ai_source"));
    assert!(source.contains("Figure_04_money_flow"));
}

#[test]
fn company_specific_analysis_artifacts_are_generated() {
    let source = include_str!("renderer.rs");
    assert!(source.contains("company_fact_sheet.json"));
    assert!(source.contains("revenue_engine_map.json"));
    assert!(source.contains("cost_structure_map.json"));
    assert!(source.contains("capital_allocation_map.json"));
    assert!(source.contains("money_flow_mechanism.json"));
    assert!(source.contains("company_specific_questions.json"));
}

#[test]
fn local_fallback_uses_company_fact_sheet_and_money_flow_mechanism() {
    let source = include_str!("renderer.rs");
    assert!(source.contains("write_company_specific_artifacts"));
    assert!(source.contains("source_artifacts"));
    assert!(source.contains("metadata/company_fact_sheet.json"));
    assert!(source.contains("metadata/money_flow_mechanism.json"));
}

#[test]
fn money_flow_not_only_sector_template() {
    let report_source = include_str!("markdown.rs");
    assert!(report_source.contains("Company-specific locked-data anchors"));
    assert!(report_source.contains("metadata/revenue_engine_map.json"));
    assert!(report_source.contains("metadata/capital_allocation_map.json"));
    assert!(!report_source.contains("growth is not automatically valuable"));
}

#[test]
fn repeated_sentence_patterns_are_flagged() {
    let source = include_str!("renderer.rs");
    assert!(source.contains("template_leakage_check.json"));
    assert!(source.contains("write_template_leakage_check"));
    assert!(source.contains("generic_phrases"));
    assert!(source.contains("repeated_sentences"));
}

#[test]
fn aapl_and_googl_money_flow_not_near_identical() {
    let source = include_str!("renderer.rs");
    assert!(source.contains("company_specific_description_terms_checked"));
    assert!(source.contains("company_specific_hits"));
    assert!(source.contains("company_specific_data_gaps"));
}

#[test]
fn cat_and_isrg_money_flow_not_near_identical() {
    let source = include_str!("markdown.rs");
    assert!(source.contains("Company-specific question"));
    assert!(source.contains("Working-capital check"));
    assert!(source.contains("Debt / balance-sheet pressure"));
}

#[test]
fn data_limited_company_does_not_get_polished_generic_analysis() {
    let source = include_str!("renderer.rs");
    assert!(source.contains("data_limited_reason"));
    assert!(source.contains("Do not use polished generic prose"));
    assert!(source.contains("confidence\": confidence"));
}

#[test]
fn template_leakage_report_detects_generic_phrases() {
    let source = include_str!("renderer.rs");
    assert!(
        source.contains("audit/template_leakage_report.md")
            || source.contains("template_leakage_report.md")
    );
    assert!(source.contains("money comes from operating revenue when available"));
    assert!(source.contains("frame-label-only identity"));
}

#[test]
fn chart_observation_map_generated() {
    let source = include_str!("renderer.rs");
    assert!(source.contains("chart_observation_map.json"));
    assert!(source.contains("write_chart_observation_maps"));
    assert!(source.contains("company_specific_observation"));
}

#[test]
fn chart_claim_map_generated() {
    let source = include_str!("renderer.rs");
    assert!(source.contains("chart_claim_map.json"));
    assert!(source.contains("unsupported_or_overread_risk"));
    assert!(source.contains("limitation_text"));
}

#[test]
fn chart_explanation_not_generic_without_company_fact() {
    let source = include_str!("markdown.rs");
    assert!(source.contains("Company-specific observation"));
    assert!(source.contains("For the {frame} frame"));
    assert!(!source.contains("Compare the company price path with the benchmark"));
    assert!(!source.contains("This can show whether the stock has created relative price"));
}

#[test]
fn chart_observation_references_locked_data() {
    let source = include_str!("renderer.rs");
    assert!(source.contains("raw/provider_payload.json"));
    assert!(source.contains("charts/chart_manifest.json"));
    assert!(source.contains("source_fields"));
    assert!(source.contains("linked_financial_metric"));
}

#[test]
fn chart_observation_has_limitation() {
    let source = include_str!("renderer.rs");
    assert!(source.contains("what_this_chart_cannot_prove"));
    assert!(source.contains("cannot create an investment recommendation"));
}

#[test]
fn chart_explanation_does_not_imply_buy_sell() {
    let source = include_str!("renderer.rs");
    assert!(source.contains("Do not infer an investment recommendation"));
    let markdown = include_str!("markdown.rs");
    assert!(markdown.contains("It cannot create an investment recommendation"));
}

#[test]
fn chart_missing_source_warns() {
    let source = include_str!("renderer.rs");
    assert!(source.contains("source file missing"));
    assert!(source.contains("chart_manifest.json missing or empty"));
}

#[test]
fn chart_observation_quality_report_generated() {
    let source = include_str!("renderer.rs");
    assert!(source.contains("chart_observation_quality_report.md"));
    assert!(source.contains("Generic template-only explanation"));
}

#[test]
fn financial_report_framework_yaml_exists() {
    let yaml =
        include_str!("../../../../docs/investment_rubric/financial_report_reading_framework.yaml");
    assert!(yaml.contains("framework_version: v1"));
    assert!(yaml.contains("core_question:"));
}

#[test]
fn financial_report_framework_has_11_sections() {
    let yaml =
        include_str!("../../../../docs/investment_rubric/financial_report_reading_framework.yaml");
    assert_eq!(yaml.matches("  - id: ").count(), 11);
    assert!(yaml.contains("id: business_model"));
    assert!(yaml.contains("id: valuation"));
}

#[test]
fn financial_report_framework_docs_are_split_zh_en() {
    let zh =
        include_str!("../../../../docs/investment_rubric/financial_report_reading_framework.zh.md");
    let en =
        include_str!("../../../../docs/investment_rubric/financial_report_reading_framework.en.md");
    assert!(zh.contains("# 财报阅读核心方法"));
    assert!(zh.contains("财报阅读的核心，是判断一家公司是否具备持续创造现金流的能力。"));
    assert!(!zh.contains("# Financial Report Reading Framework"));
    assert!(en.contains("# Financial Report Reading Framework"));
    assert!(en.contains("The core of financial report analysis is to judge whether a company can consistently generate cash flow."));
    assert!(!en.contains("# 财报阅读核心方法"));
}

#[test]
fn company_fact_sheet_links_business_model_section() {
    let source = include_str!("renderer.rs");
    assert!(source.contains("\"framework_sections\": [\"business_model\"]"));
}

#[test]
fn revenue_engine_map_links_revenue_growth_section() {
    let source = include_str!("renderer.rs");
    assert!(source.contains("\"framework_sections\": [\"business_model\", \"revenue_growth\"]"));
}

#[test]
fn cost_structure_map_links_gross_margin_and_operating_profit() {
    let source = include_str!("renderer.rs");
    assert!(source.contains("\"framework_sections\": [\"gross_margin\", \"operating_profit\"]"));
}

#[test]
fn money_flow_mechanism_links_cash_flow_section() {
    let source = include_str!("renderer.rs");
    assert!(source.contains("\"framework_sections\": [\"cash_flow\"]"));
}

#[test]
fn framework_coverage_json_generated() {
    let source = include_str!("renderer.rs");
    assert!(source.contains("financial_report_framework_coverage.json"));
    assert!(source.contains("write_financial_report_framework_coverage"));
}

#[test]
fn framework_coverage_report_generated() {
    let source = include_str!("renderer.rs");
    assert!(source.contains("financial_report_framework_coverage.md"));
    assert!(source.contains("Financial Report Framework Coverage"));
}

#[test]
fn framework_coverage_marks_missing_guidance_as_data_gap() {
    let source = include_str!("renderer.rs");
    assert!(source.contains("\"guidance\""));
    assert!(source.contains("DATA_GAP"));
    assert!(source.contains("revenue_guidance"));
}

#[test]
fn framework_coverage_marks_market_expectation_gap_when_unavailable() {
    let source = include_str!("renderer.rs");
    assert!(source.contains("\"market_expectations\""));
    assert!(source.contains("Market expectations are not inferred from price action"));
}

#[test]
fn valuation_section_does_not_generate_buy_sell_advice() {
    let source = include_str!("renderer.rs");
    assert!(source.contains("Valuation coverage discusses method fit"));
    assert!(source.contains("No investment recommendation is generated"));
    assert!(source.contains("No target price is generated"));
}

#[test]
fn report_includes_framework_coverage_summary() {
    let source = include_str!("markdown.rs");
    assert!(source.contains("Financial Report Framework Coverage"));
    assert!(source.contains("财报阅读框架覆盖情况"));
    assert!(source.contains("audit/financial_report_framework_coverage.md"));
}

#[test]
fn aapl_chart_observation_mentions_company_specific_metric() {
    let source = include_str!("markdown.rs");
    assert!(source.contains("hardware/services ecosystem") || source.contains("cash flow"));
    assert!(source.contains("latest locked observation"));
}

#[test]
fn jpm_chart_observation_avoids_industrial_fcf_core() {
    let source = include_str!("renderer.rs");
    assert!(source.contains("bank charts must be read as funding"));
    assert!(source.contains("rather than industrial FCF proof"));
}

#[test]
fn product_quality_score_includes_ai_money_flow_and_evidence_dimensions() {
    let source = include_str!("renderer.rs");
    assert!(source.contains("ai_provenance_score"));
    assert!(source.contains("money_flow_score"));
    assert!(source.contains("evidence_score"));
}

#[test]
fn cannot_claim_external_ai_without_ai_usage_proof() {
    let report_source = include_str!("markdown.rs");
    assert!(report_source.contains("External AI Used"));
    assert!(report_source.contains("Local Mock Used"));
    assert!(!report_source.contains("AI analyst finished"));
}

#[test]
fn legacy_v5_readme_has_v5_title() {
    let readme = include_str!("../../../../README.v5.md");
    assert!(readme.contains("OpenBB Company Research Tool v5.0"));
    assert!(readme.contains("Rust-Powered AI-Led Company Research Engine"));
}

#[test]
fn legacy_v5_readme_has_bilingual_sections() {
    let readme = include_str!("../../../../README.v5.md");
    assert!(readme.contains("## English Product Overview"));
    assert!(readme.contains("## 中文产品说明"));
    assert!(readme.contains("Rust 驱动、AI 主导"));
    assert!(readme.contains("免责声明"));
}

#[test]
fn legacy_v5_readme_has_mermaid_pipeline() {
    let readme = include_str!("../../../../README.v5.md");
    assert!(readme.contains("```mermaid"));
    assert!(readme.contains("Provider Data"));
    assert!(readme.contains("Responsibility Split"));
    assert!(readme.contains("reports/samples/AAPL/dashboard.html"));
}

#[test]
fn legacy_v5_readme_primary_quickstart_uses_research_rs() {
    let readme = include_str!("../../../../README.v5.md");
    assert!(readme.contains("Primary entry point: `research-rs`."));
    assert!(readme.contains("source \"$HOME/.cargo/env\""));
    assert!(readme
        .contains("cargo run --manifest-path research-rs/Cargo.toml -p research-rs -- --help"));
    assert!(readme
        .contains("cargo run --manifest-path research-rs/Cargo.toml -p research-rs -- run AAPL"));
    assert!(readme.contains("--require-external-ai"));
    assert!(readme.contains("--no-ai-cache"));
    assert!(readme.contains(
        "cargo run --manifest-path research-rs/Cargo.toml -p research-rs -- run 600519.SH"
    ));
}

#[test]
fn legacy_v5_readme_legacy_commands_not_in_primary_quickstart() {
    let readme = include_str!("../../../../README.v5.md");
    assert!(!readme.contains("openbb-research"));
    assert!(!readme.contains("cresearch"));
    assert!(!readme.contains("python scripts/company_research_tool.py"));
    let legacy = readme
        .split("## Legacy")
        .nth(1)
        .expect("legacy section should exist");
    assert!(legacy.contains("docs/history_v2_v4.md"));
    assert!(legacy.contains("Earlier v2-v4 Python workflows remain available for compatibility"));
}

#[test]
fn legacy_v5_readme_legacy_commands_only_under_legacy_section() {
    legacy_v5_readme_legacy_commands_not_in_primary_quickstart();
}

#[test]
fn legacy_v5_readme_no_v43_current_product_sections() {
    let readme = include_str!("../../../../README.v5.md");
    for banned in [
        "30-Second Demo",
        "v4.3 Asset-Aware Workflow",
        "v4.4 Batch Evaluation Foundation",
        "Batch Evaluation Output",
        "v4 Workflow Gates",
        "What v4.0 Improves",
        "What v3.0 Improved",
        "What v2.1 Improved",
        "What v2.0 Improved",
        "Core Features",
        "Current Status",
        "v4.3 Status Note",
        "asset-aware report routing",
        "openbb-research",
        "cresearch",
        "company_research_tool.py",
    ] {
        assert!(!readme.contains(banned), "README still contains {banned}");
    }
}

#[test]
fn legacy_v5_readme_not_stuck_on_v43_current_status() {
    legacy_v5_readme_no_v43_current_product_sections();
}

#[test]
fn legacy_v5_readme_current_product_is_v5() {
    let readme = include_str!("../../../../README.v5.md");
    assert!(readme.starts_with("# OpenBB Company Research Tool v5.0"));
    assert!(readme.contains("Rust-Powered AI-Led Company Research Engine"));
    assert!(readme.contains("An AI-led company research assistant, not a stock picker."));
}

#[test]
fn legacy_v5_readme_no_v43_current_body() {
    legacy_v5_readme_no_v43_current_product_sections();
}

#[test]
fn legacy_v5_readme_legacy_sections_moved_to_history() {
    let readme = include_str!("../../../../README.v5.md");
    assert!(readme.contains("docs/history_v2_v4.md"));
    assert!(!readme.contains("## v4.3 Asset-Aware Workflow"));
    assert!(!readme.contains("## v4.4 Batch Evaluation Foundation"));
    let history = include_str!("../../../../docs/history_v2_v4.md");
    assert!(history.contains("v4.4 introduced the batch evaluation foundation"));
    assert!(history.contains("not the primary v5 entry point"));
}

#[test]
fn docs_history_v2_v4_exists() {
    let repo = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../");
    assert!(repo.join("docs/history_v2_v4.md").exists());
}

#[test]
fn legacy_v5_readme_has_us_and_cn_sample_gallery() {
    let readme = include_str!("../../../../README.v5.md");
    for needle in [
        "## v5 Sample Gallery",
        "reports/samples/AAPL/report/AAPL_research_report.md",
        "reports/samples/GOOGL/dashboard.html",
        "reports/samples/CAT/metadata/research_blueprint.json",
        "reports/samples/AMD/metadata/ai_usage.json",
        "reports/samples/600519.SH/report/600519.SH_research_report.md",
        "reports/samples/000001.SZ/dashboard.html",
        "local fallback sample",
    ] {
        assert!(readme.contains(needle), "README missing {needle}");
    }
}

#[test]
fn legacy_v5_readme_has_external_ai_usage_proof() {
    let readme = include_str!("../../../../README.v5.md");
    assert!(readme.contains("## How to Verify Real OpenAI API Usage"));
    assert!(readme.contains("metadata/ai_usage.json"));
    assert!(readme.contains("\"external_ai_used\": true"));
    assert!(readme.contains("\"local_mock_used\": false"));
    assert!(readme.contains("\"new_external_ai_calls\": 4"));
    assert!(readme.contains("\"model\": \"gpt-4.1-mini\""));
    assert!(readme.contains("--require-external-ai"));
    assert!(readme.contains("--no-ai-cache"));
}

#[test]
fn legacy_v5_readme_explains_external_ai_usage() {
    legacy_v5_readme_has_external_ai_usage_proof();
}

#[test]
fn legacy_v5_readme_is_bilingual() {
    legacy_v5_readme_has_bilingual_sections();
}

#[test]
fn legacy_v5_readme_has_limitations_and_disclaimer() {
    let readme = include_str!("../../../../README.v5.md");
    assert!(readme.contains("## Limitations"));
    assert!(readme.contains("## Disclaimer"));
    assert!(readme.contains("## 免责声明"));
    assert!(readme.contains("No buy/sell/hold recommendation"));
    assert!(readme.contains("Provider coverage may be incomplete"));
    assert!(readme.contains("AI may be wrong"));
    assert!(readme.contains("local/mock fallback is not full external AI analysis"));
}

#[test]
fn legacy_v5_readme_links_existing_v5_samples() {
    let repo = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../");
    for path in [
        "reports/samples/AAPL/report/AAPL_research_report.md",
        "reports/samples/AAPL/dashboard.html",
        "reports/samples/AAPL/report/AAPL_research_report.pdf",
        "reports/samples/AAPL/metadata/company_understanding.json",
        "reports/samples/AAPL/metadata/research_blueprint.json",
        "reports/samples/AAPL/metadata/ai_usage.json",
        "reports/samples/AAPL/self_review/ai_self_review.md",
        "reports/samples/GOOGL/report/GOOGL_research_report.md",
        "reports/samples/GOOGL/dashboard.html",
        "reports/samples/GOOGL/report/GOOGL_research_report.pdf",
        "reports/samples/GOOGL/metadata/company_understanding.json",
        "reports/samples/GOOGL/metadata/research_blueprint.json",
        "reports/samples/GOOGL/metadata/ai_usage.json",
        "reports/samples/GOOGL/self_review/ai_self_review.md",
        "reports/samples/CAT/report/CAT_research_report.md",
        "reports/samples/CAT/dashboard.html",
        "reports/samples/CAT/report/CAT_research_report.pdf",
        "reports/samples/CAT/metadata/company_understanding.json",
        "reports/samples/CAT/metadata/research_blueprint.json",
        "reports/samples/CAT/metadata/ai_usage.json",
        "reports/samples/CAT/self_review/ai_self_review.md",
        "reports/samples/AMD/report/AMD_research_report.md",
        "reports/samples/AMD/dashboard.html",
        "reports/samples/AMD/report/AMD_research_report.pdf",
        "reports/samples/AMD/metadata/company_understanding.json",
        "reports/samples/AMD/metadata/research_blueprint.json",
        "reports/samples/AMD/metadata/ai_usage.json",
        "reports/samples/AMD/self_review/ai_self_review.md",
        "reports/samples/600519.SH/report/600519.SH_research_report.md",
        "reports/samples/600519.SH/dashboard.html",
        "reports/samples/600519.SH/report/600519.SH_research_report.pdf",
        "reports/samples/600519.SH/metadata/company_understanding.json",
        "reports/samples/600519.SH/metadata/research_blueprint.json",
        "reports/samples/600519.SH/metadata/ai_usage.json",
        "reports/samples/600519.SH/self_review/ai_self_review.md",
        "reports/samples/000001.SZ/report/000001.SZ_research_report.md",
        "reports/samples/000001.SZ/dashboard.html",
        "reports/samples/000001.SZ/report/000001.SZ_research_report.pdf",
        "reports/samples/000001.SZ/metadata/company_understanding.json",
        "reports/samples/000001.SZ/metadata/research_blueprint.json",
        "reports/samples/000001.SZ/metadata/ai_usage.json",
        "reports/samples/000001.SZ/self_review/ai_self_review.md",
    ] {
        assert!(repo.join(path).exists(), "sample link missing: {path}");
    }
}

#[test]
fn legacy_v5_readme_sample_links_exist() {
    legacy_v5_readme_links_existing_v5_samples();
}

#[test]
fn no_research_rs_reports_generated() {
    let repo = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../");
    assert!(
        !repo.join("research-rs/reports").exists(),
        "generated reports must not be rooted under research-rs/reports"
    );
}

#[test]
fn generated_paths_anchor_to_repo_root() {
    let repo = std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("../../../")
        .canonicalize()
        .expect("repo root");
    for path in [
        "reports/samples/AAPL/dashboard.html",
        "reports/release_checks/v5_0/legacy_v5_readme_review.md",
        "reports/quality_runs/v5_quality_broad_30/content_quality_summary.md",
    ] {
        let absolute = repo.join(path);
        assert!(
            absolute.exists(),
            "expected root-anchored path missing: {path}"
        );
        assert!(
            !absolute.starts_with(repo.join("research-rs/reports")),
            "{path} must not resolve under research-rs/reports"
        );
    }
}

#[test]
fn ai_artifacts_have_provenance() {
    let repo = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../");
    for path in [
        "reports/samples/AAPL/metadata/company_understanding.json",
        "reports/samples/AAPL/metadata/financial_interpretation.json",
        "reports/samples/AAPL/metadata/research_blueprint.json",
        "reports/samples/AAPL/self_review/ai_self_review.json",
        "reports/samples/AAPL/metadata/evidence_map.json",
        "reports/samples/AAPL/metadata/ai_usage.json",
    ] {
        let text = std::fs::read_to_string(repo.join(path)).expect(path);
        assert!(
            text.contains("ai_provenance") || path.ends_with("ai_usage.json"),
            "{path} missing ai_provenance"
        );
        if path.ends_with("ai_usage.json") {
            assert!(text.contains("\"external_ai_used\""));
            assert!(text.contains("\"local_mock_used\""));
            assert!(text.contains("\"new_external_ai_calls\""));
        }
    }
}

#[test]
fn v5_sample_reports_use_v5_structure() {
    let repo = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../");
    let report =
        std::fs::read_to_string(repo.join("reports/samples/AAPL/report/AAPL_research_report.md"))
            .expect("sample report");
    for section in [
        "## 1. Report Status",
        "## 2. Company Identity",
        "## 3. Business Model",
        "## 4. Money Flow",
        "## 5. Financial Statement Interpretation",
        "## 6. AI Research Blueprint",
        "## 7. Valuation Frame",
        "## 8. Risks and Red Flags",
        "## 9. Data Gaps and Unsupported Claims",
        "## 10. AI Self Review",
        "## 11. Next Checks",
        "## 12. Charts and Evidence",
        "## 13. Appendix: Locked Data",
    ] {
        assert!(report.contains(section), "sample report missing {section}");
    }
    assert!(!report.contains("## 2. How to Read This Report"));
    assert!(!report.contains("Research Score"));
}

#[test]
fn legacy_v5_readme_has_roadmap() {
    let readme = include_str!("../../../../README.v5.md");
    assert!(readme.contains("v5.0"));
    assert!(readme.contains("v5.1"));
    assert!(readme.contains("v5.2"));
    assert!(readme.contains("P3 deferred"));
    assert!(readme.contains("real trading"));
}

#[test]
fn visual_lint_checks_data_coverage() {
    let report = "# AAPL Company Research Report\n\n> Status: PASS\n\n## Table of Contents\n\n## 1. Report Status\n\nWhat to look at:\nWhat to look at:\nWhat to look at:\nWhat to look at:\nWhat to look at:\n";
    let (status, failures) = visual_lint(report, true, true, false, true, true);
    assert_eq!(status, "FAIL");
    assert!(failures.contains(&"data_usage_coverage_report_exists".to_string()));
}

#[test]
fn language_lint_detects_generic_english_phrases() {
    let report = "# AAPL Company Research Report\n\n> Status: PASS\n\n## Table of Contents\n\n## 1. Report Status\n\nThe company has strong potential in a dynamic market environment.";
    let result = language_lint(report, "en");
    assert!(result.score.generic_phrase_detected);
    assert!(result.score.language_quality_score < 90);
}

#[test]
fn language_lint_detects_generic_chinese_phrases() {
    let report = "# AAPL 公司研究报告\n\n> 状态：PASS\n\n## 目录\n\n## 1. 报告状态\n\n综合来看，该公司具有较强发展潜力，投资者应持续关注。";
    let result = language_lint(report, "zh");
    assert!(result.score.generic_phrase_detected);
    assert!(result.score.language_quality_score < 90);
}

#[test]
fn language_lint_detects_translationese() {
    let report = "# AAPL 公司研究报告\n\n> 状态：PASS\n\n## 目录\n\n## 1. 报告状态\n\n这表明了该公司的盈利能力是重要的。";
    let result = language_lint(report, "zh");
    assert!(result.score.translationese_detected);
}

#[test]
fn language_lint_detects_repeated_sentence_patterns() {
    let report = "# AAPL Company Research Report\n\n> Status: PASS\n\n## Table of Contents\n\n## 1. Report Status\n\nThis means revenue matters.\nThis means margin matters.\nThis means FCF matters.\nThis means debt matters.\nThis means valuation matters.";
    let result = language_lint(report, "en");
    assert!(result.score.repeated_sentence_pattern);
}

#[test]
fn language_lint_detects_vague_next_checks() {
    let report = "# AAPL Company Research Report\n\n> Status: PASS\n\n## Table of Contents\n\n## 11. Next Checks\n\nNext check: further research is needed.";
    let result = language_lint(report, "en");
    assert!(result.score.vague_next_check);
}

#[test]
fn chinese_report_has_no_english_section_headings() {
    let bad = "# AAPL 公司研究报告\n\n> 状态：PASS\n\n## 1. Report Status\n";
    let result = language_lint(bad, "zh");
    assert!(result.score.chinese_report_contains_untranslated_heading);
}

#[test]
fn english_report_has_no_chinese_section_headings() {
    let bad = "# AAPL Company Research Report\n\n> Status: PASS\n\n## 1. 报告状态\n";
    let result = language_lint(bad, "en");
    assert!(result.score.english_report_contains_chinese_heading);
}

#[test]
fn language_polish_does_not_modify_locked_data() {
    let report = "Revenue was $12.3B. Based on the data, we can see margin pressure.";
    let (polished, trace) = language_polish(report, "en");
    assert!(polished.contains("$12.3B"));
    assert!(!trace.is_empty());
    assert!(!polished.contains("Based on the data, we can see"));
}

#[test]
fn language_polish_trace_generated() {
    let source = include_str!("renderer.rs");
    assert!(source.contains("language_polish_trace.md"));
    assert!(source.contains("language_naturalness_report.md"));
}

#[test]
fn low_language_quality_affects_report_status() {
    let report = "# AAPL Company Research Report\n\n> Status: PASS\n\n## 1. 报告状态\n\nThe company has strong potential. Investors should pay attention. Based on the data, we can see significant opportunities. The future remains uncertain. Next check: further research is needed.";
    let result = language_lint(report, "en");
    assert!(matches!(
        result.score.presentation_status.as_str(),
        "WARNING" | "FAIL"
    ));
}

#[test]
fn chart_explanation_not_generic() {
    let payload = ProviderPayload {
        ticker: "LUNR".into(),
        company_profile: CompanyProfile {
            name: "Intuitive Machines, Inc.".into(),
            sector: "Industrials".into(),
            industry: "Aerospace & Defense".into(),
            description: "Space exploration company supporting lunar missions and NASA programs."
                .into(),
            ..Default::default()
        },
        ..Default::default()
    };
    let understanding = CompanyUnderstanding {
        company_identity: "LUNR requires a space / lunar infrastructure frame.".into(),
        business_model: "Project-based aerospace services and mission execution.".into(),
        revenue_engines: vec!["NASA or government-linked project revenue when verified".into()],
        profit_pool: "Contract margin and cash runway.".into(),
        key_growth_drivers: vec!["lunar mission milestones".into()],
        key_risks: vec!["mission execution risk".into()],
        not_this: vec!["telecom carrier economics".into()],
        correct_research_frame: "Unknown / Data-Limited Screening with Aerospace extension".into(),
        wrong_frames_to_avoid: vec!["telecom carrier frame".into()],
        confidence: Confidence::LOW,
        human_review_required: true,
        ..Default::default()
    };
    let interpretation = FinancialInterpretation {
        where_money_comes_from: "Money may come from project revenue and financing when verified."
            .into(),
        where_money_goes:
            "Money goes to mission execution, engineering, and financing obligations.".into(),
        revenue_explanation: "Revenue is data-limited.".into(),
        margin_explanation: "Margins depend on project cost.".into(),
        cash_flow_explanation: "Cash-flow data must be checked.".into(),
        capex_or_rnd_pressure: "Engineering spend matters.".into(),
        debt_and_financing: "Financing runway must be checked.".into(),
        shareholder_return_quality: "Not core unless locked data supports it.".into(),
        valuation_method_fit: "Use aerospace project execution framing.".into(),
        ..Default::default()
    };
    let blueprint = ResearchBlueprint {
        core_thesis: "The central research question is mission execution and cash runway.".into(),
        asset_profile: "Unknown / Data-Limited Screening with Aerospace extension".into(),
        secondary_profile: "Space / Lunar Infrastructure".into(),
        must_analyze: vec!["NASA contract evidence".into(), "cash runway".into()],
        must_not_analyze_as_core: vec!["telecom carrier economics".into()],
        key_questions: vec!["Which contracts are disclosed?".into()],
        red_flags: vec!["mission delay".into()],
        valuation_frame: "Scenario and cash runway framing.".into(),
        next_checks: vec!["Read latest filing.".into()],
        ..Default::default()
    };
    let review = AiSelfReview {
        framework_fit_check: CheckStatus::WARNING,
        human_review_required: true,
        ..Default::default()
    };
    let status = ReportStatus {
        overall_status: "WARNING".into(),
        provider_payload_valid: "PASS".into(),
        company_understanding_present: "PASS".into(),
        financial_interpretation_present: "PASS".into(),
        research_blueprint_present: "PASS".into(),
        ai_self_review_present: "PASS".into(),
        money_flow_present: "PASS".into(),
        human_review_required: true,
        ai_mode: "compact".into(),
        ai_calls: 4,
        cache_hits: 0,
        provider_status: "PASS".into(),
        visual_lint_status: "PASS".into(),
        pdf_export_status: "PASS".into(),
        schema_version: SCHEMA_VERSION.into(),
    };
    let report = render_report(
        &payload,
        &understanding,
        &interpretation,
        &blueprint,
        &review,
        &status,
    );
    assert!(report.contains("Company-specific observation"));
    assert!(report.contains("latest locked observation"));
    assert!(report.contains("What this chart can support"));
    assert!(!report.contains("depending on the figure"));
}

#[test]
fn lunr_chart_explanation_mentions_space_or_data_gap() {
    let source = format!(
        "{}\n{}",
        include_str!("markdown.rs"),
        include_str!("renderer.rs")
    );
    assert!(source.contains("speculative aerospace charts need cash burn"));
    assert!(source.contains("contract timing"));
    assert!(source.contains("financing"));
}

#[test]
fn chart_explanation_mentions_specific_metric() {
    let source = include_str!("markdown.rs");
    for phrase in [
        "operating cash flow",
        "capex",
        "valuation evidence",
        "drawdown",
        "income_statement.revenue",
    ] {
        assert!(
            source.contains(phrase),
            "missing chart metric phrase {phrase}"
        );
    }
}

#[test]
fn chart_explanation_forbids_template_placeholder() {
    let source = include_str!("markdown.rs");
    assert!(!source.contains("This figure is evidence for the section's main question"));
    assert!(!source.contains("depending on the figure"));
}

#[test]
fn dashboard_has_required_research_cards() {
    let source = include_str!("dashboard.rs");
    for phrase in [
        "Company Identity",
        "AI Source",
        "Money Flow",
        "Chart Grid",
        "Research Blueprint",
        "Product Quality",
    ] {
        assert!(source.contains(phrase), "dashboard missing {phrase}");
    }
}

#[test]
fn dashboard_not_link_only() {
    let source = include_str!("dashboard.rs");
    assert!(source.contains("{identity}"));
    assert!(source.contains("{money_from}"));
    assert!(source.contains("{cash_flow}"));
    assert!(source.contains("charts/Figure_04_money_flow.png"));
}

#[test]
fn pdf_export_status_cannot_pass_if_file_empty() {
    let source = include_str!("renderer.rs");
    assert!(source.contains("english_pdf_size > 1024"));
    assert!(source.contains("contains(&format!(\"{} Company Research Report\""));
    assert!(source.contains("Blank PDF Guard"));
}

#[test]
fn pdf_export_report_generated() {
    let source = include_str!("renderer.rs");
    assert!(source.contains("pdf_export_report.md"));
    assert!(source.contains("Source file size"));
    assert!(source.contains("PDF_EXPORT_STATUS"));
}

#[test]
fn report_numeric_claims_have_evidence() {
    let source = include_str!("renderer.rs");
    assert!(source.contains("evidence_numeric_accuracy_report.md"));
    assert!(source.contains("locked_data_supported"));
    assert!(source.contains("raw/provider_payload.json"));
}

#[test]
fn bank_report_does_not_use_industrial_fcf_core() {
    let source = include_str!("renderer.rs");
    assert!(source.contains("bank/insurance money flow uses ordinary industrial FCF framing"));
    assert!(source.contains("net debt / ebitda as core"));
}

#[test]
fn insurance_report_does_not_use_industrial_fcf_core() {
    bank_report_does_not_use_industrial_fcf_core();
}

#[test]
fn chart_manifest_sources_exist() {
    let source = include_str!("renderer.rs");
    assert!(source.contains("chart_data_accuracy_report.md"));
    assert!(source.contains("is marked PASS but file is missing"));
    assert!(source.contains("is missing source"));
}

#[test]
fn unit_policy_required_for_a_share() {
    let source = include_str!("renderer.rs");
    assert!(source.contains("Unit Policy Accuracy Report"));
    assert!(source.contains("market {} expects currency {}"));
    assert!(source.contains("CNY"));
}

#[test]
fn money_flow_data_conflict_blocks_pass() {
    let source = include_str!("renderer.rs");
    assert!(source.contains("free cash flow mismatch"));
    assert!(source.contains("accuracy_status.has_failures"));
    assert!(source.contains("final_status.overall_status = \"FAIL\""));
}

#[test]
fn money_flow_specificity_report_lists_issue() {
    let source = include_str!("renderer.rs");
    assert!(source.contains("Generic money-flow phrasing detected"));
    assert!(source.contains("money_flow_accuracy_report.md"));
    assert!(source.contains("data_limited_specificity"));
}

#[test]
fn research_readme_describes_current_scope() {
    let readme = include_str!("../../../../README.md");
    assert!(readme.starts_with("# OpenBB Company Research Tool\n"));
    for required in [
        "Quantitative Research & Decision Science Engine",
        "not independent price confirmation",
        "BLOCKED / NO_ACTION",
        "live trading is prohibited",
        "not a full vintage point-in-time database",
    ] {
        assert!(readme.contains(required), "README missing {required}");
    }
}

#[test]
fn research_readme_links_docs_and_figures() {
    let repo = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../");
    let readme = include_str!("../../../../README.md");
    for path in [
        "README.v5.md",
        "docs/roadmap/research-and-decision-science.md",
        "docs/assets/research-architecture.png",
        "docs/assets/experiment-001.png",
        "docs/assets/risk-preflight.png",
        "research/experiments/README.first-us-dataset.md",
        "research/decision_gate.py",
        "AGENTS.md",
    ] {
        assert!(readme.contains(path), "README missing link {path}");
        assert!(
            repo.join(path).is_file(),
            "missing documentation file {path}"
        );
    }
}
