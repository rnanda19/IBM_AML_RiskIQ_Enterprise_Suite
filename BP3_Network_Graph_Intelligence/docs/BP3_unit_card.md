# BP3 unit card

Accounts two hops from a train-flagged account are 3.19x as likely to touch laundering as the 1.157% base rate (bootstrap 95% CI 3.157x to 3.219x) on a graph of 2,032,095 accounts and 4,363,197 edges; verdict PASS. No dollar figure is claimed.

## Documented gate checks

| Gate | Criterion | Threshold | Observed | Result |
|---|---|---|---|---|
| Gate 1 structural | `all_candidate_signals_computed` | must hold (structural check) | check recorded as passed | Pass |
| Gate 1 structural | `pagerank_implementation_self_test_passed` | must hold (structural check) | check recorded as passed | Pass |
| Gate 1 structural | `train_test_sizes_sum_to_total` | must hold (structural check) | check recorded as passed | Pass |
| Gate 1 structural | `champion_selected_from_defined_lift_ratios_only` | must hold (structural check) | check recorded as passed | Pass |
| Gate 1 structural | `ram_safety_gates_passed_every_heavy_step` | must hold (structural check) | check recorded as passed | Pass |
| Gate 1 structural | `leakage_discipline_train_fit_test_measured` | must hold (structural check) | check recorded as passed | Pass |
| Gate 2 statistical | `bootstrap_ci95_lower_bound_excludes_no_lift` | bootstrap CI95 lower bound > 1.0 (no-lift line) | CI95 low 3.157 | Pass |
| Gate 2 statistical | `bootstrap_had_at_least_95pct_valid_resamples` | at least 95% of 2,000 bootstrap resamples valid | 2,000 of 2,000 valid | Pass |

Full card: [`reports/bp3_network_graph_intelligence/RULE_CARD.md`](../../reports/bp3_network_graph_intelligence/RULE_CARD.md).
