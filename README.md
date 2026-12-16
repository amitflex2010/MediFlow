# MediFlow

Multi-tenant clinic management SaaS (modular monolith). See `MediFlow_End_to_End_Sprint_Plan.md`.

## Quick start (Docker)
```
docker compose up --build
```
- Frontend: http://localhost:5173
- API docs (Swagger): http://localhost:8000/docs
- Health: http://localhost:8000/api/v1/health, readiness: `/api/v1/ready`

Migrations run automatically when the backend container starts.

- Stop: `docker compose down`
- Reset database (destroys data): `docker compose down -v`
- Override DB password: set `POSTGRES_PASSWORD` in a root `.env` (never commit it).

## Without Docker
Backend (needs a local PostgreSQL; copy `backend/.env.example` to `backend/.env`):
```
cd backend
python -m venv .venv && .venv/Scripts/activate   # Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt
alembic upgrade head
uvicorn app.main:app --reload
```
Frontend:
```
cd frontend && npm install && npm run dev
```

## First login (development)
```
docker compose exec -e SUPER_ADMIN_PASSWORD='<choose one>' backend python -m app.cli create-super-admin --email you@example.com
docker compose exec backend python -m app.cli seed-demo      # optional demo tenants
```
See `docs/sprint-2-access-model.md` for roles, tokens and tenant isolation, `docs/sprint-4-doctors-staff.md` for doctors, specialisations and uploads, `docs/sprint-5-scheduling.md` for schedules and availability, `docs/sprint-6-appointments.md` for booking and the appointment lifecycle, `docs/sprint-7-front-desk.md` for check-in and the queue, and `docs/sprint-8-doctor-workspace.md` for the doctor workspace, patient chart and record sharing, and `docs/sprint-9-consultation.md` for consultation documentation, vitals and clinical items, `docs/sprint-10-prescriptions.md` for prescriptions and the medicine catalogue, `docs/sprint-11-lab-diagnostics.md` for lab orders and reports, `docs/sprint-12-records-timeline.md` for the patient timeline and record sharing, `docs/sprint-13-patient-portal.md` for the patient portal and health trends, `docs/sprint-14-billing.md` for billing and payments, `docs/sprint-15-notifications.md` for notifications and the local mail inbox, `docs/sprint-16-analytics.md` for reports and reading limits, `docs/sprint-17-ai-assist.md` for the AI tools and what they send, and `docs/sprint-18-agent-tools.md` for connecting AI agents over MCP.

## Quality checks
- Backend: `ruff check . && ruff format --check . && mypy app && pytest` (needs `TEST_DATABASE_URL`, e.g. `postgresql+psycopg://mediflow:mediflow@localhost:5439/mediflow_test`)
- Frontend: `npm run lint && npm run build && npm test`
- CI runs both on every push/PR (`.github/workflows/ci.yml`).

## Conventions
- Branches: `main` (releasable), `sprint-N/short-topic`; merge through pull requests with passing CI.
- Commits: imperative, one logical change each.
- API: all routes under `/api/v1`; errors use `{"error": {"code", "message", "details"}}`.
- Data: UUID primary keys, timezone-aware UTC timestamps, snake_case status values.
- Modules: `backend/app/modules/<capability>/` owns its models, schemas, services and routers.
- Secrets: only `.env.example` templates are committed; real `.env` files are git-ignored.

## Production

One server with Docker Compose: see `docs/deployment.md`.

Runbooks, user guides, known issues, release notes and sign-off: `docs/release/`.
