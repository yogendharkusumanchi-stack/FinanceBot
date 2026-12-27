import { useCallback, useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { AlertCircle, CheckCircle2, PiggyBank, Plus, Trash2 } from 'lucide-react';
import { CategoryIcon } from '../components/CategoryIcon';
import { ConfirmDialog } from '../components/ConfirmDialog';
import { EmptyState } from '../components/EmptyState';
import { StatCard } from '../components/StatCard';
import { useAuth } from '../hooks/useAuth';
import { budgetsApi, extractErrorMessage, formatCurrency } from '../services/api';
import type { BudgetProgress, BudgetSummary, CategoryListResponse } from '../types';

interface BudgetsPageProps {
  categories: CategoryListResponse | null;
  refreshKey: number;
  onDataChanged: () => void;
}

function monthRange(): { start: string; end: string } {
  const now = new Date();
  const s = new Date(now.getFullYear(), now.getMonth(), 1);
  const e = new Date(now.getFullYear(), now.getMonth() + 1, 0);
  const fmt = (d: Date) =>
    `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  return { start: fmt(s), end: fmt(e) };
}

export function BudgetsPage({ categories, refreshKey, onDataChanged }: BudgetsPageProps) {
  const { user } = useAuth();
  const currency = user?.preferred_currency || 'INR';

  const [summary, setSummary] = useState<BudgetSummary | null>(null);
  const [showInactive, setShowInactive] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Create form
  const range = monthRange();
  const [scope, setScope] = useState<'overall' | 'category' | 'subcategory'>('category');
  const [category, setCategory] = useState('Food and Dining');
  const [subcategory, setSubcategory] = useState('');
  const [amount, setAmount] = useState('');
  const [startDate, setStartDate] = useState(range.start);
  const [endDate, setEndDate] = useState(range.end);
  const [description, setDescription] = useState('');
  const [saving, setSaving] = useState(false);

  const [deleting, setDeleting] = useState<BudgetProgress | null>(null);
  const [deleteBusy, setDeleteBusy] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await budgetsApi.summary(!showInactive);
      setSummary(res);
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to load budgets.'));
    } finally {
      setLoading(false);
    }
  }, [showInactive]);

  useEffect(() => {
    loadData();
  }, [loadData, refreshKey]);

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    const numAmt = Number(amount);
    if (!Number.isFinite(numAmt) || numAmt <= 0) {
      setError('Budget amount must be greater than zero.');
      return;
    }
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      await budgetsApi.create({
        scope,
        category: scope === 'overall' ? null : category,
        subcategory: scope === 'subcategory' ? subcategory.trim() : null,
        amount: Math.round(numAmt * 100) / 100,
        period_type: 'monthly',
        start_date: startDate,
        end_date: endDate,
        is_recurring: true,
        alert_thresholds: [50, 75, 90, 100],
        description: description.trim() || null,
      });
      setAmount('');
      setSubcategory('');
      setDescription('');
      setNotice('Budget created and tracking live spending.');
      onDataChanged();
      loadData();
    } catch (err) {
      setError(extractErrorMessage(err, 'Could not create budget.'));
    } finally {
      setSaving(false);
    }
  };

  const handleToggleActive = async (b: BudgetProgress) => {
    setError(null);
    try {
      await budgetsApi.update(b.id, { is_active: !b.is_active });
      onDataChanged();
      loadData();
    } catch (err) {
      setError(extractErrorMessage(err, 'Could not update budget status.'));
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleting) return;
    setDeleteBusy(true);
    setError(null);
    try {
      await budgetsApi.remove(deleting.id);
      setDeleting(null);
      onDataChanged();
      loadData();
    } catch (err) {
      setError(extractErrorMessage(err, 'Could not delete budget.'));
    } finally {
      setDeleteBusy(false);
    }
  };

  const expenseCategories = categories?.expense_categories ?? [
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
    'Financial',
    'Other Expense',
  ];

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Budgets</h1>
          <p className="page-subtitle">
            Track monthly overall, category, and subcategory spending limits with threshold alerts.
          </p>
        </div>
        <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 13, color: 'var(--text-secondary)', cursor: 'pointer' }}>
          <input
            type="checkbox"
            checked={showInactive}
            onChange={(e) => setShowInactive(e.target.checked)}
          />
          Show inactive / previous
        </label>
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

      {summary ? (
        <section className="stats-grid" aria-label="Budget overview metrics">
          <StatCard
            label="Total monthly budget"
            value={formatCurrency(summary.total_budgeted, currency)}
            meta={`${summary.active_budget_count} active budget(s)`}
          />
          <StatCard
            label="Total spent"
            value={formatCurrency(summary.total_spent, currency)}
            meta={`${summary.overall_percent_consumed}% consumed`}
          />
          <StatCard
            label="Remaining"
            value={formatCurrency(summary.total_remaining, currency)}
            tone={Number(summary.total_remaining) < 0 ? 'negative' : 'positive'}
            meta="Excludes income & investments"
          />
          <StatCard
            label="Alerts"
            value={String(summary.unread_alert_count)}
            meta={`${summary.warning_count} warning · ${summary.exceeded_count} exceeded`}
          />
        </section>
      ) : null}

      <div className="two-col-grid" style={{ alignItems: 'start', gridTemplateColumns: 'minmax(0, 1fr) minmax(0, 1.8fr)' }}>
        <div className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Create budget</h2>
              <p className="card-subtitle">Default alerts trigger at 50%, 75%, 90%, and 100%</p>
            </div>
          </div>
          <div className="card-body">
            <form onSubmit={handleCreate} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
              <div className="form-field">
                <label className="form-label" htmlFor="b-scope">Scope</label>
                <select
                  id="b-scope"
                  className="select"
                  value={scope}
                  onChange={(e) => setScope(e.target.value as 'overall' | 'category' | 'subcategory')}
                >
                  <option value="overall">Overall monthly budget</option>
                  <option value="category">Category budget</option>
                  <option value="subcategory">Subcategory budget</option>
                </select>
              </div>

              {scope !== 'overall' ? (
                <div className="form-field">
                  <label className="form-label" htmlFor="b-cat">Category</label>
                  <select
                    id="b-cat"
                    className="select"
                    value={category}
                    onChange={(e) => setCategory(e.target.value)}
                  >
                    {expenseCategories.map((c) => (
                      <option key={c} value={c}>{c}</option>
                    ))}
                  </select>
                </div>
              ) : null}

              {scope === 'subcategory' ? (
                <div className="form-field">
                  <label className="form-label" htmlFor="b-subcat">Subcategory</label>
                  <input
                    id="b-subcat"
                    type="text"
                    className="input"
                    required
                    placeholder="e.g. Groceries, Food Delivery"
                    value={subcategory}
                    onChange={(e) => setSubcategory(e.target.value)}
                  />
                </div>
              ) : null}

              <div className="form-field">
                <label className="form-label" htmlFor="b-amount">Budget limit (INR)</label>
                <input
                  id="b-amount"
                  type="number"
                  className="input tabular-nums"
                  required
                  min="1"
                  step="0.01"
                  placeholder="5000"
                  value={amount}
                  onChange={(e) => setAmount(e.target.value)}
                />
              </div>

              <div className="form-grid">
                <div className="form-field">
                  <label className="form-label" htmlFor="b-start">Start date</label>
                  <input
                    id="b-start"
                    type="date"
                    className="input"
                    required
                    value={startDate}
                    onChange={(e) => setStartDate(e.target.value)}
                  />
                </div>
                <div className="form-field">
                  <label className="form-label" htmlFor="b-end">End date</label>
                  <input
                    id="b-end"
                    type="date"
                    className="input"
                    required
                    value={endDate}
                    onChange={(e) => setEndDate(e.target.value)}
                  />
                </div>
              </div>

              <div className="form-field">
                <label className="form-label" htmlFor="b-desc">Description (optional)</label>
                <input
                  id="b-desc"
                  type="text"
                  className="input"
                  maxLength={300}
                  placeholder="Monthly target notes"
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                />
              </div>

              <button type="submit" className="btn btn-primary" disabled={saving}>
                <Plus size={15} />
                {saving ? 'Creating...' : 'Create budget'}
              </button>
            </form>
          </div>
        </div>

        <div className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Budget progress</h2>
              <p className="card-subtitle">Live calculations from recorded expenses</p>
            </div>
          </div>
          <div className="card-body">
            {loading ? (
              <div className="loading-state">
                <span className="spinner" aria-hidden="true" />
                <span>Loading budgets...</span>
              </div>
            ) : !summary || summary.budgets.length === 0 ? (
              <EmptyState
                icon={<PiggyBank size={20} />}
                title="No budgets configured yet"
                description="Create an overall or category monthly budget to monitor spending limits and receive threshold alerts."
              />
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
                {summary.budgets.map((b) => {
                  const title =
                    b.scope === 'overall'
                      ? 'Overall Monthly Budget'
                      : b.subcategory
                        ? `${b.category} / ${b.subcategory}`
                        : b.category || 'Budget';
                  const fillWidth = Math.min(100, Math.max(0, b.percent_consumed));
                  return (
                    <div
                      key={b.id}
                      style={{
                        border: '1px solid var(--border)',
                        borderRadius: 10,
                        padding: '14px 16px',
                        display: 'flex',
                        flexDirection: 'column',
                        gap: 8,
                        opacity: b.is_active ? 1 : 0.65,
                      }}
                    >
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                          <CategoryIcon category={b.category || 'Other Expense'} size={15} />
                          <strong>{title}</strong>
                          <span
                            className={`badge ${
                              b.status === 'exceeded'
                                ? 'badge-negative'
                                : b.status === 'warning'
                                  ? 'badge-warning'
                                  : 'badge-positive'
                            }`}
                          >
                            {b.status === 'exceeded'
                              ? 'Exceeded'
                              : b.status === 'warning'
                                ? 'Warning'
                                : 'On track'}
                          </span>
                        </div>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            onClick={() => handleToggleActive(b)}
                          >
                            {b.is_active ? 'Pause' : 'Activate'}
                          </button>
                          <button
                            type="button"
                            className="btn btn-ghost btn-icon"
                            aria-label={`Delete budget ${title}`}
                            onClick={() => setDeleting(b)}
                          >
                            <Trash2 size={14} color="var(--negative)" />
                          </button>
                        </div>
                      </div>

                      <div className="progress-track" role="progressbar" aria-valuenow={b.percent_consumed} aria-valuemin={0} aria-valuemax={100}>
                        <div className={`progress-fill ${b.status}`} style={{ width: `${fillWidth}%` }} />
                      </div>

                      <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12.5, color: 'var(--text-secondary)', flexWrap: 'wrap', gap: 6 }}>
                        <span className="tabular-nums">
                          Spent <strong>{formatCurrency(b.spent, currency)}</strong> of{' '}
                          {formatCurrency(b.amount, currency)} ({b.percent_consumed}%)
                        </span>
                        <span className="tabular-nums">
                          Remaining: <strong>{formatCurrency(b.remaining, currency)}</strong> · {b.days_remaining} day(s) left · Projected: {formatCurrency(b.projected_spending, currency)}
                        </span>
                      </div>
                      <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                        Period: {b.start_date} to {b.end_date}
                        {b.description ? ` · ${b.description}` : ''}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      </div>

      <ConfirmDialog
        open={deleting !== null}
        title="Delete budget"
        message="Are you sure you want to delete this budget and its threshold alert history?"
        confirmLabel="Delete budget"
        busy={deleteBusy}
        onCancel={() => setDeleting(null)}
        onConfirm={handleConfirmDelete}
      />
    </>
  );
}
