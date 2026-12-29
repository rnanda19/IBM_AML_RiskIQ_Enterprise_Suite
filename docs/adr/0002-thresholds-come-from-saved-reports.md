# 0002 - Thresholds and features come from the saved validation reports
Status: accepted

Every service reads `feature_cols`, `selected_threshold` and `champion_name` from its notebook-3 validation report
at start-up; nothing is re-typed. Changing a threshold is a model change: re-run notebook 3, review the two gates,
publish the new report and artifact together. BP2 has no saved threshold (argmax over five typologies), so its
alert dispatch uses the disclosed chance baseline 1/5, never a tuned value.
