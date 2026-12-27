import { useCallback, useEffect, useState } from 'react';
import {
  AlertCircle,
  Check,
  CheckCircle2,
  Pause,
  Play,
  RefreshCw,
  Repeat,
  Trash2,
  X,
} from 'lucide-react';
import { CategoryIcon } from '../components/CategoryIcon';
import { ConfirmDialog } from '../components/ConfirmDialog';
import { EmptyState } from '../components/EmptyState';
import { useAuth } from '../hooks/useAuth';
import { extractErrorMessage, formatCurrency, formatShortDate, recurringApi } from '../services/api';
import type { RecurringExpense } from '../types';

interface RecurringPageProps {
  refreshKey: number;
  onDataChanged: () => void;
}

function reminderBadgeClass(status: RecurringExpense['reminder_status']): string {
  switch (status) {
    case 'overdue':
      return 'badge-negative';
    case 'due_today':
    case 'due_soon':
      return 'badge-warning';
    case 'upcoming_this_month':
      return 'badge-accent';
    case 'paused':
    case 'rejected':
      return 'badge-neutral';
    default:
      return 'badge-positive';
  }
}

export function RecurringPage({ refreshKey, onDataChanged }: RecurringPageProps) {
  const { user } = useAuth();
  const currency = user?.preferred_currency || 'INR';

  const [items, setItems] = useState<RecurringExpense[]>([]);
  const [loading, setLoading] = useState(true);
  const [detecting, setDetecting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<RecurringExpense | null>(null);
  const [deleteBusy, setDeleteBusy] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await recurringApi.list(false);
      setItems(res);
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to load recurring expenses.'));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData, refreshKey]);

  const handleDetect = async () => {
    setDetecting(true);
    setError(null);
    setNotice(null);
    try {
      const res = await recurringApi.detect(7);
      setNotice(
        `Analyzed ${res.analyzed_transactions} expense(s): ${res.newly_detected} newly detected, ${res.updated_existing} updated.`
      );
      onDataChanged();
      loadData();
    } catch (err) {
      setError(extractErrorMessage(err, 'Recurring detection failed.'));
    } finally {
      setDetecting(false);
    }
  };

  const handleAction = async (rec: RecurringExpense, action: 'confirm' | 'pause' | 'resume' | 'reject') => {
    setError(null);
    setNotice(null);
    try {
      if (action === 'confirm') {
        await recurringApi.confirm(rec.id);
        setNotice(`Confirmed "${rec.merchant}" as a recurring payment.`);
      } else if (action === 'pause') {
        await recurringApi.update(rec.id, { status: 'paused' });
        setNotice(`Paused reminders for "${rec.merchant}".`);
      } else if (action === 'resume') {
        await recurringApi.update(rec.id, { status: 'confirmed' });
        setNotice(`Resumed "${rec.merchant}".`);
      } else {
        await recurringApi.update(rec.id, { status: 'rejected' });
        setNotice(`Rejected "${rec.merchant}" from recurring expenses.`);
      }
      onDataChanged();
      loadData();
    } catch (err) {
      setError(extractErrorMessage(err, 'Could not update recurring expense.'));
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleting) return;
    setDeleteBusy(true);
    setError(null);
    try {
      await recurringApi.remove(deleting.id);
      setDeleting(null);
      onDataChanged();
      loadData();
    } catch (err) {
      setError(extractErrorMessage(err, 'Could not delete recurring expense.'));
    } finally {
      setDeleteBusy(false);
    }
  };

  const upcomingCount = items.filter((i) =>
    ['overdue', 'due_today', 'due_soon', 'upcoming_this_month'].includes(i.reminder_status)
  ).length;

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Recurring Expenses</h1>
          <p className="page-subtitle">
            Detect subscriptions, rent, bills, and EMIs from payment intervals. Detection never creates transactions automatically.
          </p>
        </div>
        <button type="button" className="btn btn-primary" disabled={detecting} onClick={handleDetect}>
          <RefreshCw size={15} aria-hidden="true" />
          {detecting ? 'Scanning history...' : 'Detect recurring'}
        </button>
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

      <div className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">Detected & confirmed recurring payments</h2>
            <p className="card-subtitle">
              {items.length} tracked · {upcomingCount} upcoming or overdue
            </p>
          </div>
        </div>

        {loading ? (
          <div className="loading-state">
            <span className="spinner" aria-hidden="true" />
            <span>Loading recurring expenses...</span>
          </div>
        ) : items.length === 0 ? (
          <EmptyState
            icon={<Repeat size={20} />}
            title="No recurring payments detected yet"
            description="Record at least two payments for the same merchant on recurring weekly, monthly, quarterly, or annual intervals, then click Detect recurring."
            action={
              <button type="button" className="btn btn-primary" disabled={detecting} onClick={handleDetect}>
                <RefreshCw size={14} />
                Run detection
              </button>
            }
          />
        ) : (
          <div className="table-wrapper" tabIndex={0} role="region" aria-label="Recurring expenses table">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Merchant</th>
                  <th>Category</th>
                  <th className="num">Typical amount</th>
                  <th>Frequency</th>
                  <th>Last / Next due</th>
                  <th>Status</th>
                  <th className="num">Actions</th>
                </tr>
              </thead>
              <tbody>
                {items.map((rec) => (
                  <tr key={rec.id}>
                    <td>
                      <div style={{ fontWeight: 500 }}>{rec.merchant}</div>
                      <div style={{ fontSize: 11.5, color: 'var(--text-secondary)' }}>
                        {rec.observed_count} observed · {Math.round(rec.confidence * 100)}% pattern confidence
                      </div>
                    </td>
                    <td>
                      <span className="badge badge-neutral">
                        <CategoryIcon category={rec.category} size={12} />
                        {rec.category}
                      </span>
                    </td>
                    <td className="num" style={{ fontWeight: 600 }}>
                      {formatCurrency(rec.typical_amount, currency)}
                    </td>
                    <td style={{ textTransform: 'capitalize' }}>{rec.frequency}</td>
                    <td style={{ fontSize: 12.5 }}>
                      <div>Next: <strong>{formatShortDate(rec.next_expected_date)}</strong></div>
                      <div style={{ color: 'var(--text-secondary)' }}>Last: {formatShortDate(rec.last_payment_date)}</div>
                    </td>
                    <td>
                      <div style={{ display: 'flex', flexDirection: 'column', gap: 4, alignItems: 'flex-start' }}>
                        <span className={`badge ${rec.status === 'confirmed' ? 'badge-positive' : 'badge-neutral'}`}>
                          {rec.status}
                        </span>
                        <span className={`badge ${reminderBadgeClass(rec.reminder_status)}`}>
                          {rec.reminder_status.replace(/_/g, ' ')}
                        </span>
                      </div>
                    </td>
                    <td className="num">
                      <div style={{ display: 'inline-flex', gap: 4 }}>
                        {rec.status === 'detected' ? (
                          <>
                            <button
                              type="button"
                              className="btn btn-ghost btn-icon"
                              title="Confirm recurring payment"
                              aria-label={`Confirm ${rec.merchant}`}
                              onClick={() => handleAction(rec, 'confirm')}
                            >
                              <Check size={15} color="var(--positive)" />
                            </button>
                            <button
                              type="button"
                              className="btn btn-ghost btn-icon"
                              title="Reject detection"
                              aria-label={`Reject ${rec.merchant}`}
                              onClick={() => handleAction(rec, 'reject')}
                            >
                              <X size={15} color="var(--negative)" />
                            </button>
                          </>
                        ) : null}
                        {rec.status === 'paused' ? (
                          <button
                            type="button"
                            className="btn btn-ghost btn-icon"
                            title="Resume reminders"
                            aria-label={`Resume ${rec.merchant}`}
                            onClick={() => handleAction(rec, 'resume')}
                          >
                            <Play size={14} color="var(--positive)" />
                          </button>
                        ) : rec.status === 'confirmed' ? (
                          <button
                            type="button"
                            className="btn btn-ghost btn-icon"
                            title="Pause reminders"
                            aria-label={`Pause ${rec.merchant}`}
                            onClick={() => handleAction(rec, 'pause')}
                          >
                            <Pause size={14} />
                          </button>
                        ) : null}
                        <button
                          type="button"
                          className="btn btn-ghost btn-icon"
                          title="Delete"
                          aria-label={`Delete ${rec.merchant}`}
                          onClick={() => setDeleting(rec)}
                        >
                          <Trash2 size={14} color="var(--negative)" />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <ConfirmDialog
        open={deleting !== null}
        title="Delete recurring expense"
        message={
          deleting
            ? `Delete "${deleting.merchant}" from recurring expenses? Existing historical transactions will NOT be deleted.`
            : ''
        }
        confirmLabel="Delete"
        busy={deleteBusy}
        onCancel={() => setDeleting(null)}
        onConfirm={handleConfirmDelete}
      />
    </>
  );
}
