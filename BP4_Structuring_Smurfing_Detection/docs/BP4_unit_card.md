# BP4 unit card

XGBoost reaches a test PR-AUC of 0.1253 (244x the random baseline) with precision 8.6% and recall 30.5%; verdict PASS. The ASSUMPTION scenarios are $4.23M of investigator capacity and a $65.00M exposure scenario - illustrative, on synthetic data.

## Documented gate checks

| Gate | Criterion | Threshold | Observed | Result |
|---|---|---|---|---|
| Gate 1 structural | `feature_columns_correct_count` | must hold (structural check) | check recorded as passed | Pass |
| Gate 1 structural | `no_nulls_in_X_train_except_disclosed_ratio_column` | must hold (structural check) | check recorded as passed | Pass |
| Gate 1 structural | `no_nulls_in_X_test_except_disclosed_ratio_column` | must hold (structural check) | check recorded as passed | Pass |
| Gate 1 structural | `train_test_sizes_sum_to_total` | must hold (structural check) | check recorded as passed | Pass |
| Gate 1 structural | `stratification_preserved_within_20pct_relative` | test positive rate within 20% (relative) of train | check recorded as passed | Pass |
| Gate 1 structural | `champion_has_predict_proba` | must hold (structural check) | check recorded as passed | Pass |
| Gate 1 structural | `selected_threshold_is_finite_and_in_0_1` | saved decision threshold finite and in [0, 1] | threshold 0.9793 | Pass |
| Gate 1 structural | `near_threshold_flag_fit_on_train_only` | must hold (structural check) | check recorded as passed | Pass |
| Gate 2 statistical | `cv_ci95_lower_bound_clears_random_baseline` | CV CI95 lower bound > random-baseline score | CI95 low 0.1112 vs baseline 0.0005 | Pass |
| Gate 2 statistical | `cv_coefficient_of_variation_under_0.60` | fold-to-fold coefficient of variation < 0.60 | CoV 0.0638 | Pass |

Full card: [`reports/bp4_structuring_smurfing_detection/MODEL_CARD.md`](../../reports/bp4_structuring_smurfing_detection/MODEL_CARD.md).
