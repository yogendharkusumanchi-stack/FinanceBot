import { useCallback, useEffect, useState } from 'react';
import { AlertCircle, BarChart3 } from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { CategoryIcon } from '../components/CategoryIcon';
import { EmptyState } from '../components/EmptyState';
import { StatCard } from '../components/StatCard';
import { useAuth } from '../hooks/useAuth';
import { analyticsApi, extractErrorMessage, formatCurrency, formatShortDate } from '../services/api';
import type {
  CategoryAnalyticsResponse,
  ComparisonResponse,
  MerchantAnalyticsResponse,
  SubcategoryAnalyticsResponse,
  SummaryData,
  TransactionType,
  TrendsResponse,
} from '../types';

interface AnalyticsPageProps {
  refreshKey: number;
}

function isoDate(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
}

export function AnalyticsPage({ refreshKey }: AnalyticsPageProps) {
  const { user } = useAuth();
  const currency = user?.preferred_currency || 'INR';

  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [granularity, setGranularity] = useState<'daily' | 'weekly' | 'monthly'>('monthly');
  const [breakdownType, setBreakdownType] = useState<TransactionType>('expense');

  const [summary, setSummary] = useState<SummaryData | null>(null);
  const [trends, setTrends] = useState<TrendsResponse | null>(null);
  const [categories, setCategories] = useState<CategoryAnalyticsResponse | null>(null);
  const [subcategories, setSubcategories] = useState<SubcategoryAnalyticsResponse | null>(null);
  const [merchants, setMerchants] = useState<MerchantAnalyticsResponse | null>(null);
  const [comparison, setComparison] = useState<ComparisonResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const applyPreset = (preset: 'all' | 'this_month' | 'last_month' | 'last_30' | 'last_7' | 'this_year') => {
    const now = new Date();
    if (preset === 'all') {
      setStartDate('');
      setEndDate('');
      return;
    }
    if (preset === 'this_month') {
      setStartDate(isoDate(new Date(now.getFullYear(), now.getMonth(), 1)));
      setEndDate(isoDate(new Date(now.getFullYear(), now.getMonth() + 1, 0)));
      return;
    }
    if (preset === 'last_month') {
      setStartDate(isoDate(new Date(now.getFullYear(), now.getMonth() - 1, 1)));
      setEndDate(isoDate(new Date(now.getFullYear(), now.getMonth(), 0)));
      return;
    }
    if (preset === 'last_30') {
      const start = new Date(now);
      start.setDate(now.getDate() - 29);
      setStartDate(isoDate(start));
      setEndDate(isoDate(now));
      return;
    }
    if (preset === 'last_7') {
      const start = new Date(now);
      start.setDate(now.getDate() - 6);
      setStartDate(isoDate(start));
      setEndDate(isoDate(now));
      return;
    }
    setStartDate(isoDate(new Date(now.getFullYear(), 0, 1)));
    setEndDate(isoDate(new Date(now.getFullYear(), 11, 31)));
  };

  const loadAnalytics = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const s = startDate || undefined;
      const e = endDate || undefined;
      const [sumRes, trRes, catRes, subRes, merRes, cmpRes] = await Promise.all([
        analyticsApi.summary(s, e),
        analyticsApi.trends(granularity, s, e),
        analyticsApi.categories(breakdownType, s, e),
        analyticsApi.subcategories(breakdownType, s, e, 12),
        analyticsApi.merchants(breakdownType, s, e, 8),
        analyticsApi.comparison(),
      ]);
      setSummary(sumRes);
      setTrends(trRes);
      setCategories(catRes);
      setSubcategories(subRes);
      setMerchants(merRes);
      setComparison(cmpRes);
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to load analytics.'));
    } finally {
      setLoading(false);
    }
  }, [startDate, endDate, granularity, breakdownType]);

  useEffect(() => {
    loadAnalytics();
  }, [loadAnalytics, refreshKey]);

  const trendData = (trends?.points ?? []).map((p) => ({
    label: p.label,
    Income: Number(p.income),
    Expenses: Number(p.expenses),
    Net: Number(p.net_cash_flow),
  }));

  const categoryData = (categories?.categories ?? []).map((c) => ({
    name: c.category,
    Total: Number(c.total),
    percentage: c.percentage,
    count: c.transaction_count,
  }));

  const merchantData = (merchants?.merchants ?? []).map((m) => ({
    name: m.merchant,
    Total: Number(m.total),
    percentage: m.percentage,
    count: m.transaction_count,
  }));

  const expDiffNum = comparison ? Number(comparison.expense_difference) : 0;

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Analytics</h1>
          <p className="page-subtitle">
            Trends, category & subcategory breakdowns, top merchants, refunds, and period comparisons.
          </p>
        </div>

        <div className="page-actions">
          <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => applyPreset('all')}>
              All time
            </button>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => applyPreset('this_month')}>
              This month
            </button>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => applyPreset('last_month')}>
              Last month
            </button>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => applyPreset('last_7')}>
              Last 7 days
            </button>
            <label htmlFor="ana-start" className="sr-only">Start date</label>
            <input
              id="ana-start"
              type="date"
              className="input"
              style={{ width: 'auto' }}
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
            />
            <span style={{ color: 'var(--text-secondary)', fontSize: 12.5 }}>to</span>
            <label htmlFor="ana-end" className="sr-only">End date</label>
            <input
              id="ana-end"
              type="date"
              className="input"
              style={{ width: 'auto' }}
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
            />
          </div>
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
            <span>Calculating analytics from your database records...</span>
          </div>
        </div>
      ) : summary && summary.transaction_count === 0 ? (
        <div className="card">
          <EmptyState
            icon={<BarChart3 size={20} />}
            title="No data for selected period"
            description="Record transactions or widen the date filter to view spending trends and comparisons."
          />
        </div>
      ) : (
        <>
          <section className="stats-grid" aria-label="Analytics highlights">
            <StatCard
              label="Avg monthly spending"
              value={formatCurrency(summary?.average_monthly_spending, currency)}
              meta={`Avg txn: ${formatCurrency(summary?.average_transaction_amount, currency)}`}
            />
            <StatCard
              label="Top category"
              value={summary?.top_spending_category || '—'}
              meta={
                summary?.top_spending_category_amount
                  ? formatCurrency(summary.top_spending_category_amount, currency)
                  : 'No expenses recorded'
              }
            />
            <StatCard
              label="Top merchant"
              value={summary?.top_merchant || '—'}
              meta={
                summary?.top_merchant_amount
                  ? formatCurrency(summary.top_merchant_amount, currency)
                  : 'No merchant data'
              }
            />
            <StatCard
              label="Refunds & reversals"
              value={formatCurrency(summary?.refund_total, currency)}
              tone="positive"
              meta={`${summary?.refund_count ?? 0} refund(s) · Net spend: ${formatCurrency(summary?.net_spending_after_refunds, currency)}`}
            />
          </section>

          {comparison ? (
            <section className="card">
              <div className="card-header">
                <div>
                  <h2 className="card-title">Month-over-month comparison</h2>
                  <p className="card-subtitle">
                    {comparison.period_1.label} vs {comparison.period_2.label}
                  </p>
                </div>
                <span className={`badge ${expDiffNum > 0 ? 'badge-warning' : 'badge-positive'}`}>
                  {expDiffNum === 0
                    ? 'No spending change'
                    : `${expDiffNum > 0 ? '+' : '-'}${formatCurrency(Math.abs(expDiffNum), currency)}${
                        comparison.expense_percent_change !== null
                          ? ` (${Math.abs(comparison.expense_percent_change).toFixed(1)}%)`
                          : ''
                      }`}
                </span>
              </div>
              <div className="table-wrapper" tabIndex={0} role="region" aria-label="Month over month comparison">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Period</th>
                      <th className="num">Expenses</th>
                      <th className="num">Income</th>
                      <th className="num">Refunds</th>
                      <th className="num">Net cash flow</th>
                      <th className="num">Transactions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {[comparison.period_1, comparison.period_2].map((p) => (
                      <tr key={p.label}>
                        <td style={{ fontWeight: 500 }}>{p.label}</td>
                        <td className="num">{formatCurrency(p.expenses, currency)}</td>
                        <td className="num amount-income">{formatCurrency(p.income, currency)}</td>
                        <td className="num">{formatCurrency(p.refunds, currency)}</td>
                        <td className="num" style={{ fontWeight: 600 }}>{formatCurrency(p.net_cash_flow, currency)}</td>
                        <td className="num">{p.transaction_count}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          ) : null}

          <section className="two-col-grid">
            <div className="card">
              <div className="card-header">
                <div>
                  <h2 className="card-title">Income versus expenses</h2>
                  <p className="card-subtitle">Grouped by {granularity} period</p>
                </div>
                <div className="segmented" role="tablist" aria-label="Trend granularity">
                  {(['daily', 'weekly', 'monthly'] as const).map((g) => (
                    <button
                      key={g}
                      type="button"
                      role="tab"
                      aria-selected={granularity === g}
                      className={`segmented-btn ${granularity === g ? 'active' : ''}`}
                      onClick={() => setGranularity(g)}
                    >
                      {g.charAt(0).toUpperCase() + g.slice(1)}
                    </button>
                  ))}
                </div>
              </div>
              <div className="card-body" style={{ height: 300 }}>
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={trendData} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E4E8ED" vertical={false} />
                    <XAxis dataKey="label" tick={{ fill: '#687385', fontSize: 12 }} axisLine={{ stroke: '#E4E8ED' }} tickLine={false} />
                    <YAxis tick={{ fill: '#687385', fontSize: 12 }} axisLine={false} tickLine={false} width={66} />
                    <Tooltip
                      formatter={(val: number) => formatCurrency(val, currency)}
                      contentStyle={{ backgroundColor: '#FFFFFF', borderColor: '#E4E8ED', borderRadius: 8, fontSize: 12.5 }}
                    />
                    <Bar dataKey="Income" fill="#38866A" radius={[4, 4, 0, 0]} maxBarSize={32} />
                    <Bar dataKey="Expenses" fill="#526B82" radius={[4, 4, 0, 0]} maxBarSize={32} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="card">
              <div className="card-header">
                <div>
                  <h2 className="card-title">Spending & cash flow trend</h2>
                  <p className="card-subtitle">
                    Highest: {summary?.highest_expense_amount ? formatCurrency(summary.highest_expense_amount, currency) : '—'}
                    {summary?.lowest_expense_amount ? ` · Lowest: ${formatCurrency(summary.lowest_expense_amount, currency)}` : ''}
                  </p>
                </div>
              </div>
              <div className="card-body" style={{ height: 300 }}>
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={trendData} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E4E8ED" vertical={false} />
                    <XAxis dataKey="label" tick={{ fill: '#687385', fontSize: 12 }} axisLine={{ stroke: '#E4E8ED' }} tickLine={false} />
                    <YAxis tick={{ fill: '#687385', fontSize: 12 }} axisLine={false} tickLine={false} width={66} />
                    <Tooltip
                      formatter={(val: number) => formatCurrency(val, currency)}
                      contentStyle={{ backgroundColor: '#FFFFFF', borderColor: '#E4E8ED', borderRadius: 8, fontSize: 12.5 }}
                    />
                    <Line type="monotone" dataKey="Expenses" stroke="#526B82" strokeWidth={2} dot={{ r: 3 }} />
                    <Line type="monotone" dataKey="Net" stroke="#38866A" strokeWidth={2} dot={{ r: 3 }} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>
          </section>

          <section className="card">
            <div className="card-header">
              <div>
                <h2 className="card-title">Category breakdown</h2>
                <p className="card-subtitle">
                  Total {breakdownType === 'expense' ? 'expenses' : 'income'}:{' '}
                  {formatCurrency(categories?.total, currency)}
                </p>
              </div>
              <div className="segmented" role="tablist" aria-label="Breakdown type">
                <button
                  type="button"
                  role="tab"
                  aria-selected={breakdownType === 'expense'}
                  className={`segmented-btn ${breakdownType === 'expense' ? 'active' : ''}`}
                  onClick={() => setBreakdownType('expense')}
                >
                  Expenses
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={breakdownType === 'income'}
                  className={`segmented-btn ${breakdownType === 'income' ? 'active' : ''}`}
                  onClick={() => setBreakdownType('income')}
                >
                  Income
                </button>
              </div>
            </div>
            <div className="card-body" style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
              {categoryData.length === 0 ? (
                <div className="loading-state">No {breakdownType} records found for this period.</div>
              ) : (
                <>
                  <div style={{ height: Math.max(200, categoryData.length * 36) }}>
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={categoryData} layout="vertical" margin={{ top: 4, right: 24, left: 20, bottom: 4 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#E4E8ED" horizontal={false} />
                        <XAxis type="number" tick={{ fill: '#687385', fontSize: 12 }} axisLine={{ stroke: '#E4E8ED' }} tickLine={false} />
                        <YAxis type="category" dataKey="name" tick={{ fill: '#202936', fontSize: 12 }} axisLine={false} tickLine={false} width={140} />
                        <Tooltip
                          formatter={(val: number) => formatCurrency(val, currency)}
                          contentStyle={{ backgroundColor: '#FFFFFF', borderColor: '#E4E8ED', borderRadius: 8, fontSize: 12.5 }}
                        />
                        <Bar dataKey="Total" fill={breakdownType === 'income' ? '#38866A' : '#526B82'} radius={[0, 4, 4, 0]} maxBarSize={24} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>

                  <div className="table-wrapper" tabIndex={0} role="region" aria-label="Category totals table">
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>Category</th>
                          <th className="num">Transactions</th>
                          <th className="num">Share</th>
                          <th className="num">Total</th>
                        </tr>
                      </thead>
                      <tbody>
                        {categoryData.map((row) => (
                          <tr key={row.name}>
                            <td style={{ fontWeight: 500 }}>
                              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                                <CategoryIcon category={row.name} size={13} />
                                {row.name}
                              </span>
                            </td>
                            <td className="num">{row.count}</td>
                            <td className="num">{row.percentage}%</td>
                            <td className="num" style={{ fontWeight: 600 }}>{formatCurrency(row.Total, currency)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </>
              )}
            </div>
          </section>

          <section className="two-col-grid">
            <div className="card">
              <div className="card-header">
                <div>
                  <h2 className="card-title">Subcategory breakdown</h2>
                  <p className="card-subtitle">Detailed classification totals</p>
                </div>
              </div>
              <div className="table-wrapper" tabIndex={0} role="region" aria-label="Subcategory breakdown">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Subcategory</th>
                      <th>Category</th>
                      <th className="num">Total</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(subcategories?.subcategories ?? []).length === 0 ? (
                      <tr>
                        <td colSpan={3} style={{ textAlign: 'center', color: 'var(--text-secondary)' }}>
                          No subcategory data yet.
                        </td>
                      </tr>
                    ) : (
                      (subcategories?.subcategories ?? []).map((s) => (
                        <tr key={`${s.category}-${s.subcategory}`}>
                          <td style={{ fontWeight: 500 }}>{s.subcategory}</td>
                          <td style={{ color: 'var(--text-secondary)', fontSize: 12.5 }}>{s.category}</td>
                          <td className="num" style={{ fontWeight: 600 }}>
                            {formatCurrency(s.total, currency)}{' '}
                            <span style={{ color: 'var(--text-secondary)', fontWeight: 400 }}>({s.percentage}%)</span>
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="card">
              <div className="card-header">
                <div>
                  <h2 className="card-title">Top merchants</h2>
                  <p className="card-subtitle">
                    {summary?.highest_expense_date
                      ? `Latest peak: ${formatShortDate(summary.highest_expense_date)}`
                      : 'Grouped by normalized merchant'}
                  </p>
                </div>
              </div>
              <div className="table-wrapper" tabIndex={0} role="region" aria-label="Top merchants">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Merchant</th>
                      <th className="num">Txns</th>
                      <th className="num">Total</th>
                    </tr>
                  </thead>
                  <tbody>
                    {merchantData.length === 0 ? (
                      <tr>
                        <td colSpan={3} style={{ textAlign: 'center', color: 'var(--text-secondary)' }}>
                          No merchant data yet.
                        </td>
                      </tr>
                    ) : (
                      merchantData.map((m) => (
                        <tr key={m.name}>
                          <td style={{ fontWeight: 500 }}>{m.name}</td>
                          <td className="num">{m.count}</td>
                          <td className="num" style={{ fontWeight: 600 }}>
                            {formatCurrency(m.Total, currency)}{' '}
                            <span style={{ color: 'var(--text-secondary)', fontWeight: 400 }}>({m.percentage}%)</span>
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          </section>
        </>
      )}
    </>
  );
}
