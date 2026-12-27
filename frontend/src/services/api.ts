import axios, { AxiosError } from 'axios';
import type {
  AssistantQueryResponse,
  AuthResponse,
  BudgetPayload,
  BudgetProgress,
  BudgetSummary,
  BulkCategorizeResponse,
  CSVImportSummary,
  CategorizePreviewResponse,
  CategoryAnalyticsResponse,
  CategoryListResponse,
  ComparisonResponse,
  MerchantAnalyticsResponse,
  MerchantRule,
  ModelStatus,
  MonthlyAnalyticsResponse,
  NotificationItem,
  NotificationListResponse,
  RecurringDetectResponse,
  RecurringExpense,
  SubcategoryAnalyticsResponse,
  SummaryData,
  Transaction,
  TransactionCategorizeResponse,
  TransactionListResponse,
  TransactionPayload,
  TransactionType,
  TrendsResponse,
  User,
} from '../types';
import { resolveApiBaseUrl } from './apiConfig';

const TOKEN_STORAGE_KEY = 'ledgerlens_access_token';
const USER_STORAGE_KEY = 'ledgerlens_user';

const API_BASE_URL = resolveApiBaseUrl(
  import.meta.env.VITE_API_BASE_URL as string | undefined,
  import.meta.env.PROD
);

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
    Accept: 'application/json',
  },
  timeout: 30000,
});

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_STORAGE_KEY);
}

export function setStoredSession(token: string, user: User): void {
  localStorage.setItem(TOKEN_STORAGE_KEY, token);
  localStorage.setItem(USER_STORAGE_KEY, JSON.stringify(user));
}

export function getStoredUser(): User | null {
  const raw = localStorage.getItem(USER_STORAGE_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as User;
  } catch {
    return null;
  }
}

export function clearStoredSession(): void {
  localStorage.removeItem(TOKEN_STORAGE_KEY);
  localStorage.removeItem(USER_STORAGE_KEY);
}

apiClient.interceptors.request.use((config) => {
  const token = getStoredToken();
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

apiClient.interceptors.response.use(
  (response) => response,
  (error: AxiosError) => {
    const reqUrl = error.config?.url ?? '';
    const isAuthAttempt = reqUrl.includes('/auth/login') || reqUrl.includes('/auth/register');
    if (error.response?.status === 401 && !isAuthAttempt) {
      window.dispatchEvent(new CustomEvent('ledgerlens:unauthorized'));
    }
    return Promise.reject(error);
  }
);

export function extractErrorMessage(err: unknown, fallback = 'Something went wrong.'): string {
  if (axios.isAxiosError(err)) {
    // No HTTP response received: backend stopped, wrong URL/port, timeout, or CORS block
    if (!err.response) {
      if (err.code === 'ECONNABORTED') {
        return `The server at ${API_BASE_URL} timed out while responding. Please try again.`;
      }
      const isBrowserCrossOrigin =
        API_BASE_URL.startsWith('http://') || API_BASE_URL.startsWith('https://');
      if (isBrowserCrossOrigin) {
        return import.meta.env.PROD
          ? 'Cannot reach the backend service. Please verify your connection and try again.'
          : `Cannot reach the backend server at ${API_BASE_URL}. ` +
              'Ensure the FastAPI server is running and allows requests from this browser origin (CORS).';
      }
      return (
        'Unable to connect to the backend API. ' +
        'Ensure the FastAPI server is running and try again.'
      );
    }

    const status = err.response.status;
    const data = err.response.data as { detail?: string | Array<{ msg?: string; loc?: Array<string | number> }> } | undefined;

    let serverDetail = '';
    if (typeof data?.detail === 'string') {
      serverDetail = data.detail.trim();
    } else if (Array.isArray(data?.detail) && data.detail.length > 0) {
      serverDetail = data.detail
        .map((item) => {
          const field = Array.isArray(item.loc)
            ? item.loc.filter((part) => part !== 'body').join('.')
            : '';
          return field && item.msg ? `${field}: ${item.msg}` : item.msg || '';
        })
        .filter(Boolean)
        .join(' ');
    }

    if (status === 400 || status === 422) {
      return serverDetail || 'Invalid request data. Please check your input and try again.';
    }
    if (status === 401) {
      return serverDetail || 'Invalid credentials or expired session. Please sign in again.';
    }
    if (status === 409) {
      return serverDetail || 'An account with these details already exists.';
    }
    if (status >= 500) {
      return serverDetail
        ? `Server error (${status}): ${serverDetail}`
        : `The server encountered an error (${status}). Please check the backend logs and try again.`;
    }
    if (serverDetail) return serverDetail;
    if (err.message) return err.message;
  }
  if (err instanceof Error) return err.message;
  return fallback;
}

export function formatCurrency(value: string | number | null | undefined, currency = 'INR'): string {
  if (value === null || value === undefined || value === '') return currency === 'INR' ? '₹0.00' : '0.00';
  const num = Number(value);
  if (!Number.isFinite(num)) return currency === 'INR' ? '₹0.00' : '0.00';
  const locale = currency === 'INR' ? 'en-IN' : 'en-US';
  return new Intl.NumberFormat(locale, {
    style: 'currency',
    currency,
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(num);
}

export function formatShortDate(isoDate: string): string {
  if (!isoDate) return '';
  const parts = isoDate.split('-').map(Number);
  if (parts.length !== 3) return isoDate;
  const d = new Date(parts[0], parts[1] - 1, parts[2]);
  return d.toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' });
}

export function formatSourceLabel(source: string): string {
  switch (source) {
    case 'user_rule':
      return 'Custom rule';
    case 'merchant_rule':
      return 'Merchant rule';
    case 'merchant_alias':
      return 'Merchant alias';
    case 'keyword_combination':
      return 'Merchant combo';
    case 'description_pattern':
      return 'Pattern rule';
    case 'keyword_rule':
      return 'Keyword rule';
    case 'refund_reversal_pattern':
      return 'Refund / reversal';
    case 'transfer_pattern':
      return 'Transfer pattern';
    case 'ml_model':
      return 'ML baseline';
    case 'user_corrected':
      return 'User corrected';
    case 'csv_provided':
      return 'CSV category';
    case 'needs_review':
      return 'Needs review';
    case 'manual':
      return 'Manual';
    default:
      return source.replace(/_/g, ' ');
  }
}

export const authApi = {
  register: async (email: string, password: string, full_name?: string): Promise<AuthResponse> => {
    const { data } = await apiClient.post<AuthResponse>('/auth/register', {
      email,
      password,
      full_name: full_name || null,
    });
    return data;
  },
  login: async (email: string, password: string): Promise<AuthResponse> => {
    const { data } = await apiClient.post<AuthResponse>('/auth/login', { email, password });
    return data;
  },
  me: async (): Promise<User> => {
    const { data } = await apiClient.get<User>('/auth/me');
    return data;
  },
  updatePreferences: async (payload: {
    full_name?: string | null;
    preferred_currency?: string;
    preferred_timezone?: string;
  }): Promise<User> => {
    const { data } = await apiClient.patch<User>('/auth/me', payload);
    return data;
  },
};

export interface TransactionFilterParams {
  search?: string;
  transaction_type?: TransactionType | '';
  category?: string;
  needs_review?: boolean;
  start_date?: string;
  end_date?: string;
  sort_by?: 'transaction_date' | 'amount' | 'category' | 'created_at';
  sort_order?: 'asc' | 'desc';
  page?: number;
  page_size?: number;
}

export const transactionsApi = {
  list: async (params: TransactionFilterParams = {}): Promise<TransactionListResponse> => {
    const cleanParams: Record<string, string | number | boolean> = {};
    if (params.search) cleanParams.search = params.search;
    if (params.transaction_type) cleanParams.transaction_type = params.transaction_type;
    if (params.category) cleanParams.category = params.category;
    if (params.needs_review !== undefined) cleanParams.needs_review = params.needs_review;
    if (params.start_date) cleanParams.start_date = params.start_date;
    if (params.end_date) cleanParams.end_date = params.end_date;
    if (params.sort_by) cleanParams.sort_by = params.sort_by;
    if (params.sort_order) cleanParams.sort_order = params.sort_order;
    if (params.page) cleanParams.page = params.page;
    if (params.page_size) cleanParams.page_size = params.page_size;

    const { data } = await apiClient.get<TransactionListResponse>('/transactions', {
      params: cleanParams,
    });
    return data;
  },
  create: async (payload: TransactionPayload): Promise<Transaction> => {
    const { data } = await apiClient.post<Transaction>('/transactions', payload);
    return data;
  },
  update: async (id: number, payload: Partial<TransactionPayload>): Promise<Transaction> => {
    const { data } = await apiClient.patch<Transaction>(`/transactions/${id}`, payload);
    return data;
  },
  remove: async (id: number): Promise<void> => {
    await apiClient.delete(`/transactions/${id}`);
  },
  importCsv: async (file: File): Promise<CSVImportSummary> => {
    const formData = new FormData();
    formData.append('file', file);
    const { data } = await apiClient.post<CSVImportSummary>('/transactions/import', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    });
    return data;
  },
  listUncategorized: async (page = 1, page_size = 50): Promise<TransactionListResponse> => {
    const { data } = await apiClient.get<TransactionListResponse>('/transactions/uncategorized', {
      params: { page, page_size },
    });
    return data;
  },
  categorize: async (payload: {
    transaction_id?: number;
    description?: string;
    merchant?: string | null;
    transaction_type?: TransactionType;
    save?: boolean;
    force_override?: boolean;
  }): Promise<TransactionCategorizeResponse> => {
    const { data } = await apiClient.post<TransactionCategorizeResponse>(
      '/transactions/categorize',
      payload
    );
    return data;
  },
  bulkCategorize: async (payload: {
    transaction_ids?: number[];
    only_uncategorized?: boolean;
    force_override?: boolean;
  } = {}): Promise<BulkCategorizeResponse> => {
    const { data } = await apiClient.post<BulkCategorizeResponse>(
      '/transactions/bulk-categorize',
      payload
    );
    return data;
  },
  overrideCategory: async (
    id: number,
    payload: {
      category: string;
      subcategory?: string | null;
      create_rule?: boolean;
      rule_keyword?: string | null;
    }
  ): Promise<Transaction> => {
    const { data } = await apiClient.patch<Transaction>(`/transactions/${id}/category`, payload);
    return data;
  },
};

export const analyticsApi = {
  summary: async (start_date?: string, end_date?: string): Promise<SummaryData> => {
    const { data } = await apiClient.get<SummaryData>('/summary', {
      params: {
        ...(start_date ? { start_date } : {}),
        ...(end_date ? { end_date } : {}),
      },
    });
    return data;
  },
  monthly: async (start_date?: string, end_date?: string): Promise<MonthlyAnalyticsResponse> => {
    const { data } = await apiClient.get<MonthlyAnalyticsResponse>('/analytics/monthly', {
      params: {
        ...(start_date ? { start_date } : {}),
        ...(end_date ? { end_date } : {}),
      },
    });
    return data;
  },
  categories: async (
    transaction_type: TransactionType = 'expense',
    start_date?: string,
    end_date?: string
  ): Promise<CategoryAnalyticsResponse> => {
    const { data } = await apiClient.get<CategoryAnalyticsResponse>('/analytics/categories', {
      params: {
        transaction_type,
        ...(start_date ? { start_date } : {}),
        ...(end_date ? { end_date } : {}),
      },
    });
    return data;
  },
  subcategories: async (
    transaction_type: TransactionType = 'expense',
    start_date?: string,
    end_date?: string,
    limit = 15
  ): Promise<SubcategoryAnalyticsResponse> => {
    const { data } = await apiClient.get<SubcategoryAnalyticsResponse>('/analytics/subcategories', {
      params: {
        transaction_type,
        limit,
        ...(start_date ? { start_date } : {}),
        ...(end_date ? { end_date } : {}),
      },
    });
    return data;
  },
  merchants: async (
    transaction_type: TransactionType = 'expense',
    start_date?: string,
    end_date?: string,
    limit = 10
  ): Promise<MerchantAnalyticsResponse> => {
    const { data } = await apiClient.get<MerchantAnalyticsResponse>('/analytics/merchants', {
      params: {
        transaction_type,
        limit,
        ...(start_date ? { start_date } : {}),
        ...(end_date ? { end_date } : {}),
      },
    });
    return data;
  },
  trends: async (
    granularity: 'daily' | 'weekly' | 'monthly' = 'monthly',
    start_date?: string,
    end_date?: string
  ): Promise<TrendsResponse> => {
    const { data } = await apiClient.get<TrendsResponse>('/analytics/trends', {
      params: {
        granularity,
        ...(start_date ? { start_date } : {}),
        ...(end_date ? { end_date } : {}),
      },
    });
    return data;
  },
  comparison: async (): Promise<ComparisonResponse> => {
    const { data } = await apiClient.get<ComparisonResponse>('/analytics/comparison');
    return data;
  },
};

export const categoriesApi = {
  list: async (): Promise<CategoryListResponse> => {
    const { data } = await apiClient.get<CategoryListResponse>('/categories');
    return data;
  },
  preview: async (
    description: string,
    merchant: string | null,
    transaction_type: TransactionType
  ): Promise<CategorizePreviewResponse> => {
    const { data } = await apiClient.post<CategorizePreviewResponse>('/categorize/preview', {
      description,
      merchant,
      transaction_type,
    });
    return data;
  },
  listRules: async (): Promise<MerchantRule[]> => {
    const { data } = await apiClient.get<MerchantRule[]>('/merchant-rules');
    return data;
  },
  createRule: async (payload: {
    keyword: string;
    category: string;
    subcategory?: string | null;
    transaction_type: TransactionType;
  }): Promise<MerchantRule> => {
    const { data } = await apiClient.post<MerchantRule>('/merchant-rules', payload);
    return data;
  },
  deleteRule: async (id: number): Promise<void> => {
    await apiClient.delete(`/merchant-rules/${id}`);
  },
  modelStatus: async (): Promise<ModelStatus> => {
    const { data } = await apiClient.get<ModelStatus>('/model/status');
    return data;
  },
};

export const assistantApi = {
  query: async (
    question: string,
    session_id?: string,
    reset_context = false
  ): Promise<AssistantQueryResponse> => {
    const { data } = await apiClient.post<AssistantQueryResponse>('/assistant/query', {
      question,
      ...(session_id ? { session_id } : {}),
      reset_context,
    });
    return data;
  },
  clearContext: async (session_id: string): Promise<void> => {
    await apiClient.post('/assistant/context/clear', { session_id });
  },
  suggestions: async (): Promise<string[]> => {
    const { data } = await apiClient.get<string[]>('/assistant/suggestions');
    return data;
  },
};

export const budgetsApi = {
  summary: async (activeOnly = true): Promise<BudgetSummary> => {
    const { data } = await apiClient.get<BudgetSummary>('/budgets/summary', {
      params: { active_only: activeOnly },
    });
    return data;
  },
  list: async (activeOnly = false): Promise<BudgetProgress[]> => {
    const { data } = await apiClient.get<BudgetProgress[]>('/budgets', {
      params: { active_only: activeOnly },
    });
    return data;
  },
  create: async (payload: BudgetPayload): Promise<BudgetProgress> => {
    const { data } = await apiClient.post<BudgetProgress>('/budgets', payload);
    return data;
  },
  update: async (
    id: number,
    payload: Partial<BudgetPayload> & { is_active?: boolean; reset_alerts?: boolean }
  ): Promise<BudgetProgress> => {
    const { data } = await apiClient.patch<BudgetProgress>(`/budgets/${id}`, payload);
    return data;
  },
  remove: async (id: number): Promise<void> => {
    await apiClient.delete(`/budgets/${id}`);
  },
};

export const recurringApi = {
  list: async (includeRejected = false): Promise<RecurringExpense[]> => {
    const { data } = await apiClient.get<RecurringExpense[]>('/recurring-expenses', {
      params: { include_rejected: includeRejected },
    });
    return data;
  },
  detect: async (soonDays = 7): Promise<RecurringDetectResponse> => {
    const { data } = await apiClient.post<RecurringDetectResponse>('/recurring-expenses/detect', null, {
      params: { soon_days: soonDays },
    });
    return data;
  },
  confirm: async (id: number): Promise<RecurringExpense> => {
    const { data } = await apiClient.post<RecurringExpense>(`/recurring-expenses/${id}/confirm`);
    return data;
  },
  update: async (
    id: number,
    payload: Partial<{
      merchant: string;
      category: string;
      subcategory: string | null;
      typical_amount: number;
      frequency: RecurringExpense['frequency'];
      next_expected_date: string;
      status: RecurringExpense['status'];
      notes: string | null;
    }>
  ): Promise<RecurringExpense> => {
    const { data } = await apiClient.patch<RecurringExpense>(`/recurring-expenses/${id}`, payload);
    return data;
  },
  remove: async (id: number): Promise<void> => {
    await apiClient.delete(`/recurring-expenses/${id}`);
  },
};

export const notificationsApi = {
  list: async (unreadOnly = false, refresh = true): Promise<NotificationListResponse> => {
    const { data } = await apiClient.get<NotificationListResponse>('/notifications', {
      params: { unread_only: unreadOnly, refresh },
    });
    return data;
  },
  markRead: async (id: number): Promise<NotificationItem> => {
    const { data } = await apiClient.patch<NotificationItem>(`/notifications/${id}/read`);
    return data;
  },
  markAllRead: async (): Promise<void> => {
    await apiClient.post('/notifications/read-all');
  },
};

export const exportsApi = {
  downloadCsv: async (endpoint: string, params: Record<string, string | number | undefined>, filename: string) => {
    const clean: Record<string, string | number> = {};
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== '') clean[k] = v;
    });
    const res = await apiClient.get<Blob>(endpoint, {
      params: clean,
      responseType: 'blob',
    });
    const url = URL.createObjectURL(res.data);
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  },
};
