# Synthetic Training Dataset

`training_transactions.csv` is a **synthetic** labeled dataset created strictly for training and evaluating the initial TF-IDF + Logistic Regression expense categorization model in the Personal Finance Assistant MVP.

- Contains **no real user financial records** or personal bank statements.
- Covers all 14 canonical categories:
  - Expense: `Food and Dining`, `Transportation`, `Shopping`, `Entertainment`, `Healthcare`, `Education`, `Bills and Utilities`, `Rent`, `Subscriptions`, `Travel`, `Other Expense`
  - Income: `Salary`, `Freelance Income`, `Other Income`
- When users manually correct categories inside the app, corrections are saved in the `training_feedback` database table and can be included on retraining via:
  ```bash
  backend/.venv/bin/python ml/train.py --include-db-feedback
  ```
