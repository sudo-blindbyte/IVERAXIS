# Iveraxis

Frontend: Next.js 15 + TypeScript (this folder). Backend and scan worker: FastAPI + Python in `backend/`.

## Option A: light, no Docker (recommended for daily work)

Three terminals in VS Code.

Backend (Python 3.11+):

    cd backend
    python -m venv .venv
    .venv\Scripts\activate          (Mac/Linux: source .venv/bin/activate)
    pip install -r requirements.txt
    copy .env.example .env          (Mac/Linux: cp .env.example .env)
    alembic upgrade head
    uvicorn app.main:app --reload --env-file .env

Scan worker (same folder, same virtual environment, `--env-file` is not needed):

    python -m scanner.worker

Website:

    npm install
    npm run dev

Open http://localhost:3000 (use port 3000: the backend only accepts requests from there).
API reference while signed in: http://localhost:3000/api/docs

## Option B: Docker & Production (Caddy HTTPS)

Local stack:

    copy .env.example .env
    docker compose --profile zap up --build

Production with automatic HTTPS via Caddy:

    # Set SITE_DOMAIN, FRONTEND_URL=https://your-domain, POSTGRES_PASSWORD, ZAP_API_KEY, RESEND_API_KEY in .env
    docker compose -f docker-compose.yml -f docker-compose.prod.yml --profile zap up -d --build

Backups & restore:

    ./scripts/backup_db.sh
    ./scripts/restore_db.sh backups/iveraxis_<timestamp>.dump

## Supabase connection

The Supabase API URL and keys enable REST/Storage integration; they do not connect the app's tables to Supabase. Set `DATABASE_URL` to the Supabase Postgres connection string using the database password (not an API key), plus `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SECRET_KEY`, and `SUPABASE_REPORTS_BUCKET`. Put these in the project-root `.env` (loaded by Docker and local backend runs); process environment variables take precedence, followed by the root `.env` and then `backend/.env`. Supabase hosts get `sslmode=require` automatically. For a local backend run, apply the schema with `cd backend && alembic upgrade head`; Docker applies migrations on startup.

## Resend email & Admin panel

Set `RESEND_API_KEY`, `MAIL_FROM`, `CONTACT_TO`, and `ADMIN_EMAILS` in `.env` / `backend/.env`. The default `onboarding@resend.dev` sender is for testing and is restricted by Resend; verify your sending domain and set `MAIL_FROM` to an address on it to deliver to users. Use `/dashboard/admin` to send a test email and see provider errors. Registration verification, password-reset, and successful sign-in alerts (after 2FA, if enabled) send email. Users whose email is listed in `ADMIN_EMAILS` are automatically granted `is_superadmin` on login (or promote via `python -m app.bootstrap_admin <email> --verify`). Superadmins can also test Supabase connections, browse archived PDF reports in Supabase Storage, reply to contact messages via Resend, and perform full CRUD across organizations, users, websites, scans, findings, and audit logs.

## Scanner safety notes

- Every request goes through `app/net.py` and `scanner/checks.py`. Names are resolved just before each request, non-public addresses are refused, and the connection is pinned to the checked address.
- Authorization is checked when a scan is requested and again by the worker before every stage and every request path.
- ZAP resolves DNS itself, so DNS is re-checked right before ZAP starts. In production, also block the `zap` and `worker` containers at the host firewall from private/metadata CIDRs (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `169.254.0.0/16`).

## Tests

    cd backend && pytest
