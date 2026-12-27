# Personal Finance Query and Expense Categorization Assistant (LedgerLens)

A full-stack personal finance web application built with **FastAPI**, **SQLAlchemy 2.x**, **spaCy**, **scikit-learn**, and **React + TypeScript + Vite**.

## Key Features

- **Authentication & Data Isolation**: Registration, login, bcrypt password hashing, expiring JWT tokens, and strictly user-scoped database queries.
- **Transaction Management**: Full CRUD (`POST`, `GET`, `PATCH`, `DELETE`) with search, type/category filtering, sorting, and pagination. Monetary values use `Decimal` / `NUMERIC(12, 2)`.
- **CSV Statement Import**: Validates file type/size, normalizes common bank column aliases (`date`/`txn_date`, `description`/`narration`, `amount` or `debit`/`credit`), skips duplicate imports via deterministic SHA-256 hashes, reports row-level validation errors, and auto-categorizes rows.
- **Hybrid NLP + Classical ML Categorization**:
  1. spaCy tokenization & regex normalization (e.g., `UPI-SWIGGY-ORDER-49283` -> `swiggy order`).
  2. Custom user merchant rules & built-in merchant dictionary (`PhraseMatcher`).
  3. Trained `TfidfVectorizer` + `LogisticRegression` model (`ml/artifacts/expense_categorizer.joblib`).
  4. Configurable confidence threshold (`0.55`) flagging uncertain predictions as `Needs Review`.
  5. Manual category corrections persist as `training_feedback` for offline retraining.
- **Classical NLP Finance Assistant**: Parses natural-language questions into validated intents, categories, and date periods (`Asia/Kolkata` timezone) and executes predefined parameterized SQLAlchemy queries. Zero arbitrary SQL generation.
- **Analytics Dashboard**: Real database-backed KPI cards, monthly income vs expenses charts, cash flow trends, and category expenditure breakdowns using Recharts.

## Project Structure

```text
FinanceBot/
├── backend/
│   ├── app/
│   │   ├── api/          # auth, transactions, analytics, categories, assistant
│   │   ├── core/         # config, constants, security (bcrypt + JWT)
│   │   ├── db/           # SQLAlchemy 2.x engine (SQLite & PostgreSQL)
│   │   ├── models/       # User, Transaction, TrainingFeedback, MerchantRule
│   │   ├── schemas/      # Pydantic v2 request/response models
│   │   ├── services/     # NLP preprocessing, matcher, ML, CSV, analytics, assistant
│   │   └── main.py
│   ├── migrations/       # Alembic migrations (0001_initial_schema)
│   ├── tests/            # Automated pytest suite
│   ├── requirements.txt
│   └── .env.example
├── ml/
│   ├── data/             # Clearly documented synthetic training CSV
│   ├── artifacts/        # Persisted joblib model & metrics.json
│   ├── train.py          # Training + stratified evaluation pipeline
│   └── evaluate.py       # Standalone evaluation report + confusion matrix
├── frontend/
│   ├── src/
│   │   ├── components/   # Layout, Sidebar, StatCard, TransactionModal, ConfirmDialog
│   │   ├── hooks/        # useAuth context
│   │   ├── pages/        # Auth, Dashboard, Transactions, Import, Categories, Analytics, Assistant, Settings
│   │   ├── services/     # Centralized Axios API client
│   │   ├── styles/       # Custom CSS design tokens & components
│   │   └── types/        # TypeScript interfaces
│   ├── vercel.json
│   └── .env.example
├── render.yaml
├── DEPLOYMENT.md
├── PROJECT_RULES.md
└── PROJECT_STATUS.md
```

## Quick Local Setup

### 1. Backend

```bash
cd backend
cp .env.example .env
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --reload --port 8000
```

API docs will be available at `http://127.0.0.1:8000/docs` and health status at `http://127.0.0.1:8000/health`.

> **Local SQLite path note:** Relative SQLite URLs such as `sqlite:///./financebot.db` are always resolved relative to `backend/` (so launching Uvicorn from either the repository root or `backend/` targets `backend/financebot.db` and avoids accidentally creating a second empty SQLite database in the root directory). In production (`ENVIRONMENT=production`), `DATABASE_URL` must be a PostgreSQL URL and schema changes are managed exclusively through `alembic upgrade head` (automatic `Base.metadata.create_all()` is disabled).

### 2. Frontend

In a second terminal:

```bash
cd frontend
cp .env.example .env
npm install
npm run dev
```

Open `http://localhost:5173` in your browser.

### 3. ML Training & Retraining

```bash
# Train initial model from synthetic dataset
backend/.venv/bin/python ml/train.py

# Print evaluation report & confusion matrix
backend/.venv/bin/python ml/evaluate.py

# Retrain including user category corrections saved in the DB
backend/.venv/bin/python ml/train.py --include-db-feedback
```

### 4. Automated Tests & Production Build

```bash
backend/.venv/bin/pytest backend/tests -v
cd frontend && npm run build
```

## Canonical CSV Import Format

```csv
date,description,amount,type,merchant,category,notes
2026-12-01,SALARY CREDIT FROM EMPLOYER,85000,income,Employer,Salary,December payroll
2026-12-03,UPI-SWIGGY-ORDER-49283,640,expense,Swiggy,,Dinner order
```

Optional columns: `type` (inferred from signed amounts or `debit`/`credit` columns if missing), `merchant`, `category` (auto-categorized if blank), and `notes`.

## Security & Disclaimers

- Initial ML training data in `ml/data/training_transactions.csv` is **synthetic** and contains no real personal financial records.
- Model confidence scores represent classifier probabilities, not guaranteed real-world accuracy.
- "Income minus expenses" reflects recorded net cash flow only — not your actual bank balance or verified savings.
- See [DEPLOYMENT.md](DEPLOYMENT.md) for production setup (Supabase PostgreSQL, Render, Vercel).
