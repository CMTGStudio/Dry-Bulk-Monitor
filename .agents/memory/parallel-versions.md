---
name: Parallel dashboard versions
description: Retention constraint while adding the static version alongside Streamlit.
---

Keep the original Streamlit app working alongside the static version until the
user explicitly authorizes its removal.

**Why:** The user requested a static-site version "alongside the existing
Streamlit app (don't delete app.py yet)" and no changes to data logic.

**How to apply:** Do not treat the static build as permission to remove the
original app. A rendering or deployment change must not silently change the
underlying figures between versions.
