# Colombo Beacon Backend

FastAPI backend for the Colombo Beacon web platform.

## Architecture

```text
Next.js -> REST/JSON -> FastAPI -> SQLAlchemy -> Supabase PostgreSQL
```

Authentication will use Supabase Auth. Application roles and domain data live in PostgreSQL.

## Current MVP scope

- Authentication / RBAC foundation
- Members and membership applications
- Articles
- Certificates
- Beacon history
- Surveys
- Sports tournament management
- Audit logging

## Deferred

- Event management
- Event registration / QR passes
- Merchandise / shop / orders / payments

## Local setup

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

API docs: http://localhost:8000/docs

Health: http://localhost:8000/api/v1/health

Database health: http://localhost:8000/api/v1/health/db

## Database

Set `DATABASE_URL` to the Supabase PostgreSQL connection string.

For SQLAlchemy async, use:

```text
postgresql+asyncpg://...
```

The application also accepts the normal `postgresql://` Supabase URL and converts it automatically.

Never commit `.env`.

## Migrations

After models are added:

```bash
alembic revision --autogenerate -m "initial schema"
alembic upgrade head
```

## Deployment

The backend is container-ready:

```bash
uvicorn app.main:app --host 0.0.0.0 --port $PORT
```
"# Beacon-Backend" 
