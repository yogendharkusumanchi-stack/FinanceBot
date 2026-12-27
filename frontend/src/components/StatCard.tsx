import type { ReactNode } from 'react';

interface StatCardProps {
  label: string;
  value: string;
  meta?: string;
  icon?: ReactNode;
  tone?: 'default' | 'positive' | 'negative';
}

export function StatCard({ label, value, meta, icon, tone = 'default' }: StatCardProps) {
  return (
    <div className="stat-card">
      <div className="stat-card-top">
        <span className="stat-label">{label}</span>
        {icon ? (
          <span className="stat-icon" aria-hidden="true">
            {icon}
          </span>
        ) : null}
      </div>
      <div className={`stat-value ${tone !== 'default' ? tone : ''}`}>{value}</div>
      {meta ? <span className="stat-meta">{meta}</span> : null}
    </div>
  );
}
