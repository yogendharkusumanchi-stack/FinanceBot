import { useState } from 'react';
import type { ReactNode } from 'react';
import { Menu, Wallet } from 'lucide-react';
import { Sidebar } from './Sidebar';
import type { PageRoute } from '../types';

interface LayoutProps {
  activePage: PageRoute;
  unreadNotifications?: number;
  onNavigate: (page: PageRoute) => void;
  children: ReactNode;
}

export function Layout({ activePage, unreadNotifications = 0, onNavigate, children }: LayoutProps) {
  const [mobileOpen, setMobileOpen] = useState(false);

  return (
    <div className="app-shell">
      <Sidebar
        activePage={activePage}
        unreadNotifications={unreadNotifications}
        onNavigate={onNavigate}
        mobileOpen={mobileOpen}
        onCloseMobile={() => setMobileOpen(false)}
      />
      <div className="main-area">
        <header className="mobile-topbar">
          <div style={{ display: 'flex', alignItems: 'center', gap: 9 }}>
            <div className="brand-mark" aria-hidden="true" style={{ width: 26, height: 26 }}>
              <Wallet size={14} />
            </div>
            <span style={{ fontWeight: 600, fontSize: 15 }}>LedgerLens</span>
          </div>
          <button
            type="button"
            className="btn btn-ghost btn-icon"
            aria-label="Open navigation menu"
            aria-expanded={mobileOpen}
            onClick={() => setMobileOpen((prev) => !prev)}
          >
            <Menu size={20} />
          </button>
        </header>
        <main className="page-container">{children}</main>
      </div>
    </div>
  );
}
