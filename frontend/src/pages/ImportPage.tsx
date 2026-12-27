import { useRef, useState } from 'react';
import type { ChangeEvent, DragEvent } from 'react';
import { AlertCircle, CheckCircle2, FileSpreadsheet, Upload } from 'lucide-react';
import { extractErrorMessage, transactionsApi } from '../services/api';
import type { CSVImportSummary } from '../types';

interface ImportPageProps {
  onDataChanged: () => void;
}

const SAMPLE_CSV = `date,description,amount,type,merchant,notes
2026-12-01,SALARY CREDIT FROM EMPLOYER,85000,income,Employer,December payroll
2026-12-03,UPI-SWIGGY-ORDER-49283,640,expense,Swiggy,Dinner order
2026-12-05,UPI-UBER-TRIP-78219,320,expense,Uber,Airport cab
2026-12-08,ELECTRICITY BOARD MONTHLY BILL,1850,expense,Electricity Board,Home power bill
2026-12-10,NETFLIX MONTHLY STREAMING PLAN,649,expense,Netflix,Subscription
2026-12-12,APOLLO PHARMACY MEDICINES 5501,510,expense,Apollo Pharmacy,Medicines
`;

export function ImportPage({ onDataChanged }: ImportPageProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [summary, setSummary] = useState<CSVImportSummary | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleFile = (file: File | null) => {
    setSummary(null);
    setError(null);
    if (!file) {
      setSelectedFile(null);
      return;
    }
    if (!file.name.toLowerCase().endsWith('.csv')) {
      setError('Please select a valid .csv file.');
      return;
    }
    setSelectedFile(file);
  };

  const handleDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragActive(false);
    const file = e.dataTransfer.files?.[0] ?? null;
    handleFile(file);
  };

  const handleUpload = async () => {
    if (!selectedFile) return;
    setUploading(true);
    setError(null);
    setSummary(null);
    try {
      const result = await transactionsApi.importCsv(selectedFile);
      setSummary(result);
      if (result.imported_count > 0) {
        onDataChanged();
      }
    } catch (err) {
      setError(extractErrorMessage(err, 'CSV import failed.'));
    } finally {
      setUploading(false);
    }
  };

  const handleDownloadSample = () => {
    const blob = new Blob([SAMPLE_CSV], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = 'sample_transactions.csv';
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  };

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">CSV Import</h1>
          <p className="page-subtitle">
            Upload transaction statements to validate, deduplicate, and auto-categorize records.
          </p>
        </div>
        <button type="button" className="btn btn-secondary" onClick={handleDownloadSample}>
          <FileSpreadsheet size={15} />
          Download sample CSV
        </button>
      </div>

      <div className="two-col-grid" style={{ alignItems: 'start' }}>
        <div className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Upload statement</h2>
              <p className="card-subtitle">Max 5 MB · Up to 10,000 rows per file</p>
            </div>
          </div>
          <div className="card-body" style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            <div
              className={`dropzone ${dragActive ? 'active' : ''}`}
              role="button"
              tabIndex={0}
              aria-label="Select a CSV file to upload"
              onClick={() => inputRef.current?.click()}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') {
                  e.preventDefault();
                  inputRef.current?.click();
                }
              }}
              onDragOver={(e) => {
                e.preventDefault();
                setDragActive(true);
              }}
              onDragLeave={() => setDragActive(false)}
              onDrop={handleDrop}
            >
              <Upload size={22} color="var(--accent)" aria-hidden="true" />
              <div style={{ fontWeight: 500 }}>
                {selectedFile ? selectedFile.name : 'Click to choose a CSV file or drag it here'}
              </div>
              <div style={{ fontSize: 12.5, color: 'var(--text-secondary)' }}>
                {selectedFile
                  ? `${(selectedFile.size / 1024).toFixed(1)} KB selected`
                  : 'Duplicate rows already stored in your account are automatically skipped.'}
              </div>
              <input
                ref={inputRef}
                type="file"
                accept=".csv,text/csv"
                className="sr-only"
                onChange={(e: ChangeEvent<HTMLInputElement>) =>
                  handleFile(e.target.files?.[0] ?? null)
                }
              />
            </div>

            {error ? (
              <div className="alert alert-error" role="alert">
                <AlertCircle size={16} />
                <span>{error}</span>
              </div>
            ) : null}

            <div style={{ display: 'flex', gap: 10, justifyContent: 'flex-end' }}>
              {selectedFile ? (
                <button
                  type="button"
                  className="btn btn-secondary"
                  disabled={uploading}
                  onClick={() => {
                    setSelectedFile(null);
                    setSummary(null);
                    if (inputRef.current) inputRef.current.value = '';
                  }}
                >
                  Clear
                </button>
              ) : null}
              <button
                type="button"
                className="btn btn-primary"
                disabled={!selectedFile || uploading}
                onClick={handleUpload}
              >
                <Upload size={15} />
                {uploading ? 'Importing...' : 'Import transactions'}
              </button>
            </div>
          </div>
        </div>

        <div className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Expected CSV format</h2>
              <p className="card-subtitle">Common bank column aliases are normalized automatically</p>
            </div>
          </div>
          <div className="card-body" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            <div style={{ fontSize: 13, color: 'var(--text-secondary)' }}>
              Canonical header row:
            </div>
            <pre
              style={{
                background: 'var(--surface-subtle)',
                border: '1px solid var(--border)',
                borderRadius: 6,
                padding: '10px 12px',
                fontSize: 12,
                overflowX: 'auto',
                margin: 0,
              }}
            >
              date,description,amount,type,merchant,category,notes
            </pre>
            <ul style={{ margin: 0, paddingLeft: 18, fontSize: 13, color: 'var(--text-secondary)', display: 'flex', flexDirection: 'column', gap: 5 }}>
              <li>Required columns: <strong>date</strong>, <strong>description</strong>, and either <strong>amount</strong> or <strong>debit / credit</strong>.</li>
              <li>Accepted dates: YYYY-MM-DD, DD/MM/YYYY, DD-MM-YYYY, or DD Mon YYYY.</li>
              <li>If <strong>category</strong> is omitted or blank, the NLP/ML categorizer assigns one automatically.</li>
              <li>Uncertain predictions are flagged as <strong>Needs Review</strong> for manual correction.</li>
            </ul>
          </div>
        </div>
      </div>

      {summary ? (
        <div className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Import summary — {summary.filename}</h2>
              <p className="card-subtitle">{summary.message}</p>
            </div>
          </div>
          <div className="card-body" style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            <div className="stats-grid">
              <div className="stat-card">
                <span className="stat-label">Total rows</span>
                <span className="stat-value">{summary.total_rows}</span>
              </div>
              <div className="stat-card">
                <span className="stat-label">Imported</span>
                <span className="stat-value positive">{summary.imported_count}</span>
              </div>
              <div className="stat-card">
                <span className="stat-label">Duplicates skipped</span>
                <span className="stat-value">{summary.duplicate_count}</span>
              </div>
              <div className="stat-card">
                <span className="stat-label">Failed / Needs review</span>
                <span className="stat-value" style={{ color: summary.failed_count > 0 ? 'var(--negative)' : 'var(--text-primary)' }}>
                  {summary.failed_count} / {summary.needs_review_count}
                </span>
              </div>
            </div>

            {summary.duplicate_count > 0 ? (
              <div className="alert alert-warning">
                <AlertCircle size={16} />
                <span>
                  {summary.duplicate_count} duplicate record{summary.duplicate_count === 1 ? ' was' : 's were'} detected and skipped to prevent double counting.
                </span>
              </div>
            ) : null}

            {summary.imported_count > 0 && summary.failed_count === 0 ? (
              <div className="alert alert-success">
                <CheckCircle2 size={16} />
                <span>All valid transactions were imported and categorized successfully.</span>
              </div>
            ) : null}

            {summary.errors.length > 0 ? (
              <div className="table-wrapper" tabIndex={0} role="region" aria-label="Import validation errors">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Row</th>
                      <th>Reason</th>
                      <th>Raw value</th>
                    </tr>
                  </thead>
                  <tbody>
                    {summary.errors.map((errItem, idx) => (
                      <tr key={idx}>
                        <td className="tabular-nums">#{errItem.row_number}</td>
                        <td>{errItem.reason}</td>
                        <td style={{ color: 'var(--text-secondary)', fontFamily: 'monospace', fontSize: 12 }}>
                          {errItem.raw_value || '—'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : null}
          </div>
        </div>
      ) : null}
    </>
  );
}
