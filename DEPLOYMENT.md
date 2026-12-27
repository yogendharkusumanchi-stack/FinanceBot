# Deployment Guide (Supabase + Render + Vercel)

> **Status**: Deployment configuration files (`render.yaml`, `frontend/vercel.json`, Alembic migrations, `.env.example`) are prepared. No external cloud deployment has been executed yet because cloud account credentials must be supplied by the developer.

## 1. Database — Supabase PostgreSQL

1. Create a new Supabase project at https://supabase.com.
2. Go to **Project Settings → Database → Connection string** and copy the URI (`postgresql://...`).
3. If using Python `psycopg` v3, the backend automatically normalizes `postgres://` and `postgresql://` to `postgresql+psycopg://`.
4. Ensure Row Level Security / network access is restricted appropriately and keep the database password secret. (Never commit it to Git.)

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
   - `DATABASE_URL=<your Supabase PostgreSQL connection string>`
   - `JWT_SECRET_KEY=<strong random 48+ char secret>` (generate via `python -c "import secrets; print(secrets.token_urlsafe(48))"`)
   - `CORS_ORIGINS=https://<your-vercel-app>.vercel.app`
   - `CATEGORIZATION_CONFIDENCE_THRESHOLD=0.55`
   - `DEFAULT_TIMEZONE=Asia/Kolkata`
   - `DEFAULT_CURRENCY=INR`

Note: Production startup intentionally fails if `JWT_SECRET_KEY` is missing, shorter than 32 characters, or still uses the development default.

## 3. Frontend — Vercel

1. Import the GitHub repository into Vercel.
2. Set **Root Directory** to `frontend`.
3. Confirm build settings:
   - **Framework Preset**: Vite
   - **Build Command**: `npm run build`
   - **Output Directory**: `dist`
4. Add environment variable:
   - `VITE_API_BASE_URL=https://<your-render-backend>.onrender.com`
5. Deploy. [frontend/vercel.json](frontend/vercel.json) already configures SPA rewrites.
6. Update Render's `CORS_ORIGINS` to include the exact deployed Vercel URL and redeploy the backend if needed.

## 4. Pre-Deployment Security Checklist

- [ ] `.env`, `backend/.env`, `frontend/.env`, and `backend/financebot.db` are NOT committed to Git.
- [ ] `ENVIRONMENT=production` and a unique `JWT_SECRET_KEY` are configured on Render.
- [ ] `CORS_ORIGINS` only lists your real frontend origin(s), not `*`.
- [ ] HTTPS is enabled (automatic on Render and Vercel).
- [ ] Database migrations (`alembic upgrade head`) succeeded against PostgreSQL.
- [ ] Health endpoint (`GET /health`) returns `{"status": "healthy", "database": "healthy"}`.
