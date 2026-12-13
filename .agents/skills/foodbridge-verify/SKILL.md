---
name: foodbridge-verify
description: Verify or debug FoodBridge AI backend changes using existing pytest tests, verification scripts, Ruff, and rollback-protected PostgreSQL checks.
---

# FoodBridge backend verification

Run from `D:\FY Project\Backend` using `& .\.venv\Scripts\python.exe`.
Read root `AGENTS.md`, the changed code, and candidate checks before execution.

## Choose meaningful checks
- Start with focused pytest files or the relevant `scripts/verify_*.py` module.
- Pytest configuration is in `Backend/pyproject.toml`; collection defaults to `tests/`.
- Framework pytest fixtures use SQLite; verify PostgreSQL/PostGIS behavior separately.
- Effective-demand regression: `-m scripts.verify_allocation_demand`.
- Geospatial regression: `-m scripts.verify_geospatial`.
- Inspect the script entry point and assertions rather than assuming filename coverage.
- `scripts/verify_matching.py` is empty at the recorded checkpoint; do not count it as a test.
- Inspect matching coverage before claiming weighted scoring or ranking is verified.

## Protect real database fixtures
- Inspect transaction boundaries and cleanup before running any integration script.
- Use savepoints inside a rollback-protected outer transaction for real database fixtures.
- Ensure rollback occurs in `finally`, including failures and service commits.
- Confirm fixture data is removed and pre-existing records remain intact.
- Avoid destructive commands, schema resets, database drops, and volume removal.
- Do not run seed scripts as a substitute for isolated test fixtures.

## Complete and report
- Run `& .\.venv\Scripts\python.exe -m ruff check app scripts tests`.
- Run relevant regression tests; extend coverage only for meaningful new behavior.
- Run `& .\.venv\Scripts\python.exe -m pytest` at task completion when appropriate.
- Avoid repeated full runs unless new changes or failures justify them.
- Never weaken assertions or replace real integration behavior to get a passing result.
- Report exact passed, failed, skipped, and error counts where available.
- Distinguish historical results from checks actually executed for this change.
- Report unresolved issues and untested paths, including missing database access.
