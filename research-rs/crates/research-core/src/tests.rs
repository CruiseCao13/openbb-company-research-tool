use crate::normalizer::normalize;
use crate::types::{CompanyProfile, PricePoint, ProviderPayload, StatementRow};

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
    let (financials, prices) = normalize(&payload);
    assert_eq!(financials.cash_flow[0].value, Some(100.0));
    assert_eq!(financials.cash_flow[1].value, Some(-25.0));
    assert_eq!(financials.reporting_currency, "USD");
    assert_eq!(prices.points.len(), 2);
    assert_eq!(prices.points[0].adjusted_close, Some(98.0));
    assert_eq!(prices.points[1].close, None);
}
#[test]
fn normalize_aliases_and_exclude_invalid_rows() {
    let payload = ProviderPayload {
        valuation_snapshot: serde_json::json!({"trailingPE": 12.0, "marketCap": 42}),
        income_statement: vec![StatementRow {
            metric: "Revenue".into(),
            value: Some(f64::NAN),
            ..Default::default()
        }],
        ..Default::default()
    };
    let (financials, _) = normalize(&payload);
    assert!(financials.income_statement.is_empty());
    assert_eq!(financials.valuation_snapshot.pe, Some(12.0));
    assert_eq!(financials.valuation_snapshot.market_cap, Some(42.0));
    assert_eq!(financials.valuation_snapshot.pb, None);
}
