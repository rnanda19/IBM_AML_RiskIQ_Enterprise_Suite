# Project structure (per-unit layout, Corporate Credit RiskIQ pattern)

Each business problem ("unit") has its own folder at the repository root, laid out like the Corporate Credit RiskIQ
platform's `BP*/` folders. **Nothing was moved**: `PROJECT_STRUCTURE_LOCKED.md` forbids moving folders that notebooks,
services, Dockerfiles and tests already write or read, so the unit folders hold the new per-unit material and point to
the original paths, which keep working unchanged.

| Unit | Unit folder | Saved results (source of truth) | Models | Notebooks |
|---|---|---|---|---|
| BP1 | [`BP1_Transaction_Monitoring/`](BP1_Transaction_Monitoring/) | `reports/bp1_transaction_monitoring_detection/` | `models/bp1_transaction_monitoring_detection/` | `notebooks/bp1_transaction_monitoring_detection/` |
| BP2 | [`BP2_Typology_RedFlag_Detection/`](BP2_Typology_RedFlag_Detection/) | `reports/bp2_typology_redflag_detection/` | `models/bp2_typology_redflag_detection/` | `notebooks/bp2_typology_redflag_detection/` |
| BP3 | [`BP3_Network_Graph_Intelligence/`](BP3_Network_Graph_Intelligence/) | `reports/bp3_network_graph_intelligence/` | `models/bp3_network_graph_intelligence/` | `notebooks/bp3_network_graph_intelligence/` |
| BP4 | [`BP4_Structuring_Smurfing_Detection/`](BP4_Structuring_Smurfing_Detection/) | `reports/bp4_structuring_smurfing_detection/` | `models/bp4_structuring_smurfing_detection/` | `notebooks/bp4_structuring_smurfing_detection/` |
| BP5 | [`BP5_Correspondent_CrossBorder_Risk/`](BP5_Correspondent_CrossBorder_Risk/) | `reports/bp5_correspondent_banking_crossborder_risk/` | `models/bp5_correspondent_banking_crossborder_risk/` | `notebooks/bp5_correspondent_banking_crossborder_risk/` |
| BP6 | [`BP6_Enterprise_Compliance_Monitoring/`](BP6_Enterprise_Compliance_Monitoring/) | `reports/bp6_enterprise_compliance_monitoring/` | none (pure roll-up) | `notebooks/bp6_enterprise_compliance_monitoring/` |
| Roll-up | [`99_Executive_Rollup/`](99_Executive_Rollup/) | `99_Executive_Rollup/artifacts/` (built from the unit feeds) | - | `99_Executive_Rollup/notebooks/99_executive_rollup.py` |

## Inside every unit folder

```
BPn_<Name>/
  README.md                 purpose, status, headline indicators, live links, folder mapping
  config/bpn_policy.json    documented gate thresholds (from the unit's notebook 3; not a re-scored policy)
  artifacts/BPn_report_feed.json   the one feed every report format is rendered from (with its SHA-256)
  artifacts/BPn_criteria.csv       gate checks: threshold, observed value, pass/fail (all saved variants)
  docs/BPn_unit_card.md     short card; links the full MODEL_CARD / RULE_CARD / PLATFORM_CARD
  models/README.md          pointer to models/<bp>/ (+ file list)
  notebooks/README.md       pointer to notebooks/<bp>/ (+ file list)
  reports/README.md         every format, linked in the repository and live on GitHub Pages
  reports/{word,excel,powerpoint,pdf,html,powerbi,charts}/
```

The original executive packages (`reports/<bp>/executive_package/`, published at `/bp1/` ... `/bp6/`) are kept and
still linked; the new packs are published at `/reports/<UNIT>/`.

## Platform folders added with the per-unit layout

| Folder | Contents | Generator |
|---|---|---|
| `governance/` | model inventory, findings, evidence ledger, data dictionary, provenance, policy and correction logs, packages | `scripts/build_governance.py` |
| `config/` | `pipeline_config.json`, `data_contract.json`, `dq_rules.json` (platform level; per-unit YAML stays in `configs/`) | `scripts/build_governance.py` |
| `src/aml_riskiq/reporting/exec_report.py` + `unit_feeds.py` + `templates/` + `assets/` | one feed -> every format | `scripts/build_report_pack.py` |
| `src/runtime/` | WARP notebook runtime and temperature monitor | copied from Corporate Credit RiskIQ |

CI checks that the unit folders, the packs, the governance pack and the config are current
(`build_report_pack.py --check`, `build_governance.py --check`) and that every number agrees across every format
(`check_report_consistency.py`).
