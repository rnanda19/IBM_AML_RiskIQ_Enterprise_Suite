# 0006 - AI agents use read-only tools through the secured APIs
Status: accepted

`agents/mcp_server.py` scores only by calling the deployed services with an API key (so agent traffic is
authenticated, rate-limited and counted like any client) and reads validated results from `reports/`. No tool
writes to case management, changes a model or threshold, or files anything; the server instructions require
presenting results as decision support on synthetic data.
