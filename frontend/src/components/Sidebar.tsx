import {
  ArrowLeftRight,
  BarChart3,
  Bell,
  Download,
  LayoutDashboard,
  LogOut,
  MessageSquareText,
  PiggyBank,
  Repeat,
  Settings,
  Tags,
  Upload,
  Wallet,
} from 'lucide-react';
import { useAuth } from '../hooks/useAuth';
import type { PageRoute } from '../types';

interface SidebarProps {
  activePage: PageRoute;
  unreadNotifications?: number;
  onNavigate: (page: PageRoute) => void;
  mobileOpen: boolean;
  onCloseMobile: () => void;
}

const NAV_ITEMS: Array<{ id: PageRoute; label: string; icon: typeof LayoutDashboard }> = [
  { id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { id: 'transactions', label: 'Transactions', icon: ArrowLeftRight },
  { id: 'budgets', label: 'Budgets', icon: PiggyBank },
  { id: 'recurring', label: 'Recurring', icon: Repeat },
  { id: 'import', label: 'CSV Import', icon: Upload },
  { id: 'categories', label: 'Categories & Rules', icon: Tags },
  { id: 'analytics', label: 'Analytics', icon: BarChart3 },
  { id: 'assistant', label: 'Finance Assistant', icon: MessageSquareText },
  { id: 'notifications', label: 'Notifications', icon: Bell },
  { id: 'exports', label: 'Exports', icon: Download },
  { id: 'settings', label: 'Settings', icon: Settings },
];

export function Sidebar({
  activePage,
  unreadNotifications = 0,
  onNavigate,
  mobileOpen,
  onCloseMobile,
}: SidebarProps) {
  const { user, logout } = useAuth();

  return (
    <>
      {mobileOpen ? (
        <div className="mobile-backdrop" onClick={onCloseMobile} aria-hidden="true" />
      ) : null}
      <aside className={`sidebar ${mobileOpen ? 'open' : ''}`} aria-label="Main navigation">
        <div className="sidebar-brand">
          <div className="brand-mark" aria-hidden="true">
            <Wallet size={17} />
          </div>
          <div>
            <div className="brand-title">LedgerLens</div>
            <div className="brand-subtitle">Personal Finance</div>
          </div>
        </div>

        <nav className="sidebar-nav">
          {NAV_ITEMS.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              type="button"
              className={`nav-item ${activePage === id ? 'active' : ''}`}
              aria-current={activePage === id ? 'page' : undefined}
              onClick={() => {
                onNavigate(id);
                onCloseMobile();
              }}
            >
              <Icon size={17} aria-hidden="true" />
              <span style={{ flex: 1 }}>{label}</span>
              {id === 'notifications' && unreadNotifications > 0 ? (
                <span className="badge badge-warning" style={{ fontSize: 10.5, padding: '1px 6px' }}>
                  {unreadNotifications}
                </span>
              ) : null}
            </button>
          ))}
        </nav>

        <div className="sidebar-footer">
          <div className="sidebar-user">
            <span className="sidebar-user-name">{user?.full_name || 'Account'}</span>
            <span className="sidebar-user-email">{user?.email}</span>
          </div>
          <button type="button" className="btn btn-secondary btn-sm" onClick={logout}>
            <LogOut size={14} aria-hidden="true" />
            Sign out
          </button>
        </div>
      </aside>
    </>
  );
}
