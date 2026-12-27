import { useCallback, useEffect, useState } from 'react';
import {
  AlertCircle,
  ArrowDownRight,
  ArrowUpRight,
  Plus,
  ReceiptText,
  Scale,
  Upload,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { CategoryIcon } from '../components/CategoryIcon';
import { EmptyState } from '../components/EmptyState';
import { StatCard } from '../components/StatCard';
import { useAuth } from '../hooks/useAuth';
import {
  analyticsApi,
  extractErrorMessage,
  formatCurrency,
  formatShortDate,
  transactionsApi,
} from '../services/api';
import type {
  CategoryAnalyticsResponse,
  MonthlyAnalyticsResponse,
  PageRoute,
  SummaryData,
  Transaction,
} from '../types';

const CHART_COLORS = [
  '#526B82',
  '#38866A',
  '#7D8FA3',
  '#B08B57',
  '#6E8C88',
  '#8C6E74',
  '#A5B0BD',
];

interface DashboardPageProps {
  refreshKey: number;
  onAddTransaction: () => void;
  onNavigate: (page: PageRoute) => void;
}

export function DashboardPage({ refreshKey, onAddTransaction, onNavigate }: DashboardPageProps) {
  const { user } = useAuth();
  const currency = user?.preferred_currency || 'INR';

  const [summary, setSummary] = useState<SummaryData | null>(null);
  const [monthly, setMonthly] = useState<MonthlyAnalyticsResponse | null>(null);
  const [categories, setCategories] = useState<CategoryAnalyticsResponse | null>(null);
  const [recent, setRecent] = useState<Transaction[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [sumRes, monRes, catRes, txnRes] = await Promise.all([
        analyticsApi.summary(),
        analyticsApi.monthly(),
        analyticsApi.categories('expense'),
        transactionsApi.list({ page: 1, page_size: 6, sort_by: 'transaction_date', sort_order: 'desc' }),
      ]);
      setSummary(sumRes);
      setMonthly(monRes);
      setCategories(catRes);
      setRecent(txnRes.items);
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to load dashboard data.'));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData, refreshKey]);

  const netValue = summary ? Number(summary.net_cash_flow) : 0;
  const monthlyChartData = (monthly?.months ?? []).map((m) => ({
    label: m.label,
    Income: Number(m.income),
    Expenses: Number(m.expenses),
  }));
  const categoryChartData = (categories?.categories ?? []).slice(0, 6).map((c) => ({
    name: c.category,
    value: Number(c.total),
    percentage: c.percentage,
  }));

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Overview</h1>
          <p className="page-subtitle">
            Summary of your recorded income, expenses, and categorized spending.
          </p>
        </div>
        <div className="page-actions">
          <button type="button" className="btn btn-secondary" onClick={() => onNavigate('import')}>
            <Upload size={15} />
            Import CSV
          </button>
          <button type="button" className="btn btn-primary" onClick={onAddTransaction}>
            <Plus size={15} />
            Add transaction
          </button>
        </div>
      </div>

      {error ? (
        <div className="alert alert-error" role="alert">
          <AlertCircle size={16} />
          <span>{error}</span>
        </div>
      ) : null}

      {loading ? (
        <div className="card">
          <div className="loading-state">
            <span className="spinner" aria-hidden="true" />
            <span>Loading financial overview...</span>
          </div>
        </div>
      ) : (
        <>
          <section className="stats-grid" aria-label="Financial summary metrics">
            <StatCard
              label="Total income"
              value={formatCurrency(summary?.total_income, currency)}
              meta={`${summary?.income_count ?? 0} recorded credit${summary?.income_count === 1 ? '' : 's'}`}
              icon={<ArrowUpRight size={16} color="var(--positive)" />}
              tone="positive"
            />
            <StatCard
              label="Total expenses"
              value={formatCurrency(summary?.total_expenses, currency)}
              meta={`${summary?.expense_count ?? 0} recorded debit${summary?.expense_count === 1 ? '' : 's'}`}
              icon={<ArrowDownRight size={16} />}
            />
            <StatCard
              label="Income minus expenses"
              value={formatCurrency(summary?.net_cash_flow, currency)}
              meta="Recorded net cash flow"
              icon={<Scale size={16} />}
              tone={netValue > 0 ? 'positive' : netValue < 0 ? 'negative' : 'default'}
            />
            <StatCard
              label="Needs review"
              value={String(summary?.needs_review_count ?? 0)}
              meta={
                summary?.top_spending_category
                  ? `Top spend: ${summary.top_spending_category}`
                  : 'Uncertain categorizations'
              }
              icon={<AlertCircle size={16} />}
            />
          </section>

          {summary && summary.transaction_count > 0 ? (
            <div className="alert alert-info">
              <span>{summary.disclaimer}</span>
            </div>
          ) : null}

          {summary && summary.transaction_count === 0 ? (
            <div className="card">
              <EmptyState
                icon={<ReceiptText size={20} />}
                title="No transactions recorded yet"
                description="Add your first income or expense manually, or upload a bank statement in CSV format to see automated categorization and charts."
                action={
                  <div style={{ display: 'flex', gap: 10, justifyContent: 'center', flexWrap: 'wrap' }}>
                    <button type="button" className="btn btn-primary" onClick={onAddTransaction}>
                      <Plus size={15} />
                      Add transaction
                    </button>
                    <button type="button" className="btn btn-secondary" onClick={() => onNavigate('import')}>
                      <Upload size={15} />
                      Import CSV
                    </button>
                  </div>
                }
              />
            </div>
          ) : (
            <>
              <section className="charts-grid">
                <div className="card">
                  <div className="card-header">
                    <div>
                      <h2 className="card-title">Monthly spending trend</h2>
                      <p className="card-subtitle">Recorded income versus expenses by month</p>
                    </div>
                  </div>
                  <div className="card-body" style={{ height: 290 }}>
                    {monthlyChartData.length === 0 ? (
                      <div className="loading-state">No monthly data yet.</div>
                    ) : (
                      <ResponsiveContainer width="100%" height="100%">
                        <BarChart data={monthlyChartData} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                          <CartesianGrid strokeDasharray="3 3" stroke="#E4E8ED" vertical={false} />
                          <XAxis dataKey="label" tick={{ fill: '#687385', fontSize: 12 }} axisLine={{ stroke: '#E4E8ED' }} tickLine={false} />
                          <YAxis tick={{ fill: '#687385', fontSize: 12 }} axisLine={false} tickLine={false} width={64} />
                          <Tooltip
                            formatter={(val: number) => formatCurrency(val, currency)}
                            contentStyle={{
                              backgroundColor: '#FFFFFF',
                              borderColor: '#E4E8ED',
                              borderRadius: 8,
                              fontSize: 12.5,
                            }}
                          />
                          <Bar dataKey="Income" fill="#38866A" radius={[4, 4, 0, 0]} maxBarSize={36} />
                          <Bar dataKey="Expenses" fill="#526B82" radius={[4, 4, 0, 0]} maxBarSize={36} />
                        </BarChart>
                      </ResponsiveContainer>
                    )}
                  </div>
                </div>

                <div className="card">
                  <div className="card-header">
                    <div>
                      <h2 className="card-title">Category breakdown</h2>
                      <p className="card-subtitle">Top expense categories</p>
                    </div>
                  </div>
                  <div className="card-body" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                    {categoryChartData.length === 0 ? (
                      <div className="loading-state">No expenses recorded yet.</div>
                    ) : (
                      <>
                        <div style={{ height: 180 }}>
                          <ResponsiveContainer width="100%" height="100%">
                            <PieChart>
                              <Pie
                                data={categoryChartData}
                                dataKey="value"
                                nameKey="name"
                                cx="50%"
                                cy="50%"
                                innerRadius={48}
                                outerRadius={78}
                                paddingAngle={2}
                              >
                                {categoryChartData.map((_, idx) => (
                                  <Cell key={idx} fill={CHART_COLORS[idx % CHART_COLORS.length]} />
                                ))}
                              </Pie>
                              <Tooltip
                                formatter={(val: number) => formatCurrency(val, currency)}
                                contentStyle={{
                                  backgroundColor: '#FFFFFF',
                                  borderColor: '#E4E8ED',
                                  borderRadius: 8,
                                  fontSize: 12.5,
                                }}
                              />
                            </PieChart>
                          </ResponsiveContainer>
                        </div>
                        <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                          {categoryChartData.map((item, idx) => (
                            <div
                              key={item.name}
                              style={{
                                display: 'flex',
                                alignItems: 'center',
                                justifyContent: 'space-between',
                                fontSize: 12.5,
                              }}
                            >
                              <span style={{ display: 'flex', alignItems: 'center', gap: 7, color: 'var(--text-primary)' }}>
                                <span
                                  style={{
                                    width: 9,
                                    height: 9,
                                    borderRadius: 2,
                                    backgroundColor: CHART_COLORS[idx % CHART_COLORS.length],
                                    display: 'inline-block',
                                  }}
                                />
                                {item.name}
                              </span>
                              <span className="tabular-nums" style={{ color: 'var(--text-secondary)' }}>
                                {formatCurrency(item.value, currency)} ({item.percentage}%)
                              </span>
                            </div>
                          ))}
                        </div>
                      </>
                    )}
                  </div>
                </div>
              </section>

              <section className="card">
                <div className="card-header">
                  <div>
                    <h2 className="card-title">Recent transactions</h2>
                    <p className="card-subtitle">Latest recorded entries</p>
                  </div>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => onNavigate('transactions')}
                  >
                    View all
                  </button>
                </div>
                <div className="table-wrapper" tabIndex={0} role="region" aria-label="Recent transactions">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Date</th>
                        <th>Description</th>
                        <th>Category</th>
                        <th className="num">Amount</th>
                      </tr>
                    </thead>
                    <tbody>
                      {recent.map((txn) => (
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
                                txn.category === 'Needs Review' ? 'badge-warning' : 'badge-neutral'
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
                          <td
                            className={`num ${
                              txn.transaction_type === 'income' ? 'amount-income' : 'amount-expense'
                            }`}
                          >
                            {txn.transaction_type === 'income' ? '+' : '-'}
                            {formatCurrency(txn.amount, currency)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            </>
          )}
        </>
      )}
    </>
  );
}
