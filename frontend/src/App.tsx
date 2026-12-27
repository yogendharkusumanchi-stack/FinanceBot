import { useCallback, useEffect, useState } from 'react';
import { Layout } from './components/Layout';
import { TransactionModal } from './components/TransactionModal';
import { AuthProvider, useAuth } from './hooks/useAuth';
import { AnalyticsPage } from './pages/AnalyticsPage';
import { AssistantPage } from './pages/AssistantPage';
import { AuthPage } from './pages/AuthPage';
import { BudgetsPage } from './pages/BudgetsPage';
import { CategoriesPage } from './pages/CategoriesPage';
import { DashboardPage } from './pages/DashboardPage';
import { ExportsPage } from './pages/ExportsPage';
import { ImportPage } from './pages/ImportPage';
import { NotificationsPage } from './pages/NotificationsPage';
import { RecurringPage } from './pages/RecurringPage';
import { SettingsPage } from './pages/SettingsPage';
import { TransactionsPage } from './pages/TransactionsPage';
import { categoriesApi, notificationsApi, transactionsApi } from './services/api';
import type {
  CategoryListResponse,
  PageRoute,
  Transaction,
  TransactionPayload,
} from './types';

function AuthenticatedApp() {
  const { user, initializing } = useAuth();
  const [activePage, setActivePage] = useState<PageRoute>('dashboard');
  const [categories, setCategories] = useState<CategoryListResponse | null>(null);
  const [unreadCount, setUnreadCount] = useState(0);
  const [refreshKey, setRefreshKey] = useState(0);

  const [modalOpen, setModalOpen] = useState(false);
  const [editingTxn, setEditingTxn] = useState<Transaction | null>(null);

  useEffect(() => {
    if (initializing) return;
    if (!user) {
      setActivePage('dashboard');
      setModalOpen(false);
      setEditingTxn(null);
      setCategories(null);
      setUnreadCount(0);
      return;
    }
    categoriesApi
      .list()
      .then(setCategories)
      .catch(() => {
        // Fallback arrays inside TransactionModal / pages keep UI usable
      });
    notificationsApi
      .list(true, false)
      .then((res) => setUnreadCount(res.unread_count))
      .catch(() => {});
  }, [user, initializing, refreshKey]);

  const bumpRefresh = useCallback(() => {
    setRefreshKey((k) => k + 1);
  }, []);

  const handleOpenAdd = () => {
    setEditingTxn(null);
    setModalOpen(true);
  };

  const handleOpenEdit = (txn: Transaction) => {
    setEditingTxn(txn);
    setModalOpen(true);
  };

  const handleSaveTransaction = async (
    payload: TransactionPayload,
    editingId: number | null
  ) => {
    if (editingId !== null) {
      await transactionsApi.update(editingId, payload);
    } else {
      await transactionsApi.create(payload);
    }
    bumpRefresh();
  };

  if (initializing) {
    return (
      <div className="auth-page">
        <div className="loading-state">
          <span className="spinner" aria-hidden="true" />
          <span>Loading your workspace...</span>
        </div>
      </div>
    );
  }

  if (!user) {
    return <AuthPage />;
  }

  return (
    <Layout activePage={activePage} unreadNotifications={unreadCount} onNavigate={setActivePage}>
      {activePage === 'dashboard' ? (
        <DashboardPage
          refreshKey={refreshKey}
          onAddTransaction={handleOpenAdd}
          onNavigate={setActivePage}
        />
      ) : null}

      {activePage === 'transactions' ? (
        <TransactionsPage
          categories={categories}
          refreshKey={refreshKey}
          onAddTransaction={handleOpenAdd}
          onEditTransaction={handleOpenEdit}
          onDataChanged={bumpRefresh}
        />
      ) : null}

      {activePage === 'budgets' ? (
        <BudgetsPage
          categories={categories}
          refreshKey={refreshKey}
          onDataChanged={bumpRefresh}
        />
      ) : null}

      {activePage === 'recurring' ? (
        <RecurringPage refreshKey={refreshKey} onDataChanged={bumpRefresh} />
      ) : null}

      {activePage === 'import' ? <ImportPage onDataChanged={bumpRefresh} /> : null}

      {activePage === 'categories' ? (
        <CategoriesPage
          categories={categories}
          refreshKey={refreshKey}
          onDataChanged={bumpRefresh}
        />
      ) : null}

      {activePage === 'analytics' ? <AnalyticsPage refreshKey={refreshKey} /> : null}

      {activePage === 'assistant' ? <AssistantPage /> : null}

      {activePage === 'notifications' ? (
        <NotificationsPage refreshKey={refreshKey} onUnreadChanged={setUnreadCount} />
      ) : null}

      {activePage === 'exports' ? <ExportsPage categories={categories} /> : null}

      {activePage === 'settings' ? <SettingsPage /> : null}

      <TransactionModal
        open={modalOpen}
        editingTransaction={editingTxn}
        categories={categories}
        onClose={() => setModalOpen(false)}
        onSave={handleSaveTransaction}
      />
    </Layout>
  );
}

export function App() {
  return (
    <AuthProvider>
      <AuthenticatedApp />
    </AuthProvider>
  );
}

export default App;
