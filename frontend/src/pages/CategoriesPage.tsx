import { useCallback, useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { AlertCircle, CheckCircle2, Plus, RefreshCw, Trash2 } from 'lucide-react';
import { CategoryIcon } from '../components/CategoryIcon';
import { EmptyState } from '../components/EmptyState';
import { useAuth } from '../hooks/useAuth';
import {
  categoriesApi,
  extractErrorMessage,
  formatCurrency,
  formatShortDate,
  formatSourceLabel,
  transactionsApi,
} from '../services/api';
import type {
  CategoryListResponse,
  MerchantRule,
  ModelStatus,
  Transaction,
  TransactionType,
} from '../types';

interface CategoriesPageProps {
  categories: CategoryListResponse | null;
  refreshKey: number;
  onDataChanged: () => void;
}

export function CategoriesPage({ categories, refreshKey, onDataChanged }: CategoriesPageProps) {
  const { user } = useAuth();
  const currency = user?.preferred_currency || 'INR';

  const [tab, setTab] = useState<'review' | 'all' | 'rules'>('review');
  const [transactions, setTransactions] = useState<Transaction[]>([]);
  const [rules, setRules] = useState<MerchantRule[]>([]);
  const [modelStatus, setModelStatus] = useState<ModelStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [bulkRunning, setBulkRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Rule form
  const [keyword, setKeyword] = useState('');
  const [ruleCategory, setRuleCategory] = useState('Food and Dining');
  const [ruleSubcategory, setRuleSubcategory] = useState('');
  const [ruleType, setRuleType] = useState<TransactionType>('expense');
  const [savingRule, setSavingRule] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [txnRes, ruleRes, statusRes] = await Promise.all([
        transactionsApi.list({
          needs_review: tab === 'review' ? true : undefined,
          page: 1,
          page_size: 100,
          sort_by: 'transaction_date',
          sort_order: 'desc',
        }),
        categoriesApi.listRules(),
        categoriesApi.modelStatus(),
      ]);
      setTransactions(txnRes.items);
      setRules(ruleRes);
      setModelStatus(statusRes);
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to load categorization data.'));
    } finally {
      setLoading(false);
    }
  }, [tab]);

  useEffect(() => {
    loadData();
  }, [loadData, refreshKey]);

  const handleCorrectCategory = async (txn: Transaction, nextCategory: string) => {
    if (nextCategory === txn.category) return;
    setError(null);
    setNotice(null);
    try {
      await transactionsApi.overrideCategory(txn.id, { category: nextCategory });
      setNotice(
        `Updated "${txn.description}" to ${nextCategory}. Marked as manually corrected and preserved from future bulk auto-categorization.`
      );
      onDataChanged();
      loadData();
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to update category.'));
    }
  };

  const handleBulkCategorize = async () => {
    setBulkRunning(true);
    setError(null);
    setNotice(null);
    try {
      const res = await transactionsApi.bulkCategorize({
        only_uncategorized: false,
        force_override: false,
      });
      setNotice(
        `Categorized ${res.updated_count} of ${res.processed_count} transactions ` +
          `(${res.skipped_corrected_count} manually corrected preserved, ${res.needs_review_count} need review).`
      );
      onDataChanged();
      loadData();
    } catch (err) {
      setError(extractErrorMessage(err, 'Bulk categorization failed.'));
    } finally {
      setBulkRunning(false);
    }
  };

  const handleAddRule = async (e: FormEvent) => {
    e.preventDefault();
    if (!keyword.trim()) return;
    setSavingRule(true);
    setError(null);
    setNotice(null);
    try {
      await categoriesApi.createRule({
        keyword: keyword.trim(),
        category: ruleCategory,
        subcategory: ruleSubcategory.trim() || null,
        transaction_type: ruleType,
      });
      setKeyword('');
      setRuleSubcategory('');
      setNotice('Custom merchant rule saved. Future matching transactions will use this rule.');
      loadData();
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to save custom merchant rule.'));
    } finally {
      setSavingRule(false);
    }
  };

  const handleDeleteRule = async (ruleId: number) => {
    setError(null);
    try {
      await categoriesApi.deleteRule(ruleId);
      loadData();
    } catch (err) {
      setError(extractErrorMessage(err, 'Could not delete rule.'));
    }
  };

  const getCategoryOptions = (type: TransactionType) =>
    type === 'income'
      ? categories?.income_categories ?? ['Salary', 'Freelance Income', 'Other Income']
      : categories?.expense_categories ?? [
          'Food and Dining',
          'Transportation',
          'Shopping',
          'Entertainment',
          'Healthcare',
          'Education',
          'Bills and Utilities',
          'Rent',
          'Subscriptions',
          'Travel',
          'Other Expense',
        ];

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Categories & Rules</h1>
          <p className="page-subtitle">
            Review uncertain predictions, correct categories, and manage merchant keyword mappings.
          </p>
        </div>

        <div className="page-actions">
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            disabled={bulkRunning}
            onClick={handleBulkCategorize}
          >
            <RefreshCw size={14} aria-hidden="true" />
            {bulkRunning ? 'Categorizing...' : 'Run auto-categorize'}
          </button>

          <div className="segmented" role="tablist" aria-label="Category view">
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'review'}
            className={`segmented-btn ${tab === 'review' ? 'active' : ''}`}
            onClick={() => setTab('review')}
          >
            Needs Review
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'all'}
            className={`segmented-btn ${tab === 'all' ? 'active' : ''}`}
            onClick={() => setTab('all')}
          >
            All Predictions
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'rules'}
            className={`segmented-btn ${tab === 'rules' ? 'active' : ''}`}
            onClick={() => setTab('rules')}
          >
            Merchant Rules
          </button>
          </div>
        </div>
      </div>

      {modelStatus ? (
        <section className="stats-grid" aria-label="Categorization model summary">
          <div className="stat-card">
            <span className="stat-label">ML model status</span>
            <span className="stat-value" style={{ fontSize: 18 }}>
              {modelStatus.model_loaded ? 'Loaded' : 'Unavailable'}
            </span>
            <span className="stat-meta">
              {modelStatus.model_metrics?.model_type || 'TF-IDF + Logistic Regression'}
            </span>
          </div>
          <div className="stat-card">
            <span className="stat-label">Confidence threshold</span>
            <span className="stat-value" style={{ fontSize: 18 }}>
              {Math.round(modelStatus.confidence_threshold * 100)}%
            </span>
            <span className="stat-meta">Below threshold marked Needs Review</span>
          </div>
          <div className="stat-card">
            <span className="stat-label">Test accuracy (synthetic)</span>
            <span className="stat-value" style={{ fontSize: 18 }}>
              {modelStatus.model_metrics
                ? `${(modelStatus.model_metrics.accuracy * 100).toFixed(1)}%`
                : 'N/A'}
            </span>
            <span className="stat-meta">
              Held-out macro F1:{' '}
              {modelStatus.model_metrics
                ? `${(modelStatus.model_metrics.f1_macro * 100).toFixed(1)}%`
                : 'N/A'}
            </span>
          </div>
          <div className="stat-card">
            <span className="stat-label">Saved feedback</span>
            <span className="stat-value" style={{ fontSize: 18 }}>
              {modelStatus.total_feedback_entries}
            </span>
            <span className="stat-meta">
              {modelStatus.pending_retrain_count} pending next retrain
            </span>
          </div>
        </section>
      ) : null}

      <div className="alert alert-info">
        <span>
          Deterministic priority engine runs first (custom rules → refunds/reversals → merchant
          combos → exact merchants → aliases → patterns → conflict-checked keywords). The optional
          TF-IDF + Logistic Regression model is only a baseline trained on synthetic data and never
          overrides exact rules. Manual corrections are preserved from bulk re-categorization.
        </span>
      </div>

      {notice ? (
        <div className="alert alert-success" role="status">
          <CheckCircle2 size={16} />
          <span>{notice}</span>
        </div>
      ) : null}

      {error ? (
        <div className="alert alert-error" role="alert">
          <AlertCircle size={16} />
          <span>{error}</span>
        </div>
      ) : null}

      {tab === 'rules' ? (
        <div className="two-col-grid" style={{ alignItems: 'start', gridTemplateColumns: 'minmax(0, 1fr) minmax(0, 1.8fr)' }}>
          <div className="card">
            <div className="card-header">
              <div>
                <h2 className="card-title">Add custom merchant rule</h2>
                <p className="card-subtitle">Overrides global defaults for your account</p>
              </div>
            </div>
            <div className="card-body">
              <form onSubmit={handleAddRule} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                <div className="form-field">
                  <label className="form-label" htmlFor="rule-keyword">
                    Keyword or merchant phrase
                  </label>
                  <input
                    id="rule-keyword"
                    name="keyword"
                    type="text"
                    className="input"
                    required
                    minLength={2}
                    placeholder="e.g. blue tokai, gym membership"
                    value={keyword}
                    onChange={(e) => setKeyword(e.target.value)}
                  />
                </div>
                <div className="form-field">
                  <label className="form-label" htmlFor="rule-type">
                    Transaction type
                  </label>
                  <select
                    id="rule-type"
                    name="transaction_type"
                    className="select"
                    value={ruleType}
                    onChange={(e) => {
                      const next = e.target.value as TransactionType;
                      setRuleType(next);
                      setRuleCategory(next === 'income' ? 'Salary' : 'Food and Dining');
                    }}
                  >
                    <option value="expense">Expense</option>
                    <option value="income">Income</option>
                  </select>
                </div>
                <div className="form-field">
                  <label className="form-label" htmlFor="rule-category">
                    Category
                  </label>
                  <select
                    id="rule-category"
                    name="category"
                    className="select"
                    value={ruleCategory}
                    onChange={(e) => setRuleCategory(e.target.value)}
                  >
                    {getCategoryOptions(ruleType).map((c) => (
                      <option key={c} value={c}>
                        {c}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="form-field">
                  <label className="form-label" htmlFor="rule-subcategory">
                    Subcategory (optional)
                  </label>
                  <input
                    id="rule-subcategory"
                    name="subcategory"
                    type="text"
                    className="input"
                    placeholder="e.g. Cafes & Snacks"
                    value={ruleSubcategory}
                    onChange={(e) => setRuleSubcategory(e.target.value)}
                  />
                </div>
                <button type="submit" className="btn btn-primary" disabled={savingRule}>
                  <Plus size={15} />
                  {savingRule ? 'Saving...' : 'Save rule'}
                </button>
              </form>
            </div>
          </div>

          <div className="card">
            <div className="card-header">
              <div>
                <h2 className="card-title">Active merchant rules</h2>
                <p className="card-subtitle">
                  {rules.filter((r) => !r.is_default).length} custom ·{' '}
                  {rules.filter((r) => r.is_default).length} built-in defaults
                </p>
              </div>
            </div>
            <div className="table-wrapper" tabIndex={0} role="region" aria-label="Merchant rules" style={{ maxHeight: 440, overflowY: 'auto' }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Keyword</th>
                    <th>Category</th>
                    <th>Type</th>
                    <th>Scope</th>
                    <th className="num">Action</th>
                  </tr>
                </thead>
                <tbody>
                  {rules.map((rule) => (
                    <tr key={rule.id}>
                      <td style={{ fontWeight: 500 }}>{rule.keyword}</td>
                      <td>
                        <span className="badge badge-neutral">
                          <CategoryIcon category={rule.category} size={12} />
                          {rule.category}
                        </span>
                        {rule.subcategory ? (
                          <div style={{ fontSize: 11.5, color: 'var(--text-secondary)', marginTop: 2 }}>
                            {rule.subcategory}
                          </div>
                        ) : null}
                      </td>
                      <td style={{ color: 'var(--text-secondary)' }}>{rule.transaction_type}</td>
                      <td>
                        <span className={`badge ${rule.is_default ? 'badge-neutral' : 'badge-accent'}`}>
                          {rule.is_default ? 'Default' : 'Custom'}
                        </span>
                      </td>
                      <td className="num">
                        {!rule.is_default ? (
                          <button
                            type="button"
                            className="btn btn-ghost btn-icon"
                            aria-label={`Delete rule ${rule.keyword}`}
                            onClick={() => handleDeleteRule(rule.id)}
                          >
                            <Trash2 size={14} color="var(--negative)" />
                          </button>
                        ) : (
                          <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>—</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      ) : (
        <div className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">
                {tab === 'review' ? 'Uncertain transactions needing review' : 'Categorized transactions'}
              </h2>
              <p className="card-subtitle">
                Change any category dropdown to correct it and record feedback.
              </p>
            </div>
          </div>

          {loading ? (
            <div className="loading-state">
              <span className="spinner" aria-hidden="true" />
              <span>Loading transactions...</span>
            </div>
          ) : transactions.length === 0 ? (
            <EmptyState
              icon={<CheckCircle2 size={20} />}
              title={
                tab === 'review'
                  ? 'No transactions need review'
                  : 'No transactions recorded yet'
              }
              description={
                tab === 'review'
                  ? 'Every recorded transaction currently meets the categorization confidence threshold.'
                  : 'Add transactions or import a CSV statement to inspect category predictions.'
              }
            />
          ) : (
            <div className="table-wrapper" tabIndex={0} role="region" aria-label="Categorization review table">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Date</th>
                    <th>Description</th>
                    <th>Source & score</th>
                    <th className="num">Amount</th>
                    <th>Category</th>
                  </tr>
                </thead>
                <tbody>
                  {transactions.map((txn) => (
                    <tr key={txn.id}>
                      <td style={{ whiteSpace: 'nowrap', color: 'var(--text-secondary)' }}>
                        {formatShortDate(txn.transaction_date)}
                      </td>
                      <td>
                        <div style={{ fontWeight: 500 }}>{txn.description}</div>
                        <div style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
                          {txn.merchant ? `${txn.merchant} · ` : ''}
                          {txn.subcategory ? `${txn.subcategory} · ` : ''}
                          {txn.classification_evidence || ''}
                        </div>
                      </td>
                      <td style={{ whiteSpace: 'nowrap' }}>
                        <span
                          className={`badge ${
                            txn.category === 'Needs Review' || txn.review_status === 'needs_review'
                              ? 'badge-warning'
                              : txn.is_corrected
                                ? 'badge-positive'
                                : 'badge-neutral'
                          }`}
                        >
                          {formatSourceLabel(txn.categorization_source)} ·{' '}
                          {Math.round(txn.confidence * 100)}%
                        </span>
                      </td>
                      <td
                        className={`num ${
                          txn.transaction_type === 'income' ? 'amount-income' : 'amount-expense'
                        }`}
                      >
                        {txn.transaction_type === 'income' ? '+' : '-'}
                        {formatCurrency(txn.amount, currency)}
                      </td>
                      <td style={{ minWidth: 190 }}>
                        <select
                          className="select"
                          aria-label={`Category for ${txn.description}`}
                          value={txn.category}
                          onChange={(e) => handleCorrectCategory(txn, e.target.value)}
                        >
                          {txn.category === 'Needs Review' ? (
                            <option value="Needs Review">Needs Review</option>
                          ) : null}
                          {getCategoryOptions(txn.transaction_type).map((cat) => (
                            <option key={cat} value={cat}>
                              {cat}
                            </option>
                          ))}
                        </select>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </>
  );
}
