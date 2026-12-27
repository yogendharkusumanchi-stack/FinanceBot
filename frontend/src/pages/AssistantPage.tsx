import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { Send } from 'lucide-react';
import { useAuth } from '../hooks/useAuth';
import { assistantApi, extractErrorMessage, formatCurrency } from '../services/api';

interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  text: string;
  timestamp: string;
  intent?: string;
  followUpUsed?: boolean;
  disclaimer?: string | null;
  data?: Record<string, unknown>;
  isError?: boolean;
}

const DEFAULT_SUGGESTIONS = [
  'How much did I spend this month?',
  'How much did I spend last month?',
  'How much did I spend on food?',
  'How much did I spend on groceries?',
  'How much did I spend on Swiggy?',
  'What are my top 5 spending categories?',
  'Which merchant received the most money?',
  'What was my highest expense?',
  'What is my average monthly spending?',
  'How much did I receive through refunds?',
  'Compare this month with last month.',
  'Show my expenses for the last 7 days.',
];

function nowTime(): string {
  return new Date().toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' });
}

function makeSessionId(): string {
  return `sess_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
}

function renderStructuredData(
  intent: string | undefined,
  data: Record<string, unknown> | undefined,
  currency: string
) {
  if (!intent || !data) return null;

  if (
    (intent === 'top_categories' || intent === 'top_category') &&
    Array.isArray(data.categories) &&
    data.categories.length > 1
  ) {
    const rows = data.categories as Array<{
      category: string;
      total: string;
      transaction_count: number;
      percentage: number;
    }>;
    return (
      <div style={{ marginTop: 10, borderTop: '1px solid var(--border)', paddingTop: 8 }}>
        <table className="data-table" style={{ fontSize: 12.5 }}>
          <thead>
            <tr>
              <th style={{ padding: '6px 8px' }}>Category</th>
              <th className="num" style={{ padding: '6px 8px' }}>Share</th>
              <th className="num" style={{ padding: '6px 8px' }}>Total</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.category}>
                <td style={{ padding: '6px 8px' }}>{r.category}</td>
                <td className="num" style={{ padding: '6px 8px' }}>{r.percentage}%</td>
                <td className="num" style={{ padding: '6px 8px', fontWeight: 600 }}>
                  {formatCurrency(r.total, currency)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }

  if (intent === 'top_merchants' && Array.isArray(data.merchants) && data.merchants.length > 0) {
    const rows = data.merchants as Array<{
      merchant: string;
      total: string;
      transaction_count: number;
      percentage: number;
    }>;
    return (
      <div style={{ marginTop: 10, borderTop: '1px solid var(--border)', paddingTop: 8 }}>
        <table className="data-table" style={{ fontSize: 12.5 }}>
          <thead>
            <tr>
              <th style={{ padding: '6px 8px' }}>Merchant</th>
              <th className="num" style={{ padding: '6px 8px' }}>Txns</th>
              <th className="num" style={{ padding: '6px 8px' }}>Total</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.merchant}>
                <td style={{ padding: '6px 8px' }}>{r.merchant}</td>
                <td className="num" style={{ padding: '6px 8px' }}>{r.transaction_count}</td>
                <td className="num" style={{ padding: '6px 8px', fontWeight: 600 }}>
                  {formatCurrency(r.total, currency)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }

  if (intent === 'compare_periods' && data.period_1 && data.period_2) {
    const p1 = data.period_1 as { label: string; income: string; expenses: string; net_cash_flow: string };
    const p2 = data.period_2 as { label: string; income: string; expenses: string; net_cash_flow: string };
    return (
      <div style={{ marginTop: 10, borderTop: '1px solid var(--border)', paddingTop: 8 }}>
        <table className="data-table" style={{ fontSize: 12.5 }}>
          <thead>
            <tr>
              <th style={{ padding: '6px 8px' }}>Period</th>
              <th className="num" style={{ padding: '6px 8px' }}>Expenses</th>
              <th className="num" style={{ padding: '6px 8px' }}>Income</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td style={{ padding: '6px 8px' }}>{p1.label}</td>
              <td className="num" style={{ padding: '6px 8px' }}>{formatCurrency(p1.expenses, currency)}</td>
              <td className="num" style={{ padding: '6px 8px' }}>{formatCurrency(p1.income, currency)}</td>
            </tr>
            <tr>
              <td style={{ padding: '6px 8px' }}>{p2.label}</td>
              <td className="num" style={{ padding: '6px 8px' }}>{formatCurrency(p2.expenses, currency)}</td>
              <td className="num" style={{ padding: '6px 8px' }}>{formatCurrency(p2.income, currency)}</td>
            </tr>
          </tbody>
        </table>
      </div>
    );
  }

  return null;
}

export function AssistantPage() {
  const { user } = useAuth();
  const currency = user?.preferred_currency || 'INR';
  const sessionIdRef = useRef<string>(makeSessionId());

  const [messages, setMessages] = useState<ChatMessage[]>([
    {
      id: 'welcome',
      role: 'assistant',
      timestamp: nowTime(),
      text:
        'Ask a natural-language question about your recorded finances — including categories, subcategories, merchants, refunds, comparisons, and follow-ups like "What about last month?". ' +
        'Every figure comes directly from parameterized queries on your database records.',
    },
  ]);
  const [suggestions, setSuggestions] = useState<string[]>(DEFAULT_SUGGESTIONS);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    assistantApi
      .suggestions()
      .then((list) => {
        if (Array.isArray(list) && list.length > 0) setSuggestions(list);
      })
      .catch(() => {
        // Keep built-in suggestion list
      });
  }, []);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, loading]);

  const sendQuestion = async (rawQuestion: string) => {
    const q = rawQuestion.trim();
    if (!q || loading) return;

    const userMsg: ChatMessage = {
      id: `u-${Date.now()}`,
      role: 'user',
      text: q,
      timestamp: nowTime(),
    };
    setMessages((prev) => [...prev, userMsg]);
    setInput('');
    setLoading(true);

    try {
      const res = await assistantApi.query(q, sessionIdRef.current);
      const botMsg: ChatMessage = {
        id: `a-${Date.now()}`,
        role: 'assistant',
        text: res.answer,
        timestamp: nowTime(),
        intent: res.intent,
        followUpUsed: res.follow_up_used,
        disclaimer: res.disclaimer,
        data: res.data,
      };
      setMessages((prev) => [...prev, botMsg]);
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        {
          id: `e-${Date.now()}`,
          role: 'assistant',
          timestamp: nowTime(),
          text: extractErrorMessage(err, 'Could not process your question right now.'),
          isError: true,
        },
      ]);
    } finally {
      setLoading(false);
    }
  };

  const handleClearChat = async () => {
    try {
      await assistantApi.clearContext(sessionIdRef.current);
    } catch {
      // Ignore network errors while resetting local view
    }
    sessionIdRef.current = makeSessionId();
    setMessages((prev) => prev.slice(0, 1));
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    sendQuestion(input);
  };

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Finance Assistant</h1>
          <p className="page-subtitle">
            Deterministic NLP assistant with conversational follow-up context ({user?.preferred_timezone || 'Asia/Kolkata'}).
          </p>
        </div>
      </div>

      <div className="chat-layout">
        <div className="card chat-panel">
          <div className="card-header">
            <div>
              <h2 className="card-title">Session conversation</h2>
              <p className="card-subtitle">Supports follow-ups like "How much on food?" and "What about last month?"</p>
            </div>
            {messages.length > 1 ? (
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={handleClearChat}
              >
                Clear conversation
              </button>
            ) : null}
          </div>

          <div className="chat-messages" aria-live="polite">
            {messages.map((msg) => (
              <div
                key={msg.id}
                className={`chat-bubble ${msg.role}`}
                style={
                  msg.isError
                    ? {
                        background: 'var(--negative-soft)',
                        borderColor: '#E8C7C7',
                        color: '#823131',
                      }
                    : undefined
                }
              >
                <div>{msg.text}</div>
                {msg.role === 'assistant' ? renderStructuredData(msg.intent, msg.data, currency) : null}
                {msg.disclaimer ? (
                  <div style={{ marginTop: 8, fontSize: 12, color: 'var(--text-secondary)', fontStyle: 'italic' }}>
                    {msg.disclaimer}
                  </div>
                ) : null}
                <div className="chat-meta" style={msg.role === 'user' ? { color: 'rgba(255,255,255,0.78)' } : undefined}>
                  <span>{msg.timestamp}</span>
                  {msg.intent && msg.role === 'assistant' ? (
                    <span>· {msg.intent.replace(/_/g, ' ')}</span>
                  ) : null}
                  {msg.followUpUsed ? (
                    <span className="badge badge-accent" style={{ fontSize: 10.5, padding: '1px 6px' }}>
                      Follow-up context
                    </span>
                  ) : null}
                </div>
              </div>
            ))}

            {loading ? (
              <div className="chat-bubble assistant" style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                <span className="spinner" aria-hidden="true" />
                <span>Calculating from your transactions...</span>
              </div>
            ) : null}
            <div ref={endRef} />
          </div>

          <form className="chat-composer" onSubmit={handleSubmit}>
            <label htmlFor="chat-input" className="sr-only">
              Ask a financial question
            </label>
            <input
              id="chat-input"
              name="question"
              type="text"
              className="input"
              placeholder="Ask e.g. How much did I spend on Swiggy this month?"
              maxLength={500}
              value={input}
              disabled={loading}
              onChange={(e) => setInput(e.target.value)}
            />
            <button type="submit" className="btn btn-primary" disabled={loading || !input.trim()}>
              <Send size={15} aria-hidden="true" />
              Ask
            </button>
          </form>
        </div>

        <aside className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Suggested questions</h2>
              <p className="card-subtitle">Click to run a query</p>
            </div>
          </div>
          <div className="card-body" style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            {suggestions.map((item) => (
              <button
                key={item}
                type="button"
                className="suggestion-chip"
                disabled={loading}
                onClick={() => sendQuestion(item)}
              >
                {item}
              </button>
            ))}
          </div>
        </aside>
      </div>
    </>
  );
}
