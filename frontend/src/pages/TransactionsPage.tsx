import { useCallback, useEffect, useState } from 'react';
import {
  AlertCircle,
  ArrowUpDown,
  ChevronLeft,
  ChevronRight,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Trash2,
} from 'lucide-react';
import { CategoryIcon } from '../components/CategoryIcon';
import { ConfirmDialog } from '../components/ConfirmDialog';
import { EmptyState } from '../components/EmptyState';
import { useAuth } from '../hooks/useAuth';
import {
  extractErrorMessage,
  formatCurrency,
  formatShortDate,
  formatSourceLabel,
  transactionsApi,
} from '../services/api';
import type { CategoryListResponse, Transaction, TransactionType } from '../types';

interface TransactionsPageProps {
  categories: CategoryListResponse | null;
  refreshKey: number;
  onAddTransaction: () => void;
  onEditTransaction: (txn: Transaction) => void;
  onDataChanged: () => void;
}

export function TransactionsPage({
  categories,
  refreshKey,
  onAddTransaction,
  onEditTransaction,
  onDataChanged,
}: TransactionsPageProps) {
  const { user } = useAuth();
  const currency = user?.preferred_currency || 'INR';

  const [items, setItems] = useState<Transaction[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const pageSize = 20;

  const [search, setSearch] = useState('');
  const [typeFilter, setTypeFilter] = useState<TransactionType | ''>('');
  const [categoryFilter, setCategoryFilter] = useState('');
  const [onlyReview, setOnlyReview] = useState(false);
  const [sortBy, setSortBy] = useState<'transaction_date' | 'amount' | 'category'>('transaction_date');
  const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('desc');

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [deletingTxn, setDeletingTxn] = useState<Transaction | null>(null);
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [recatBusyId, setRecatBusyId] = useState<number | null>(null);

  const loadTransactions = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await transactionsApi.list({
        search: search.trim() || undefined,
        transaction_type: typeFilter || undefined,
        category: categoryFilter || undefined,
        needs_review: onlyReview ? true : undefined,
        sort_by: sortBy,
        sort_order: sortOrder,
        page,
        page_size: pageSize,
      });
      setItems(res.items);
      setTotal(res.total);
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to fetch transactions.'));
    } finally {
      setLoading(false);
    }
  }, [search, typeFilter, categoryFilter, onlyReview, sortBy, sortOrder, page]);

  const handleRecategorize = async (txn: Transaction) => {
    setRecatBusyId(txn.id);
    setError(null);
    setNotice(null);
    try {
      const res = await transactionsApi.categorize({
        transaction_id: txn.id,
        save: true,
        force_override: false,
      });
      if (res.skipped_reason) {
        setNotice(res.skipped_reason);
      } else {
        setNotice(
          `Re-categorized "${txn.description}" as ${res.category}${
            res.subcategory ? ` / ${res.subcategory}` : ''
          } (${formatSourceLabel(res.method)}).`
        );
        onDataChanged();
        loadTransactions();
      }
    } catch (err) {
      setError(extractErrorMessage(err, 'Could not re-categorize transaction.'));
    } finally {
      setRecatBusyId(null);
    }
  };

  useEffect(() => {
    loadTransactions();
  }, [loadTransactions, refreshKey]);

  const toggleSort = (column: 'transaction_date' | 'amount' | 'category') => {
    if (sortBy === column) {
      setSortOrder((prev) => (prev === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortBy(column);
      setSortOrder('desc');
    }
    setPage(1);
  };

  const handleConfirmDelete = async () => {
    if (!deletingTxn) return;
    setDeleteBusy(true);
    setError(null);
    try {
      await transactionsApi.remove(deletingTxn.id);
      setDeletingTxn(null);
      onDataChanged();
      loadTransactions();
    } catch (err) {
      setError(extractErrorMessage(err, 'Could not delete transaction.'));
    } finally {
      setDeleteBusy(false);
    }
  };

  const totalPages = Math.max(1, Math.ceil(total / pageSize));

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Transactions</h1>
          <p className="page-subtitle">Search, filter, sort, add, edit, or delete your records.</p>
        </div>
        <button type="button" className="btn btn-primary" onClick={onAddTransaction}>
          <Plus size={15} />
          Add transaction
        </button>
      </div>

      {notice ? (
        <div className="alert alert-info" role="status">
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
          <search style={{ width: '100%' }}>
            <div className="filters-bar">
              <div className="search-input-wrap">
                <span className="search-input-icon" aria-hidden="true">
                  <Search size={15} />
                </span>
                <input
                  type="search"
                  className="input"
                  aria-label="Search transactions"
                  placeholder="Search description, merchant, or category..."
                  value={search}
                  onChange={(e) => {
                    setSearch(e.target.value);
                    setPage(1);
                  }}
                />
              </div>

              <select
                className="select"
                style={{ width: 'auto', minWidth: 135 }}
                aria-label="Filter by type"
                value={typeFilter}
                onChange={(e) => {
                  setTypeFilter(e.target.value as TransactionType | '');
                  setPage(1);
                }}
              >
                <option value="">All types</option>
                <option value="expense">Expenses</option>
                <option value="income">Income</option>
              </select>

              <select
                className="select"
                style={{ width: 'auto', minWidth: 170 }}
                aria-label="Filter by category"
                value={categoryFilter}
                onChange={(e) => {
                  setCategoryFilter(e.target.value);
                  setPage(1);
                }}
              >
                <option value="">All categories</option>
                {(categories?.all_categories ?? []).map((cat) => (
                  <option key={cat} value={cat}>
                    {cat}
                  </option>
                ))}
              </select>

              <label
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 6,
                  fontSize: 13,
                  color: 'var(--text-secondary)',
                  cursor: 'pointer',
                }}
              >
                <input
                  type="checkbox"
                  checked={onlyReview}
                  onChange={(e) => {
                    setOnlyReview(e.target.checked);
                    setPage(1);
                  }}
                />
                Needs review
              </label>

              {(search || typeFilter || categoryFilter || onlyReview) ? (
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  onClick={() => {
                    setSearch('');
                    setTypeFilter('');
                    setCategoryFilter('');
                    setOnlyReview(false);
                    setPage(1);
                  }}
                >
                  Clear filters
                </button>
              ) : null}
            </div>
          </search>
        </div>

        {loading ? (
          <div className="loading-state">
            <span className="spinner" aria-hidden="true" />
            <span>Loading transactions...</span>
          </div>
        ) : items.length === 0 ? (
          <EmptyState
            icon={<Search size={20} />}
            title="No matching transactions"
            description={
              search || typeFilter || categoryFilter
                ? 'Try adjusting or clearing your search and filter criteria.'
                : 'Add your first transaction or import a CSV statement to get started.'
            }
            action={
              !search && !typeFilter && !categoryFilter ? (
                <button type="button" className="btn btn-primary" onClick={onAddTransaction}>
                  <Plus size={15} />
                  Add transaction
                </button>
              ) : undefined
            }
          />
        ) : (
          <>
            <div className="table-wrapper" tabIndex={0} role="region" aria-label="Transactions list">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>
                      <button type="button" className="sort-btn" onClick={() => toggleSort('transaction_date')}>
                        Date <ArrowUpDown size={12} aria-hidden="true" />
                      </button>
                    </th>
                    <th>Description</th>
                    <th>Type</th>
                    <th>
                      <button type="button" className="sort-btn" onClick={() => toggleSort('category')}>
                        Category <ArrowUpDown size={12} aria-hidden="true" />
                      </button>
                    </th>
                    <th>Source</th>
                    <th className="num">
                      <button type="button" className="sort-btn" onClick={() => toggleSort('amount')}>
                        Amount <ArrowUpDown size={12} aria-hidden="true" />
                      </button>
                    </th>
                    <th className="num">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((txn) => (
                    <tr key={txn.id}>
                      <td style={{ whiteSpace: 'nowrap', color: 'var(--text-secondary)' }}>
                        {formatShortDate(txn.transaction_date)}
                      </td>
                      <td>
                        <div style={{ fontWeight: 500 }}>{txn.description}</div>
                        {txn.merchant ? (
                          <div style={{ fontSize: 12, color: 'var(--text-secondary)' }}>{txn.merchant}</div>
                        ) : null}
                      </td>
                      <td>
                        <span
                          className={`badge ${
                            txn.transaction_type === 'income' ? 'badge-positive' : 'badge-neutral'
                          }`}
                        >
                          {txn.transaction_type === 'income' ? 'Income' : 'Expense'}
                        </span>
                      </td>
                      <td>
                        <span
                          className={`badge ${
                            txn.category === 'Needs Review' ? 'badge-warning' : 'badge-accent'
                          }`}
                        >
                          <CategoryIcon category={txn.category} size={12} />
                          {txn.category}
                        </span>
                        {txn.subcategory ? (
                          <div style={{ fontSize: 11.5, color: 'var(--text-secondary)', marginTop: 2 }}>
                            {txn.subcategory}
                          </div>
                        ) : null}
                      </td>
                      <td style={{ fontSize: 12, color: 'var(--text-secondary)', whiteSpace: 'nowrap' }}>
                        {formatSourceLabel(txn.categorization_source)}
                        {txn.categorization_source !== 'manual' &&
                        txn.categorization_source !== 'user_corrected' &&
                        txn.categorization_source !== 'csv_provided'
                          ? ` (${Math.round(txn.confidence * 100)}%)`
                          : ''}
                      </td>
                      <td
                        className={`num ${
                          txn.transaction_type === 'income' ? 'amount-income' : 'amount-expense'
                        }`}
                      >
                        {txn.transaction_type === 'income' ? '+' : '-'}
                        {formatCurrency(txn.amount, currency)}
                      </td>
                      <td className="num">
                        <div style={{ display: 'inline-flex', gap: 4 }}>
                          {!txn.is_corrected ? (
                            <button
                              type="button"
                              className="btn btn-ghost btn-icon"
                              aria-label={`Re-categorize ${txn.description}`}
                              title="Re-run automatic categorization"
                              disabled={recatBusyId === txn.id}
                              onClick={() => handleRecategorize(txn)}
                            >
                              <RefreshCw size={14} />
                            </button>
                          ) : null}
                          <button
                            type="button"
                            className="btn btn-ghost btn-icon"
                            aria-label={`Edit ${txn.description}`}
                            onClick={() => onEditTransaction(txn)}
                          >
                            <Pencil size={15} />
                          </button>
                          <button
                            type="button"
                            className="btn btn-ghost btn-icon"
                            aria-label={`Delete ${txn.description}`}
                            onClick={() => setDeletingTxn(txn)}
                          >
                            <Trash2 size={15} color="var(--negative)" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="pagination-bar">
              <span>
                Showing {(page - 1) * pageSize + 1}–{Math.min(page * pageSize, total)} of {total}
              </span>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => p - 1)}
                >
                  <ChevronLeft size={14} /> Previous
                </button>
                <span className="tabular-nums">
                  Page {page} of {totalPages}
                </span>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  disabled={page >= totalPages}
                  onClick={() => setPage((p) => p + 1)}
                >
                  Next <ChevronRight size={14} />
                </button>
              </div>
            </div>
          </>
        )}
      </div>

      <ConfirmDialog
        open={deletingTxn !== null}
        title="Delete transaction"
        message={
          deletingTxn
            ? `Are you sure you want to delete "${deletingTxn.description}" (${formatCurrency(
                deletingTxn.amount,
                currency
              )})? This action cannot be undone.`
            : ''
        }
        confirmLabel="Delete transaction"
        busy={deleteBusy}
        onCancel={() => setDeletingTxn(null)}
        onConfirm={handleConfirmDelete}
      />
    </>
  );
}
