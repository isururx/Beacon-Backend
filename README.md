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

## Independent administrator accounts

Administrators are stored in the standalone `admins` table. They do not need a row in `user_profiles` and do not use Supabase Auth credentials. The shared login form sends credentials to `POST /api/v1/auth/login`; the API checks the admin registry first and otherwise delegates member authentication to Supabase Auth.

Set `ADMIN_JWT_SECRET` in the backend environment to a cryptographically random secret (at least 32 random bytes). Set `ADMIN_JWT_EXPIRE_MINUTES` to the desired admin session lifetime. Keep this secret private and never commit it.

After applying migrations, generate an Argon2id password hash locally:

```powershell
python -c "from getpass import getpass; from argon2 import PasswordHasher; print(PasswordHasher().hash(getpass('Admin password: ')))"
```

Insert an admin directly in Supabase SQL Editor. Replace the username, name, and hash with your values; do not store a plaintext password:

```sql
INSERT INTO public.admins (id, username, email, full_name, password_hash, is_active, note)
VALUES (
  gen_random_uuid(),
  'beaconadmin',
  'admin@example.com',
  'Beacon Administrator',
  '$argon2id$v=19$m=65536,t=3,p=4$REPLACE_WITH_GENERATED_HASH',
  TRUE,
  'Initial system administrator'
);
```

There is intentionally no public admin-registration endpoint. Set `is_active = FALSE` to revoke future requests immediately. Admin access tokens are checked against the database on every request.
