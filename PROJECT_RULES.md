# Project Engineering Rules

1. **Security & Data Isolation**:
   - Every transaction, feedback entry, and custom merchant rule must be scoped to the authenticated user (`owner_id`).
   - Never expose `password_hash`, JWT secrets, `.env` files, or raw user financial datasets in API responses or git commits.
   - Never generate or execute arbitrary SQL from natural-language questions. Use predefined, parameterized SQLAlchemy queries only.
2. **Financial Accuracy**:
   - Monetary amounts are stored as `NUMERIC(12, 2)` / `Decimal`, always positive, paired with explicit `transaction_type` (`income` or `expense`).
   - Never invent financial figures. All chatbot and dashboard numbers come strictly from database aggregates.
   - Always clarify that `income - expenses` represents recorded net cash flow, not actual bank balance or verified savings.
3. **NLP / ML Integrity**:
   - Hybrid priority: user rules -> global merchant/phrase rules -> TF-IDF + Logistic Regression -> confidence threshold (`Needs Review`).
   - Document synthetic training data transparently and deduplicate prior to train/test splitting to prevent data leakage.
   - Record manual category corrections as `training_feedback`; retrain offline via `ml/train.py --include-db-feedback` rather than on every HTTP request.
4. **UI Design Direction**:
   - Clean, minimalist personal finance SaaS palette (`#F7F8FA`, `#FFFFFF`, `#202936`, `#687385`, `#526B82`, `#38866A`, `#E4E8ED`).
   - No neon colors, glowing borders, purple gradients, glassmorphism, or hardcoded fake charts.
