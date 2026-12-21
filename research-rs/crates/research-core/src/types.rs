use serde::{Deserialize, Serialize};

pub const SCHEMA_VERSION: &str = "v5.0.0";

pub fn default_schema_version() -> String {
    SCHEMA_VERSION.to_string()
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct ProviderPayload {
    #[serde(default = "default_schema_version")]
    pub schema_version: String,
    pub ticker: String,
    pub market: String,
    pub provider: String,
    #[serde(default)]
    pub provider_status: String,
    pub fetched_at: String,
    pub company_profile: CompanyProfile,
    #[serde(default)]
    pub price_history: Vec<PricePoint>,
    #[serde(default)]
    pub income_statement: Vec<StatementRow>,
    #[serde(default)]
    pub balance_sheet: Vec<StatementRow>,
    #[serde(default)]
    pub cash_flow: Vec<StatementRow>,
    #[serde(default)]
    pub valuation_snapshot: serde_json::Value,
    #[serde(default)]
    pub segments: Vec<serde_json::Value>,
    #[serde(default)]
    pub data_coverage: serde_json::Value,
    #[serde(default)]
    pub missing_fields: Vec<String>,
    #[serde(default)]
    pub metadata: ProviderMetadata,
    #[serde(default)]
    pub error: Option<ProviderError>,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct ValuationSnapshot {
    pub pe: Option<f64>,
    pub ps: Option<f64>,
    pub pb: Option<f64>,
    pub ev_revenue: Option<f64>,
    pub ev_ebitda: Option<f64>,
    pub market_cap: Option<f64>,
    pub raw_keys: Vec<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct NormalizedFinancials {
    #[serde(default = "default_schema_version")]
    pub schema_version: String,
    pub ticker: String,
    pub reporting_currency: String,
    pub income_statement: Vec<StatementRow>,
    pub balance_sheet: Vec<StatementRow>,
    pub cash_flow: Vec<StatementRow>,
    pub valuation_snapshot: ValuationSnapshot,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct NormalizedPriceHistory {
    #[serde(default = "default_schema_version")]
    pub schema_version: String,
    pub ticker: String,
    pub price_currency: String,
    pub points: Vec<PricePoint>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub price_history_scope: Option<PriceHistoryScope>,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct CompanyProfile {
    pub name: String,
    pub sector: String,
    pub industry: String,
    pub description: String,
    pub exchange: String,
    pub currency: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct PricePoint {
    pub date: String,
    pub close: Option<f64>,
    pub volume: Option<f64>,
    pub open: Option<f64>,
    pub high: Option<f64>,
    pub low: Option<f64>,
    pub adjusted_close: Option<f64>,
    pub dividend: Option<f64>,
    pub split_ratio: Option<f64>,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct PriceHistoryScope {
    pub contract_version: String,
    pub requested_range: String,
    pub returned_count: usize,
    pub first_date: Option<String>,
    pub last_date: Option<String>,
    pub price_basis: String,
    pub calendar_verified: bool,
    pub adjustment_verified: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct StatementRow {
    pub period: String,
    pub metric: String,
    pub value: Option<f64>,
    pub unit: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct ProviderDatasetSource {
    pub provider: String,
    pub interface: String,
    pub package_version: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct ProviderAttempt {
    pub adapter: String,
    pub status: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct ProviderProvenance {
    pub requested_provider: String,
    pub selected_adapter: String,
    pub actual_providers: Vec<String>,
    pub fallback_used: bool,
    pub fallback_reason: Option<String>,
    pub attempts: Vec<ProviderAttempt>,
    pub dataset_sources: std::collections::BTreeMap<String, ProviderDatasetSource>,
    pub retrieved_at: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct ProviderMetadata {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub price_history_scope: Option<PriceHistoryScope>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub provenance: Option<ProviderProvenance>,
    #[serde(default)]
    pub data_quality_warnings: Vec<String>,
    pub source: String,
    pub provider_version: String,
    #[serde(default)]
    pub package_used: bool,
    #[serde(default)]
    pub mock: bool,
    #[serde(default)]
    pub provider_adapter: String,
    #[serde(default)]
    pub provider_limitations: Vec<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct ProviderError {
    pub error_type: String,
    pub error_message: String,
    pub stage: String,
}
