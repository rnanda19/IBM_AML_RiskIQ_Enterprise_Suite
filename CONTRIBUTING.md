# Contributing

This is an independent portfolio project built and run by one person; it is not seeking external code
contributions. Bug reports, factual corrections and broken links are welcome as GitHub issues (use the issue
forms). Security issues go through private vulnerability reporting - see `SECURITY.md`.

## Ground rules
- **Numbers come from saved results.** Any change to notebook logic, a model or a reported number is re-run by
  the owner on real data; the README, the site (`scripts/build_site.py`) and every report read the saved
  validation JSON, never a re-typed value. Dollar figures are always labelled ASSUMPTION.
- **Artifacts are fingerprinted.** A new or re-trained artifact under `models/` is committed together with its
  `<file>.sha256` sidecar (`sha256sum file > file.sha256`) and its `MODEL_REGISTRY.md` row - the services refuse
  anything else.
- **Notebooks are not re-executed in pull requests** unless the change is a real re-run.

## Before opening a pull request
```bash
make dev      # tools + git hooks (black, isort, flake8, gitleaks, site check)
make check    # lint, mypy, bandit, the full test suite on the real artifacts, notebook syntax, site current
```
CI additionally builds every image, checks it refuses to start without keys, smoke-tests it read-only as uid 10001,
load-tests it with k6 (p95 < 50 ms), validates Compose, Kubernetes, Kyverno, Prometheus rules (with unit tests) and
Alertmanager, and runs pip-audit, Trivy, ZAP, CodeQL and dependency review.

## Style
`black` (line length 110), `isort` (black profile), `flake8` (max line 120) and `mypy` - all enforced in CI and in
`pre-commit`.
