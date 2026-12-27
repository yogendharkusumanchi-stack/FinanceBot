import { useState } from 'react';
import { AlertCircle, CheckCircle2, Download } from 'lucide-react';
import { exportsApi, extractErrorMessage } from '../services/api';
import type { CategoryListResponse, TransactionType } from '../types';

interface ExportsPageProps {
  categories: CategoryListResponse | null;
}

type ExportKind =
  | 'transactions'
  | 'analytics_categories'
  | 'analytics_monthly'
  | 'analytics_merchants'
  | 'budgets'
  | 'recurring';

export function ExportsPage({ categories }: ExportsPageProps) {
  const [kind, setKind] = useState<ExportKind>('transactions');
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [category, setCategory] = useState('');
  const [transactionType, setTransactionType] = useState<TransactionType | ''>('');
  const [merchant, setMerchant] = useState('');
  const [minAmount, setMinAmount] = useState('');
  const [maxAmount, setMaxAmount] = useState('');
  const [downloading, setDownloading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const handleDownload = async () => {
    setDownloading(true);
    setError(null);
    setNotice(null);
    try {
      if (kind === 'transactions') {
        await exportsApi.downloadCsv(
          '/exports/transactions',
          {
            start_date: startDate || undefined,
            end_date: endDate || undefined,
            category: category || undefined,
            transaction_type: transactionType || undefined,
            merchant: merchant.trim() || undefined,
            min_amount: minAmount || undefined,
            max_amount: maxAmount || undefined,
          },
          'transactions_export.csv'
        );
      } else if (kind.startsWith('analytics_')) {
        const reportType = kind.replace('analytics_', '');
        await exportsApi.downloadCsv(
          '/exports/analytics',
          {
            report_type: reportType,
            transaction_type: transactionType || 'expense',
            start_date: startDate || undefined,
            end_date: endDate || undefined,
          },
          `analytics_${reportType}_export.csv`
        );
      } else if (kind === 'budgets') {
        await exportsApi.downloadCsv('/exports/budgets', {}, 'budgets_export.csv');
      } else {
        await exportsApi.downloadCsv('/exports/recurring-expenses', {}, 'recurring_expenses_export.csv');
      }
      setNotice('CSV report downloaded successfully.');
    } catch (err) {
      setError(extractErrorMessage(err, 'CSV export failed.'));
    } finally {
      setDownloading(false);
    }
  };

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Export Center</h1>
          <p className="page-subtitle">
            Download UTF-8 CSV financial reports with formula-injection protection.
          </p>
        </div>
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

      <div className="card" style={{ maxWidth: 720 }}>
        <div className="card-header">
          <div>
            <h2 className="card-title">Configure CSV export</h2>
            <p className="card-subtitle">All exports are strictly scoped to your authenticated account.</p>
          </div>
        </div>
        <div className="card-body" style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <div className="form-field">
            <label className="form-label" htmlFor="exp-kind">Report type</label>
            <select
              id="exp-kind"
              className="select"
              value={kind}
              onChange={(e) => setKind(e.target.value as ExportKind)}
            >
              <option value="transactions">Transactions (all or filtered)</option>
              <option value="analytics_categories">Category-wise spending report</option>
              <option value="analytics_monthly">Monthly analytics report</option>
              <option value="analytics_merchants">Merchant-wise spending report</option>
              <option value="budgets">Budget report</option>
              <option value="recurring">Recurring expenses report</option>
            </select>
          </div>

          {kind !== 'budgets' && kind !== 'recurring' ? (
            <div className="form-grid">
              <div className="form-field">
                <label className="form-label" htmlFor="exp-start">Start date (optional)</label>
                <input
                  id="exp-start"
                  type="date"
                  className="input"
                  value={startDate}
                  onChange={(e) => setStartDate(e.target.value)}
                />
              </div>
              <div className="form-field">
                <label className="form-label" htmlFor="exp-end">End date (optional)</label>
                <input
                  id="exp-end"
                  type="date"
                  className="input"
                  value={endDate}
                  onChange={(e) => setEndDate(e.target.value)}
                />
              </div>

              <div className="form-field">
                <label className="form-label" htmlFor="exp-type">Transaction type</label>
                <select
                  id="exp-type"
                  className="select"
                  value={transactionType}
                  onChange={(e) => setTransactionType(e.target.value as TransactionType | '')}
                >
                  <option value="">All / default</option>
                  <option value="expense">Expense</option>
                  <option value="income">Income</option>
                </select>
              </div>

              {kind === 'transactions' ? (
                <>
                  <div className="form-field">
                    <label className="form-label" htmlFor="exp-cat">Category</label>
                    <select
                      id="exp-cat"
                      className="select"
                      value={category}
                      onChange={(e) => setCategory(e.target.value)}
                    >
                      <option value="">All categories</option>
                      {(categories?.all_categories ?? []).map((c) => (
                        <option key={c} value={c}>{c}</option>
                      ))}
                    </select>
                  </div>
                  <div className="form-field">
                    <label className="form-label" htmlFor="exp-merchant">Merchant contains</label>
                    <input
                      id="exp-merchant"
                      type="text"
                      className="input"
                      placeholder="e.g. Swiggy"
                      value={merchant}
                      onChange={(e) => setMerchant(e.target.value)}
                    />
                  </div>
                  <div className="form-field">
                    <label className="form-label" htmlFor="exp-min">Min amount (INR)</label>
                    <input
                      id="exp-min"
                      type="number"
                      className="input tabular-nums"
                      min="0"
                      step="0.01"
                      value={minAmount}
                      onChange={(e) => setMinAmount(e.target.value)}
                    />
                  </div>
                  <div className="form-field">
                    <label className="form-label" htmlFor="exp-max">Max amount (INR)</label>
                    <input
                      id="exp-max"
                      type="number"
                      className="input tabular-nums"
                      min="0"
                      step="0.01"
                      value={maxAmount}
                      onChange={(e) => setMaxAmount(e.target.value)}
                    />
                  </div>
                </>
              ) : null}
            </div>
          ) : null}

          <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
            <button type="button" className="btn btn-primary" disabled={downloading} onClick={handleDownload}>
              <Download size={15} />
              {downloading ? 'Preparing CSV...' : 'Download CSV'}
            </button>
          </div>
        </div>
      </div>
    </>
  );
}
