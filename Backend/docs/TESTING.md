# Testing

Recorded Stage 1 results: 96/96 Pytest cases passed (43 unit, 19 integration, 34 API); 161/161 standalone regression checks passed (factory 15, config 36, extensions 28, health 35, errors 47). These overlap and are not 257 independent tests. Combined branch/statement coverage 90.55%; statement-only 301/321 (93.77%). 60 branches, 8 partial branches. Configuration coverage 73.21% is a priority for later hardening.

```powershell
python -m pytest --collect-only -q
python -m pytest -v
python -m pytest --cov=app --cov-branch --cov-report=term-missing --cov-report=html --cov-report=xml
python -m ruff check app scripts tests run.py wsgi.py
python -m ruff format --check app scripts tests run.py wsgi.py
python -m compileall -q app scripts tests run.py wsgi.py
python -m pip check
```
Run scripts/verify_factory.py, verify_config.py, verify_extensions.py, verify_health.py and verify_error_handling.py separately with Python. Expected simulated failure logs are not test failures. Pytest strict markers/config and insecure JWT key warning escalation are configured. Fixtures use SQLite in memory; tests do not establish PostgreSQL compatibility. Coverage reports are ignored by Git. Initial target 80% exceeded; no mandatory threshold yet. Revocation, production configuration, concurrency and business workflows require future tests.
