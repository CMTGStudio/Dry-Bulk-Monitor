---
name: Streamlit Preview startup
description: Interpreting a blank initial screenshot after restarting the dashboard.
---

A first Preview capture after restarting Streamlit may show only the white page and toolbar. Do not treat that capture alone as proof of a rendering failure.

**Why:** Repeated observations showed that the first capture preceded completion of the live-data session, while the subsequent capture rendered the charts without a code change.

**How to apply:** Check startup logs and use Streamlit's AppTest for live-data and calculation checks. If the initial screenshot is blank during startup, let the session finish and capture again rather than restarting or changing working code.

The capture may also remain on a loading skeleton despite healthy HTTP endpoints and a completed server-side session. If repeated captures do not improve, stop retrying and report that visual verification is incomplete; passing data or server-render checks do not prove the browser rendered the page.
