# FoodBridge AI — Backend

The Flask API supports authentication, role-scoped operations, model inference, matching, allocation, delivery, notifications and reporting. The [root setup guide](../README.md) covers Compose, environment variables, migrations and seeding.

## Local setup (Windows PowerShell)
```powershell
py -3.11 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements-dev-lock.txt -r requirements-dev.txt
```
On a new installation, copy `.env.example` to `.env`. Use separate Flask and JWT secrets and set the database URL for the local PostGIS service. Keep real values in the ignored environment file.

```powershell
& .\.venv\Scripts\python.exe -m flask --app 'app:create_app()' db upgrade
& .\.venv\Scripts\python.exe -m scripts.seed_data
& .\.venv\Scripts\python.exe run.py
```
Readiness at `http://127.0.0.1:5000/api/v1/health/ready` returns 503 if the database is unavailable. See the [API reference](API_REFERENCE.md) and [release verification](../Documentation/RELEASE_VERIFICATION.md) for current contracts and test results.
