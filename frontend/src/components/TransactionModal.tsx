import { useEffect, useId, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { Sparkles, X } from 'lucide-react';
import { categoriesApi, extractErrorMessage } from '../services/api';
import type {
  CategorizePreviewResponse,
  CategoryListResponse,
  Transaction,
  TransactionPayload,
  TransactionType,
} from '../types';

interface TransactionModalProps {
  open: boolean;
  editingTransaction: Transaction | null;
  categories: CategoryListResponse | null;
  onClose: () => void;
  onSave: (payload: TransactionPayload, editingId: number | null) => Promise<void>;
}

function getTodayIso(): string {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, '0');
  const d = String(now.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

export function TransactionModal({
  open,
  editingTransaction,
  categories,
  onClose,
  onSave,
}: TransactionModalProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const formId = useId();

  const [transactionDate, setTransactionDate] = useState(getTodayIso());
  const [description, setDescription] = useState('');
  const [merchant, setMerchant] = useState('');
  const [amount, setAmount] = useState('');
  const [transactionType, setTransactionType] = useState<TransactionType>('expense');
  const [category, setCategory] = useState('auto');
  const [notes, setNotes] = useState('');

  const [preview, setPreview] = useState<CategorizePreviewResponse | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open) {
      if (editingTransaction) {
        setTransactionDate(editingTransaction.transaction_date);
        setDescription(editingTransaction.description);
        setMerchant(editingTransaction.merchant ?? '');
        setAmount(String(Number(editingTransaction.amount)));
        setTransactionType(editingTransaction.transaction_type);
        setCategory(editingTransaction.category);
        setNotes(editingTransaction.notes ?? '');
      } else {
        setTransactionDate(getTodayIso());
        setDescription('');
        setMerchant('');
        setAmount('');
        setTransactionType('expense');
        setCategory('auto');
        setNotes('');
      }
      setPreview(null);
      setError(null);
      if (!dialog.open) dialog.showModal();
    } else if (dialog.open) {
      dialog.close();
    }
  }, [open, editingTransaction]);

  const handlePreviewCategory = async () => {
    if (!description.trim()) return;
    setPreviewLoading(true);
    setError(null);
    try {
      const res = await categoriesApi.preview(
        description.trim(),
        merchant.trim() || null,
        transactionType
      );
      setPreview(res);
    } catch (err) {
      setError(extractErrorMessage(err, 'Could not preview categorization.'));
    } finally {
      setPreviewLoading(false);
    }
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);

    const parsedAmount = Number(amount);
    if (!Number.isFinite(parsedAmount) || parsedAmount <= 0) {
      setError('Amount must be a positive number.');
      return;
    }
    if (!description.trim()) {
      setError('Description is required.');
      return;
    }

    setSaving(true);
    try {
      await onSave(
        {
          transaction_date: transactionDate,
          description: description.trim(),
          merchant: merchant.trim() || null,
          amount: Math.round(parsedAmount * 100) / 100,
          transaction_type: transactionType,
          category: category === 'auto' ? null : category,
          notes: notes.trim() || null,
        },
        editingTransaction ? editingTransaction.id : null
      );
      onClose();
    } catch (err) {
      setError(extractErrorMessage(err, 'Could not save transaction.'));
    } finally {
      setSaving(false);
    }
  };

  const categoryOptions =
    transactionType === 'income'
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
    <dialog
      ref={dialogRef}
      className="app-dialog"
      aria-labelledby={titleId}
      onCancel={(e) => {
        e.preventDefault();
        if (!saving) onClose();
      }}
    >
      <div className="dialog-header">
        <h2 id={titleId} className="dialog-title">
          {editingTransaction ? 'Edit transaction' : 'Add transaction'}
        </h2>
        <button
          type="button"
          className="btn btn-ghost btn-icon"
          aria-label="Close dialog"
          disabled={saving}
          onClick={onClose}
        >
          <X size={18} />
        </button>
      </div>

      <form id={formId} onSubmit={handleSubmit} method="post">
        <div className="dialog-body">
          {error ? (
            <div className="alert alert-error" role="alert" style={{ marginBottom: 14 }}>
              {error}
            </div>
          ) : null}

          <div className="form-grid">
            <div className="form-field">
              <label className="form-label" htmlFor="txn-type">
                Type
              </label>
              <select
                id="txn-type"
                name="transaction_type"
                className="select"
                value={transactionType}
                onChange={(e) => {
                  const nextType = e.target.value as TransactionType;
                  setTransactionType(nextType);
                  if (!editingTransaction) setCategory('auto');
                  setPreview(null);
                }}
              >
                <option value="expense">Expense</option>
                <option value="income">Income</option>
              </select>
            </div>

            <div className="form-field">
              <label className="form-label" htmlFor="txn-date">
                Date
              </label>
              <input
                id="txn-date"
                name="transaction_date"
                type="date"
                className="input"
                required
                value={transactionDate}
                onChange={(e) => setTransactionDate(e.target.value)}
              />
            </div>

            <div className="form-field full">
              <label className="form-label" htmlFor="txn-description">
                Description
              </label>
              <input
                id="txn-description"
                name="description"
                type="text"
                className="input"
                required
                maxLength={500}
                placeholder="e.g. UPI-SWIGGY-ORDER-49283 or Monthly salary credit"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
              />
            </div>

            <div className="form-field">
              <label className="form-label" htmlFor="txn-amount">
                Amount (INR)
              </label>
              <input
                id="txn-amount"
                name="amount"
                type="number"
                className="input tabular-nums"
                required
                min="0.01"
                step="0.01"
                placeholder="0.00"
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
              />
            </div>

            <div className="form-field">
              <label className="form-label" htmlFor="txn-merchant">
                Merchant (optional)
              </label>
              <input
                id="txn-merchant"
                name="merchant"
                type="text"
                className="input"
                maxLength={200}
                placeholder="e.g. Swiggy, Uber, Amazon"
                value={merchant}
                onChange={(e) => setMerchant(e.target.value)}
              />
            </div>

            <div className="form-field full">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <label className="form-label" htmlFor="txn-category">
                  Category
                </label>
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  disabled={!description.trim() || previewLoading}
                  onClick={handlePreviewCategory}
                >
                  <Sparkles size={13} />
                  {previewLoading ? 'Checking...' : 'Preview auto-category'}
                </button>
              </div>
              <select
                id="txn-category"
                name="category"
                className="select"
                value={category}
                onChange={(e) => setCategory(e.target.value)}
              >
                {!editingTransaction ? (
                  <option value="auto">Auto-categorize using rules & ML</option>
                ) : null}
                {categoryOptions.map((cat) => (
                  <option key={cat} value={cat}>
                    {cat}
                  </option>
                ))}
                {editingTransaction ? (
                  <option value="Needs Review">Needs Review</option>
                ) : null}
              </select>
              {preview ? (
                <div className="alert alert-info" style={{ marginTop: 6 }}>
                  <div>
                    <strong>Suggested:</strong> {preview.category}
                    {preview.subcategory ? ` / ${preview.subcategory}` : ''} (
                    {Math.round(preview.confidence * 100)}% score ·{' '}
                    {(preview.method || preview.source).replace(/_/g, ' ')})
                    {preview.payment_rail ? ` · ${preview.payment_rail}` : ''}
                    <div className="form-hint" style={{ marginTop: 2 }}>
                      {preview.evidence || preview.note}
                    </div>
                  </div>
                </div>
              ) : null}
            </div>

            <div className="form-field full">
              <label className="form-label" htmlFor="txn-notes">
                Notes (optional)
              </label>
              <textarea
                id="txn-notes"
                name="notes"
                className="textarea"
                maxLength={500}
                placeholder="Any extra context for this record"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
              />
            </div>
          </div>
        </div>

        <div className="dialog-footer">
          <button
            type="button"
            className="btn btn-secondary"
            disabled={saving}
            onClick={onClose}
          >
            Cancel
          </button>
          <button type="submit" className="btn btn-primary" disabled={saving}>
            {saving ? 'Saving...' : editingTransaction ? 'Save changes' : 'Add transaction'}
          </button>
        </div>
      </form>
    </dialog>
  );
}
