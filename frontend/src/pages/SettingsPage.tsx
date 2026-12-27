import { useState } from 'react';
import type { FormEvent } from 'react';
import { AlertCircle, CheckCircle2, LogOut } from 'lucide-react';
import { useAuth } from '../hooks/useAuth';
import { authApi, extractErrorMessage, formatShortDate } from '../services/api';

export function SettingsPage() {
  const { user, logout, updateUser } = useAuth();

  const [fullName, setFullName] = useState(user?.full_name || '');
  const [currency, setCurrency] = useState(user?.preferred_currency || 'INR');
  const [timezone, setTimezone] = useState(user?.preferred_timezone || 'Asia/Kolkata');
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleSave = async (e: FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setNotice(null);
    setError(null);
    try {
      const updated = await authApi.updatePreferences({
        full_name: fullName.trim() || null,
        preferred_currency: currency,
        preferred_timezone: timezone,
      });
      updateUser(updated);
      setNotice('Preferences updated successfully.');
    } catch (err) {
      setError(extractErrorMessage(err, 'Could not update preferences.'));
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Settings</h1>
          <p className="page-subtitle">Manage your account profile and display preferences.</p>
        </div>
      </div>

      <div className="two-col-grid" style={{ alignItems: 'start' }}>
        <div className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Preferences</h2>
              <p className="card-subtitle">Applied to display formatting and assistant date queries</p>
            </div>
          </div>
          <div className="card-body">
            {notice ? (
              <div className="alert alert-success" role="status" style={{ marginBottom: 14 }}>
                <CheckCircle2 size={16} />
                <span>{notice}</span>
              </div>
            ) : null}
            {error ? (
              <div className="alert alert-error" role="alert" style={{ marginBottom: 14 }}>
                <AlertCircle size={16} />
                <span>{error}</span>
              </div>
            ) : null}

            <form onSubmit={handleSave} style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
              <div className="form-field">
                <label className="form-label" htmlFor="set-name">
                  Full name
                </label>
                <input
                  id="set-name"
                  name="full_name"
                  type="text"
                  className="input"
                  maxLength={120}
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                />
              </div>

              <div className="form-field">
                <label className="form-label" htmlFor="set-currency">
                  Display currency
                </label>
                <select
                  id="set-currency"
                  name="preferred_currency"
                  className="select"
                  value={currency}
                  onChange={(e) => setCurrency(e.target.value)}
                >
                  <option value="INR">INR (₹)</option>
                  <option value="USD">USD ($)</option>
                  <option value="EUR">EUR (€)</option>
                  <option value="GBP">GBP (£)</option>
                </select>
              </div>

              <div className="form-field">
                <label className="form-label" htmlFor="set-timezone">
                  Timezone
                </label>
                <select
                  id="set-timezone"
                  name="preferred_timezone"
                  className="select"
                  value={timezone}
                  onChange={(e) => setTimezone(e.target.value)}
                >
                  <option value="Asia/Kolkata">Asia/Kolkata (IST)</option>
                  <option value="UTC">UTC</option>
                  <option value="America/New_York">America/New_York</option>
                  <option value="Europe/London">Europe/London</option>
                </select>
              </div>

              <div>
                <button type="submit" className="btn btn-primary" disabled={saving}>
                  {saving ? 'Saving...' : 'Save preferences'}
                </button>
              </div>
            </form>
          </div>
        </div>

        <div className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Account details</h2>
              <p className="card-subtitle">Authenticated session information</p>
            </div>
          </div>
          <div className="card-body" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13.5 }}>
              <span style={{ color: 'var(--text-secondary)' }}>Email</span>
              <span style={{ fontWeight: 500 }}>{user?.email}</span>
            </div>
            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13.5 }}>
              <span style={{ color: 'var(--text-secondary)' }}>Account created</span>
              <span style={{ fontWeight: 500 }}>
                {user?.created_at ? formatShortDate(user.created_at.slice(0, 10)) : '—'}
              </span>
            </div>
            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13.5 }}>
              <span style={{ color: 'var(--text-secondary)' }}>Data isolation</span>
              <span className="badge badge-positive">Private per account</span>
            </div>
            <hr style={{ border: 'none', borderTop: '1px solid var(--border)', margin: '4px 0' }} />
            <div>
              <button type="button" className="btn btn-secondary" onClick={logout}>
                <LogOut size={15} />
                Sign out of session
              </button>
            </div>
          </div>
        </div>
      </div>
    </>
  );
}
