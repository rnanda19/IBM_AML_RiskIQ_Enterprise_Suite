# BP6 unit card

BP1-BP5 reconcile exactly: 5 of 5 unit verdicts PASS. ASSUMPTION scenarios, never blended: false-positive reduction $13.88M (213,496 investigator hours), exposure scenario $97.95M (1,959 additional positive examples), BP2 lines $1.3K and $1.10M.

## Documented gate checks

| Gate | Criterion | Threshold | Observed | Result |
|---|---|---|---|---|
| Gate 1 structural | `no_bp_double_counted_across_phases` | must hold (structural check) | check recorded as passed | Pass |
| Gate 1 structural | `every_bp_accounted_for_exactly_once` | must hold (structural check) | check recorded as passed | Pass |
| Gate 1 structural | `five_financial_categories_kept_structurally_separate` | must hold (structural check) | check recorded as passed | Pass |
| Gate 1 structural | `cost_context_carries_no_dollar_figure` | must hold (structural check) | check recorded as passed | Pass |
| Gate 1 structural | `portfolio_scale_carries_no_dollar_figure` | must hold (structural check) | check recorded as passed | Pass |
| Gate 2 reconciliation | `benefit_cat1_total_reconciles_exactly` | must hold (structural check) | check recorded as passed | Pass |
| Gate 2 reconciliation | `benefit_cat2_total_reconciles_exactly` | must hold (structural check) | check recorded as passed | Pass |
| Gate 2 reconciliation | `cat1_investigator_hours_reconcile_exactly` | must hold (structural check) | check recorded as passed | Pass |
| Gate 2 reconciliation | `cat1_fewer_fp_alerts_reconcile_exactly` | must hold (structural check) | check recorded as passed | Pass |
| Gate 2 reconciliation | `cat2_additional_cases_caught_reconcile_exactly` | must hold (structural check) | check recorded as passed | Pass |
| Gate 2 reconciliation | `portfolio_scale_reconciles_exactly` | must hold (structural check) | check recorded as passed | Pass |
| Gate 2 reconciliation | `all_bp_verdicts_reconcile_exactly` | must hold (structural check) | check recorded as passed | Pass |

Full card: [`reports/bp6_enterprise_compliance_monitoring/PLATFORM_CARD.md`](../../reports/bp6_enterprise_compliance_monitoring/PLATFORM_CARD.md).
