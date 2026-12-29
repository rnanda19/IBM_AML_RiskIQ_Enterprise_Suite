# BP5 unit card

XGBoost reaches a test PR-AUC of 0.1399 (273x the random baseline) with precision 17.6% and recall 18.3%; verdict PASS. The ASSUMPTION scenarios are $4.85M of investigator capacity and a $17.00M exposure scenario - illustrative, on synthetic data.

## Documented gate checks

| Gate | Criterion | Threshold | Observed | Result |
|---|---|---|---|---|
| Gate 1 structural | `feature_columns_correct_count` | must hold (structural check) | check recorded as passed | Pass |
| Gate 1 structural | `no_nulls_in_X_train` | must hold (structural check) | check recorded as passed | Pass |
| Gate 1 structural | `no_nulls_in_X_test` | must hold (structural check) | check recorded as passed | Pass |
| Gate 1 structural | `train_test_sizes_sum_to_total` | must hold (structural check) | check recorded as passed | Pass |
| Gate 1 structural | `stratification_preserved_within_20pct_relative` | test positive rate within 20% (relative) of train | check recorded as passed | Pass |
| Gate 1 structural | `champion_has_predict_proba` | must hold (structural check) | check recorded as passed | Pass |
| Gate 1 structural | `selected_threshold_is_finite_and_in_0_1` | saved decision threshold finite and in [0, 1] | threshold 0.9814 | Pass |
| Gate 1 structural | `country_empirical_risk_fit_on_train_only` | must hold (structural check) | check recorded as passed | Pass |
| Gate 2 statistical | `cv_ci95_lower_bound_clears_random_baseline` | CV CI95 lower bound > random-baseline score | CI95 low 0.1123 vs baseline 0.0005 | Pass |
| Gate 2 statistical | `cv_coefficient_of_variation_under_0.60` | fold-to-fold coefficient of variation < 0.60 | CoV 0.0786 | Pass |

Full card: [`reports/bp5_correspondent_banking_crossborder_risk/MODEL_CARD.md`](../../reports/bp5_correspondent_banking_crossborder_risk/MODEL_CARD.md).
