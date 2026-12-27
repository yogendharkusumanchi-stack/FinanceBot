import { useCallback, useEffect, useState } from 'react';
import { AlertCircle, Bell, CheckCheck, CheckCircle2 } from 'lucide-react';
import { EmptyState } from '../components/EmptyState';
import { extractErrorMessage, notificationsApi } from '../services/api';
import type { NotificationItem } from '../types';

interface NotificationsPageProps {
  refreshKey: number;
  onUnreadChanged: (count: number) => void;
}

export function NotificationsPage({ refreshKey, onUnreadChanged }: NotificationsPageProps) {
  const [items, setItems] = useState<NotificationItem[]>([]);
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await notificationsApi.list(unreadOnly, true);
      setItems(res.items);
      onUnreadChanged(res.unread_count);
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to load notifications.'));
    } finally {
      setLoading(false);
    }
  }, [unreadOnly, onUnreadChanged]);

  useEffect(() => {
    loadData();
  }, [loadData, refreshKey]);

  const handleMarkRead = async (id: number) => {
    try {
      await notificationsApi.markRead(id);
      loadData();
    } catch (err) {
      setError(extractErrorMessage(err, 'Could not mark notification as read.'));
    }
  };

  const handleMarkAllRead = async () => {
    try {
      await notificationsApi.markAllRead();
      loadData();
    } catch (err) {
      setError(extractErrorMessage(err, 'Could not mark all notifications as read.'));
    }
  };

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Notifications</h1>
          <p className="page-subtitle">
            Budget threshold alerts and upcoming recurring payment reminders.
          </p>
        </div>
        <div className="page-actions">
          <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 13, color: 'var(--text-secondary)', cursor: 'pointer' }}>
            <input
              type="checkbox"
              checked={unreadOnly}
              onChange={(e) => setUnreadOnly(e.target.checked)}
            />
            Unread only
          </label>
          <button type="button" className="btn btn-secondary btn-sm" onClick={handleMarkAllRead}>
            <CheckCheck size={14} />
            Mark all read
          </button>
        </div>
      </div>

      {error ? (
        <div className="alert alert-error" role="alert">
          <AlertCircle size={16} />
          <span>{error}</span>
        </div>
      ) : null}

      <div className="card">
        {loading ? (
          <div className="loading-state">
            <span className="spinner" aria-hidden="true" />
            <span>Loading alerts...</span>
          </div>
        ) : items.length === 0 ? (
          <EmptyState
            icon={<Bell size={20} />}
            title={unreadOnly ? 'No unread notifications' : 'No alerts yet'}
            description="When a budget reaches 50%, 75%, 90%, or 100%, or a recurring payment is due soon, alerts appear here once per threshold."
          />
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column' }}>
            {items.map((n, idx) => (
              <div
                key={n.id}
                style={{
                  padding: '15px 20px',
                  borderBottom: idx < items.length - 1 ? '1px solid var(--border)' : 'none',
                  background: n.is_read ? 'transparent' : 'var(--accent-soft)',
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'flex-start',
                  gap: 14,
                  flexWrap: 'wrap',
                }}
              >
                <div style={{ display: 'flex', flexDirection: 'column', gap: 4, flex: 1 }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    <span
                      className={`badge ${
                        n.severity === 'danger'
                          ? 'badge-negative'
                          : n.severity === 'warning'
                            ? 'badge-warning'
                            : 'badge-accent'
                      }`}
                    >
                      {n.type === 'budget_alert' ? 'Budget alert' : 'Recurring reminder'}
                    </span>
                    <strong style={{ fontSize: 14 }}>{n.title}</strong>
                  </div>
                  <p style={{ fontSize: 13, color: 'var(--text-secondary)' }}>{n.message}</p>
                  <span style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>
                    {new Date(n.created_at).toLocaleString('en-IN')}
                    {n.category ? ` · ${n.category}` : ''}
                  </span>
                </div>

                {!n.is_read ? (
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => handleMarkRead(n.id)}
                  >
                    <CheckCircle2 size={13} />
                    Mark read
                  </button>
                ) : (
                  <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>Read</span>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    </>
  );
}
