---
paths:
  - "agenthub/web/**"
  - "agenthub/server.py"
  - "agenthub/*_api.py"
  - "agenthub/ui_registry.py"
---

# Frontend parity rules

- A capability is incomplete until its visible control, handler, permission, loading, empty, error, success and recovery states exist.
- Reuse the Workbench and Universal Composer; do not create isolated pages for related actions.
- Simple and Expert modes must edit the same persisted object.
- No placeholder button, dead handler, terminal-only normal flow or raw JSON requirement.
- Safe-stop remains visible during Governor execution.
- Destructive actions show exact targets and require confirmation; reversible actions expose undo/rollback.
- Preserve keyboard navigation, focus, labels, 200% zoom and 1280×720 usability.
- Plan 00A creates the UI capability registry before feature UI work.
- Update tests/test_guscio_browser.py, tests/test_web_quality.py, agenthub/ui_registry.py and the relevant user documentation with each owner-facing change; stop if the registry is unavailable.
- Do not rewrite agenthub/web/index.html wholesale for a small feature; make localized changes.
