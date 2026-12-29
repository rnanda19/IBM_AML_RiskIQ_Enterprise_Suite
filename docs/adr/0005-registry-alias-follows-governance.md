# 0005 - The MLflow alias follows the governance verdict
Status: accepted

`mlops/register_model.py` registers each BP's artifact with its saved metrics and verdicts. The alias is
`champion` only when gate 1, gate 2 and the overall verdict are all PASS, otherwise `conditional`. Registration
refuses an artifact whose SHA-256 does not match its sidecar.
