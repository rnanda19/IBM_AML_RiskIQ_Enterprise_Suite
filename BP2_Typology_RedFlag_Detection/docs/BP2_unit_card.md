# BP2 unit card

RandomForest classifies 5 laundering typologies with a test macro-F1 of 0.4440, against 0.0812 for the single-typology baseline; verdict PASS. ASSUMPTION lines: $1.3K auto-typing and $1.10M typology confirmation, kept separate.

## Documented gate checks

| Gate | Criterion | Threshold | Observed | Result |
|---|---|---|---|---|
| Gate 1 structural | `feature_columns_correct_count` | must hold (structural check) | check recorded as passed | Pass |
| Gate 1 structural | `no_nulls_in_X_train_excl_disclosed_ratio_col` | must hold (structural check) | check recorded as passed | Pass |
| Gate 1 structural | `no_nulls_in_X_test_excl_disclosed_ratio_col` | must hold (structural check) | check recorded as passed | Pass |
| Gate 1 structural | `train_test_sizes_sum_to_total` | must hold (structural check) | check recorded as passed | Pass |
| Gate 1 structural | `stratification_preserved_within_30pct_relative_per_class` | each class rate within 30% (relative) of train | check recorded as passed | Pass |
| Gate 1 structural | `champion_has_predict_proba` | must hold (structural check) | check recorded as passed | Pass |
| Gate 1 structural | `label_encoder_classes_match_this_run` | must hold (structural check) | check recorded as passed | Pass |
| Gate 2 statistical | `cv_ci95_lower_bound_clears_real_before_baseline` | CV CI95 lower bound > single-typology baseline score | CI95 low 0.4297 vs baseline 0.0812 | Pass |
| Gate 2 statistical | `cv_coefficient_of_variation_under_0.60` | fold-to-fold coefficient of variation < 0.60 | CoV 0.0590 | Pass |

Full card: [`reports/bp2_typology_redflag_detection/MODEL_CARD.md`](../../reports/bp2_typology_redflag_detection/MODEL_CARD.md).
