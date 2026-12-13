# FoodBridge AI — Backend

Agentic AI-based surplus food redistribution and humanitarian logistics platform. Stage 1 implements the Flask foundation, not the business workflows.

## Local setup (Windows PowerShell)
```powershell
cd "D:\FY Project\Backend"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev-lock.txt
```
Create `.env` from `.env.example` only if absent. Generate two independent secrets using `python -c "import secrets; print(secrets.token_hex(32))"` twice and place them in SECRET_KEY and JWT_SECRET_KEY. Never commit `.env`. Leave DATABASE_URL empty until Stage 2.

```powershell
python run.py
python -m pytest
python -m flask --app "app:create_app()" routes
```
Local API: http://127.0.0.1:5000/api/v1/health. Readiness returns 503 until a database is configured and reachable. Python 3.11.9 was used for verification. See docs/ for configuration, API contracts, testing and architecture. The React JavaScript frontend and ML artifacts remain separate.
