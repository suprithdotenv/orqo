# Local setup

Prerequisites: Docker (with Compose), Python 3.12+ (tested 3.13 via `uv`), Node 22+ (tested 26). Optional: `tesseract` for OCR of scanned PDFs.

```bash
# 1. infrastructure (Postgres 17 on :55442, Redis on :56379; MinIO optional: --profile s3)
cd deploy && docker compose up -d postgres redis && cd ..

# 2. backend
cd backend
uv venv --python 3.13 .venv && uv pip install --python .venv/bin/python -r requirements.txt   # pinned
cp .env.example .env            # then set JWT_SECRET (openssl rand -hex 32)
.venv/bin/alembic upgrade head
ORQO_ADMIN_PASSWORD='choose-a-long-password' .venv/bin/python -m app.cli create-admin \
    --email admin@your-college.edu --name "Admin" --institution "Your College"

# 3. sandbox images used by the execution worker (once)
docker pull gcc:14 python:3.13-slim eclipse-temurin:21-jdk

# 4. run (each in its own terminal)
.venv/bin/uvicorn app.main:app --port 8010 --workers 2          # API
.venv/bin/python -m app.workers.exec_worker                     # code execution worker (run 1..N)
.venv/bin/python -m app.workers.ai_worker                       # document extraction worker

# 5. frontend
cd ../frontend && npm install && npm run dev                    # http://localhost:5173 (proxies /api -> :8010)
```

First use: sign in as the admin → **Setup** (department, subjects, lab, faculty) → **Students** (CSV import with preview) →
faculty sign in with the temporary password, create/approve questions (or upload a paper in **AI builder**), create an
examination → admin **Schedule** (preview → apply) → faculty **Publish** → students sign in at the batch time.

CSV columns: `usn,full_name,email,department_code,semester[,section]`. Emails on reserved TLDs (`.test`, `.example`,
`.invalid`, `.localhost`) are rejected by the validator.

## Tests
```bash
cd backend
.venv/bin/pytest                                  # SQLite, ~3 min incl. real Docker sandbox tests (skipped if images missing)
docker exec deploy-postgres-1 psql -U orqo -c "create database orqo_test"
TEST_DATABASE_URL=postgresql+psycopg://orqo:orqo_dev_only@127.0.0.1:55442/orqo_test .venv/bin/pytest   # full suite on Postgres incl. race tests
cd ../frontend && npx vitest run && npx tsc -b && npx vite build
# end-to-end against a running stack (needs API + exec workers up and the admin created above)
cd ../backend && .venv/bin/python scripts/e2e_demo.py --api http://127.0.0.1:8010 --admin admin@your-college.edu --admin-password '...'
```

## Environment variables
All in `backend/.env.example` with comments. Required in production: `ENVIRONMENT=prod`, a real `JWT_SECRET`, `DATABASE_URL`,
`CORS_ORIGINS`. Frontend has no env vars; it calls `/api` (same origin or dev proxy). Never put secrets in the frontend.

## Production notes (not a deployment guide)
Terminate TLS in front (nginx/Caddy). Run the exec worker on a **separate VM** with Docker and no route to the DB/secrets host
other than the DB port it needs. Back up Postgres; test restores. There is no Dockerfile/Helm chart for the app in this MVP.
