# FoodBridge AI — Agentic AI-Based Intelligent Surplus Food Redistribution and Humanitarian Logistics Platform

FoodBridge AI is a final-year academic MVP for coordinating time-sensitive surplus food redistribution. Donors need to find suitable recipients before reported pickup and usable windows close. NGOs have changing demand and limited receiving capacity, and a successful match still requires a volunteer handoff and confirmed receipt.

The project aims to prioritize eligible food, match it to verified NGOs with effective demand, and make food quantities auditable from donation through delivery. The application supports split allocations, NGO inventory and demand forecasting, tracked delivery events, notifications, and administrative analytics.

## Roles and workflow

| Role | Responsibilities |
| --- | --- |
| Donor | Maintain a verified profile and pickup address. Record multi-item donations, review urgency, initiate processing, and track allocation and delivery. |
| NGO | Maintain a verified receiving profile, demand history and inventory. Accept or reject allocations and confirm receipt. |
| Volunteer | Set availability, location and carrying capacity. Record pickup, transit and delivery for assigned tasks. |
| Administrator | Verify profiles, manage account status, and review donations, agent executions, delivery exceptions and impact reports. |

1. A verified donor records food quantities, preparation details, a usable-until time and a pickup deadline.
2. Flask checks eligibility and runs the urgency model. Matching ranks eligible NGOs and allocation reserves food in a transaction.
3. NGOs accept or reject their portions. An eligible volunteer is assigned after acceptance and records pickup, transit and delivery.
4. The receiving NGO confirms receipt. Flask completes the allocation and credits inventory atomically. Reports track confirmed redistribution separately from allocated and unallocated supply.

## Architecture and stack

```mermaid
flowchart LR
    UI["React role portals"] --> API["Flask REST API and JWT authorization"]
    API --> DB["PostgreSQL and PostGIS"]
    API --> Models["Urgency and demand models"]
    API --> Services["Matching, allocation and delivery services"]
    Services --> DB
    API --> Agent["Donor-triggered LLM orchestrator"]
    Agent <--> Groq["Groq GPT-OSS 20B"]
    Agent --> Tools["Authorized tool handlers"]
    Tools --> Services
    Tools --> Models
```

The frontend uses React JavaScript, Vite, Tailwind CSS, Axios, Recharts and Leaflet. The backend uses Python 3.11, Flask, SQLAlchemy, Alembic through Flask-Migrate, and PostgreSQL 17 with PostGIS. Docker Compose provides PostGIS and pgAdmin for local development.

### Agentic AI

One central LLM orchestrator uses Groq native tool calling with `openai/gpt-oss-20b`. The six logical agents group twelve donation-scoped tool handlers inside Flask.

| Logical agent | Tools |
| --- | --- |
| Urgency | `predict_urgency`, `read_urgency` |
| Demand | `evaluate_demand` |
| Matching | `rank_candidates` |
| Allocation | `inspect_supply`, `allocate_donation`, `read_allocations` |
| Logistics | `discover_volunteers`, `assign_volunteer` |
| Monitoring | `inspect_donation`, `inspect_workflow`, `inspect_logistics` |

Each donor-triggered workflow is bounded to four provider requests, eight tool calls and 90 seconds. Flask supplies the authorized donor and donation context. Trained models, deterministic rules and transactional validation control operational decisions. Durable execution records and workflow locking support reconciliation after interruption. NGO acceptance, pickup, delivery and receipt require human actions.

### Machine learning and matching

- **Urgency.** Logistic Regression trained on 10,000 synthetic donation records. Inputs are food type, category, weight, meal count, food age, storage, reported usability window, pickup window, packaging and preparation hour. Invalid or reportedly expired food is rejected. A reached pickup deadline or insufficient usable time or delivery buffer requires review. The stratified 80/20 evaluation gave 90.90% accuracy, 90.94% weighted F1 and 90.84% macro F1 on 2,000 held-out records. [Urgency model card](ML/Urgency_Model/MODEL_CARD.md)
- **NGO demand.** LightGBM forecasts next-day gross meals from city, NGO type, beneficiary group, capacity, beneficiary count, daily/weekly/monthly historical demand and calendar features. The synthetic dataset covers 300 NGOs in 20 cities. Chronological training and validation preceded the rolling one-day-ahead test for July–December 2025. The 55,200 held-out observations yielded 42.65 MAE, 63.77 RMSE, 5.68% WAPE and 0.9755 R². [Demand model card](Backend/ml_artifacts/ngo_demand/foodbridge_ngo_demand_v1/MODEL_CARD.md)
- **Matching and allocation.** PostGIS filters nearby eligible NGOs and calculates geographical distance. The score weights effective demand at 45%, proximity at 35% and food compatibility at 20%. Effective demand accounts for available stock and outstanding reservations and respects remaining receiving capacity. The deterministic allocator walks ranked candidates, limits each portion by usable compatible supply, effective demand and capacity, and checks those constraints again before committing.

## Repository structure

| Path | Contents |
| --- | --- |
| `Backend/` | Flask API, migrations, trained inference packages, tests and verifiers |
| `Frontend/` | React role portals, Vite configuration and Node tests |
| `Infrastructure/docker/` | PostGIS and pgAdmin Compose services |
| `ML/` | Training notebooks and scripts, synthetic datasets, model cards and evaluation |
| `Documentation/` | Architecture and local release verification |

## Run locally

Use Python 3.11.9, Node.js 24.16.0 with npm, and Docker with Compose v2. Commands below use PowerShell from the repository root. Copy example files when setting up a new environment and keep the resulting `.env` files local.

```powershell
Copy-Item Infrastructure/docker/.env.example Infrastructure/docker/.env
Copy-Item Backend/.env.example Backend/.env
Copy-Item Frontend/.env.example Frontend/.env
```

Set the database and pgAdmin passwords in `Infrastructure/docker/.env`. Set two independently generated values of at least 32 characters for `SECRET_KEY` and `JWT_SECRET_KEY` in `Backend/.env`. Set `DATABASE_URL` to `postgresql+psycopg://<user>:<password>@127.0.0.1:5432/<database>` using the Compose values and URL-encoding password characters when needed. Configure `CORS_ORIGINS` for the exact frontend origin. The frontend API base defaults to `http://127.0.0.1:5000/api/v1`. To use the optional donor-initiated agent workflow, configure `GROQ_API_KEY` in the backend only. It can be blank for local tests and ordinary portal operation.

```powershell
docker compose --env-file Infrastructure/docker/.env -f Infrastructure/docker/compose.yaml up -d
Set-Location Backend
py -3.11 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements-dev-lock.txt -r requirements-dev.txt
& .\.venv\Scripts\python.exe -m flask --app 'app:create_app()' db upgrade
& .\.venv\Scripts\python.exe -m scripts.seed_data
& .\.venv\Scripts\python.exe run.py
```

The seed command prompts for separate admin and demo user passwords. Run it on the local database to create sample profiles and the admin account. The backend listens on port 5000. pgAdmin listens on port 5050. Start React in a second terminal.

```powershell
Set-Location Frontend
npm ci
npm run dev
```

Open `http://127.0.0.1:3000`. Backend readiness is at `/api/v1/health/ready`. [API reference](Backend/API_REFERENCE.md)

## Tests and verified results

```powershell
# From Backend
$env:TEST_DATABASE_URL = 'sqlite:///:memory:'
$env:GROQ_API_KEY = ' '
& .\.venv\Scripts\python.exe -m pytest
& .\.venv\Scripts\python.exe -m ruff check app scripts tests run.py wsgi.py migrations/env.py
& .\.venv\Scripts\python.exe -m pip check

# From Frontend
node --test
npm run build
```

Use disposable seeded PostGIS for the database verifiers. The local final checkpoint passed 336 backend pytest tests, 36 verifier modules, eight frontend tests and a production build. Both deterministic and live-provider synthetic workflows recorded 100 donated meals, 95 confirmed received and five unallocated. [Release verification and setup details](Documentation/RELEASE_VERIFICATION.md)

## Known limitations

- Both models were trained and evaluated on synthetic data. The reported metrics establish neither real-world forecasting accuracy nor food safety.
- Matching uses straight-line geographical distance. Humans remain responsible for safe storage, transport and receipt.
- The agent runs when a donor requests processing and depends on provider availability and request limits.
- Refresh JWTs in tab-scoped `sessionStorage` are readable by same-origin scripts. Local logout clears the browser session. Issued tokens remain valid until expiry.
- ESLint has no installed dependency or configuration. The verified deployment target is local development for an academic MVP.
