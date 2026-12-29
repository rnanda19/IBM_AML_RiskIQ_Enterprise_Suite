# 0003 - One container per business problem, one shared gateway
Status: accepted

Each BP has its own image, port, key set and scaling, so a BP2 RandomForest (about 25 MB) never slows BP1. Auth,
rate limiting, security headers, request ids, logs and metrics live once in `serving/_security.py`, imported by
all six services, so the controls cannot drift apart. Images are built from the repository root with only
`requirements-service.txt`.
