# Deployment Guide (Supabase + Render + Vercel)

> **Status**: Deployment configuration files (`render.yaml`, `frontend/vercel.json`, Alembic migrations, `.env.example`) are prepared. No external cloud deployment has been executed yet because cloud account credentials must be supplied by the developer.

## 1. Database — Supabase PostgreSQL

1. Create a new Supabase project at https://supabase.com.
2. Go to **Project Settings → Database → Connection string** and copy the URI (`postgresql://...`).
3. The backend automatically normalizes `postgres://` and `postgresql://` to `postgresql+psycopg://` (using `psycopg[binary]` v3). Append `?sslmode=require` if your provider requires TLS.
4. Production startup **never** falls back silently to SQLite and **never** runs `Base.metadata.create_all()`. Missing, empty, placeholder, invalid, or SQLite `DATABASE_URL` values cause startup to fail immediately with a redacted error.
5. Optional PostgreSQL pool tuning environment variables:
   - `DB_POOL_SIZE` (default `5`)
   - `DB_MAX_OVERFLOW` (default `10`)
   - `DB_POOL_RECYCLE_SECONDS` (default `1800`)
   - `DB_POOL_TIMEOUT_SECONDS` (default `30`)
6. Ensure Row Level Security / network access is restricted appropriately and keep the database password secret. (Never commit it to Git.)

### Schema Migrations (Alembic)

Alembic is the sole mechanism for creating and updating production schemas. `backend/migrations/env.py` reads `DATABASE_URL` directly from `app.core.config.settings` (escaping `%` for `configparser` and validating production rules before connecting):

```bash
cd backend
alembic upgrade head
```

Automatic `Base.metadata.create_all()` is disabled when `ENVIRONMENT=production` to prevent accidental schema drift or bypassing versioned migrations.

## 2. Backend — Render

This repository includes [render.yaml](render.yaml).

1. Push the repository to GitHub (verify `.env`, `*.db`, and any personal CSV files are ignored by `.gitignore`).
2. Create a new **Web Service** on Render connected to the GitHub repo (or deploy via Blueprint using `render.yaml`).
3. Verify build & start commands:
   - **Build command**: `pip install -r backend/requirements.txt && python ml/train.py`
   - **Start command**: `cd backend && alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   - **Health check path**: `/health`
4. Set required environment variables in the Render dashboard:
   - `ENVIRONMENT=production`
   - `DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:5432/DATABASE?sslmode=require`
   - `JWT_SECRET_KEY=<strong random 48+ char secret>` (generate via `python -c "import secrets; print(secrets.token_urlsafe(48))"`)
   - `CORS_ORIGINS=https://<your-vercel-app>.vercel.app`
   - `CATEGORIZATION_CONFIDENCE_THRESHOLD=0.55`
   - `DEFAULT_TIMEZONE=Asia/Kolkata`
   - `DEFAULT_CURRENCY=INR`

Note: Production startup intentionally fails if `JWT_SECRET_KEY` is missing, shorter than 48 characters, weak/predictable, or still uses a placeholder/development default — or if `DATABASE_URL` is missing, invalid, or points to SQLite.

### Optional Redis (Shared Rate Limiting & Assistant Context)

Redis is **optional** and currently disabled by default in `render.yaml` and local `.env`:
- **Without `REDIS_URL` (in-memory fallback):** Rate limiting and assistant conversation context run in process-local memory. This is safe for local development and single-worker deployments, but limits are **not shared** across multiple workers or instances.
- **With `REDIS_URL` (shared Redis backend):** Rate limiting uses an atomic Redis Lua script (`INCR` + `EXPIRE` + `TTL`) and conversation context uses `SETEX` with a 30-minute TTL, both shared across instances. Check `GET /health` → `cache_backend` (`"redis"` when live, `"in_memory..."` when using fallback).
- **Recommended TLS format:** `REDIS_URL=rediss://USER:PASSWORD@HOST:6379/0` (never commit real credentials).
- **Timeouts & resilience:** `REDIS_CONNECT_TIMEOUT_SECONDS=1.5`, `REDIS_SOCKET_TIMEOUT_SECONDS=1.5`, and `REDIS_RETRY_COOLDOWN_SECONDS=30` prevent Redis outages from blocking API requests. If Redis goes down, requests degrade to process-local memory rather than crashing the API (meaning multi-worker limits temporarily become per-worker until Redis recovers).

## 3. Frontend — Vercel

1. Import the GitHub repository into Vercel.
2. Set **Root Directory** to `frontend`.
3. Confirm build settings:
   - **Framework Preset**: Vite
   - **Build Command**: `npm run build`
   - **Output Directory**: `dist`
4. Add environment variable (replace with your real deployed Render URL):
   - `VITE_API_BASE_URL=https://YOUR-RENDER-SERVICE.onrender.com`
5. Deploy. [frontend/vercel.json](frontend/vercel.json) already configures SPA rewrites.
6. Update Render's `CORS_ORIGINS` to include the exact deployed Vercel HTTPS origin (replace with your real domain) and redeploy the backend if needed.

### Local vs. Production Origin Matrix

| Variable | Local Development | Production (Render / Vercel) |
| --- | --- | --- |
| Backend `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | `https://YOUR-VERCEL-PROJECT.vercel.app` (explicit HTTPS only; no `*`, `null`, paths, or localhost) |
| Frontend `VITE_API_BASE_URL` | `http://127.0.0.1:8000` (or unset for Vite `/api` proxy) | `https://YOUR-RENDER-SERVICE.onrender.com` (required; HTTPS only; no localhost) |

**Important security notes:**
- Placeholder domains above must be replaced with your real Vercel and Render URLs during deployment.
- Every `VITE_*` variable is embedded into the public browser bundle — **never** place backend secrets, `JWT_SECRET_KEY`, `DATABASE_URL`, or private API keys in `frontend/.env` or Vercel `VITE_*` variables.
- Production startup rejects missing, wildcard (`*`), `null`, malformed, `http://`, or localhost `CORS_ORIGINS`.
- Production frontend builds reject missing, malformed, `http://`, or localhost `VITE_API_BASE_URL` values at startup instead of silently calling localhost.

## 4. Pre-Deployment Security Checklist

- [ ] `.env`, `backend/.env`, `frontend/.env`, and `backend/financebot.db` are NOT committed to Git.
- [ ] `ENVIRONMENT=production` and a unique `JWT_SECRET_KEY` are configured on Render.
- [ ] `CORS_ORIGINS` only lists your real frontend origin(s), not `*`.
- [ ] HTTPS is enabled (automatic on Render and Vercel).
- [ ] Database migrations (`alembic upgrade head`) succeeded against PostgreSQL.
- [ ] Health endpoint (`GET /health`) returns `{"status": "healthy", "database": "healthy"}`.
