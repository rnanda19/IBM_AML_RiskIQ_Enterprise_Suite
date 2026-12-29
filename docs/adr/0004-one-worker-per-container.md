# 0004 - One Uvicorn worker per container
Status: accepted

Metrics are in-process counters; with several workers each would report a fraction. One worker per container
keeps them exact and makes CPU limits meaningful; capacity comes from HPA replicas. Prediction-time model
parallelism is set to one thread per request (`n_jobs = 1`), which does not change any prediction. The k6 job
measures each container at its stated rate (BP1/BP4/BP5 100, BP2 50, BP3 200 requests per second) against the
50 ms p95 objective.
