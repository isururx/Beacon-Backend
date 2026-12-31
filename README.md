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


## Legacy database reconciliation (important)

Some earlier Beacon environments created tables manually and have an empty `alembic_version` table. Do **not** run `alembic upgrade head` against such a database immediately: revisions 01–04 create tables that may already exist.

Before changing a manually created database:

1. Take a Supabase backup.
2. Inspect `information_schema.columns`, constraints, and indexes for all Beacon tables and compare them with revisions 01–04 and the current models.
3. Confirm that every object created by revisions 01–04 already exists, and that no incompatible rows or constraints would be overwritten.
4. Only after that review, baseline the database at the last fully represented revision (`alembic stamp 20261203_04`), then run `alembic upgrade head` so revision 05 performs the additive reconciliation.

Revision 05 preserves legacy `admin_audit_logs.actor_id` values and does not guess whether historical actor IDs refer to admins or members. It does not change existing admin credentials or activation state. Legacy review/assignment columns remain available; new admin attribution is stored in separate nullable columns. The migration validates expected legacy tables and columns before applying changes. Review the diff and take a backup before applying it.

Inspect migration state with `alembic current` and `alembic heads`. Do not use `alembic stamp` as a shortcut: it records migration history without applying schema changes and is only safe after the preflight above.

For local Next.js development on port 5173 or 4000, include the exact browser origin in `CORS_ORIGINS` in the backend `.env` (the environment value overrides code defaults), then restart Uvicorn. Example: `CORS_ORIGINS=http://localhost:3000,http://localhost:4000,http://127.0.0.1:4000,http://localhost:5173`.


## Articles API

The article workflow is exposed under `/api/v1/articles`.

| Method | Endpoint | Access |
| --- | --- | --- |
| GET | `/articles` | Public published articles |
| GET | `/articles/{slug}/public` | Public article detail |
| GET | `/articles/categories` | Public active categories |
| GET | `/articles/tags` | Public active tags |
| GET | `/articles/mine` | Authenticated member |
| POST | `/articles` | Authenticated member; creates a draft |
| PUT | `/articles/{article_id}` | Article owner; draft or rejected only |
| POST | `/articles/{article_id}/submit` | Article owner |
| GET | `/articles/review-queue` | Admin or member assigned `article_approval` |
| POST | `/articles/{article_id}/claim` | Admin or assigned reviewer |
| POST | `/articles/{article_id}/decision` | Reviewer holding the active review lock |
| POST | `/articles/categories` | Admin or assigned reviewer |
| POST | `/articles/tags` | Admin or assigned reviewer |
| POST | `/articles/scheduled/publish-due` | Administrator session; trusted scheduler target |

Apply the article migrations with:

```bash
alembic upgrade head
```

The migration seeds the `article_approval` system function. Administrators can assign it to members through the existing admin function-assignment API. Article writing itself is available to every active member profile and does not require a feature assignment.

Scheduled articles require a trusted recurring scheduler to call `POST /api/v1/articles/scheduled/publish-due` with an administrator bearer token. Scheduling a date alone does not start a background scheduler. Configure SMTP using the existing `SMTP_*` environment variables to enable reviewer and author email notifications.

### Article image uploads

Article images are uploaded through the authenticated `POST /api/v1/articles/media` endpoint. Configure `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, and optionally `ARTICLE_MEDIA_BUCKET` (defaults to `article-media`). Create the `article-media` Supabase Storage bucket and set it to **public read** so published article images can be displayed. Keep the service-role key only in the backend environment; never expose it to the browser.

The endpoint accepts JPG, PNG, WEBP and GIF images up to 5 MB and stores each upload under an author-specific `articles/{member_id}/` prefix. Add the dependency from `requirements.txt` during deployment (`python-multipart`).

| POST | `/articles/media` | Authenticated active member; image upload |

### Scheduled publication automation

The repository includes `.github/workflows/publish-scheduled-articles.yml`, which calls the due-publication endpoint every five minutes and can also be started manually. Configure these GitHub Actions repository secrets before enabling it:

- `BEACON_API_URL`: backend origin, for example `https://api.example.com` (without `/api/v1`).
- `BEACON_ADMIN_TOKEN`: a valid administrator bearer token.

The workflow does not contain credentials in source control. Rotate the admin token if it is exposed, and use a dedicated low-privilege scheduler identity if the authentication system later supports service accounts.

### Article reactions and moderation

Revision `20261231_14` adds the `article_reactions` table. Apply it with `alembic upgrade head`. Members can toggle one like per published article. Reviewers assigned `article_approval` can feature/unfeature published articles, unpublish them with a reason, and hide comments. Comment replies use the existing `parent_id` relationship.
