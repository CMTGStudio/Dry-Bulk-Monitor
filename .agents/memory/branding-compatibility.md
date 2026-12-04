---
name: Branding compatibility
description: Preserve established internal names when updating the public brand.
---

Public rebranding must not rename existing files, Python modules or CSS classes.
Old internal prefixes are not a reason to rename them.

**Why:** The user explicitly requested visible branding changes without renaming
files, modules or CSS classes.

**How to apply:** Change public copy and asset references while preserving
established internal identifiers. New favicon filenames and removal of old
generated favicon files are allowed when explicitly requested.

Merge supplied brand-module updates into the existing shared presentation layer
rather than replacing it wholesale.

**Why:** The final supplied brand bundle contained a Streamlit-only module that
omitted static rendering helpers and earlier integration fixes.

**How to apply:** Adopt the supplied artwork and brand settings while preserving
compatibility with both the static builder and the Streamlit app.
