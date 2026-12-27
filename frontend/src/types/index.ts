export type TransactionType = 'income' | 'expense';

export interface User {
  id: number;
  email: string;
  full_name: string | null;
  preferred_currency: string;
  preferred_timezone: string;
  created_at: string;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: User;
}

export interface Transaction {
  id: number;
  owner_id: number;
  transaction_date: string;
  description: string;
  merchant: string | null;
  amount: string;
  transaction_type: TransactionType;
  category: string;
  subcategory?: string | null;
  confidence: number;
  categorization_source: string;
  review_status?: string;
  classification_evidence?: string | null;
  classified_at?: string | null;
  is_corrected: boolean;
  notes: string | null;
  created_at: string;
}

export interface TransactionListResponse {
  items: Transaction[];
  total: number;
  page: number;
  page_size: number;
}

export interface TransactionPayload {
  transaction_date: string;
  description: string;
  merchant?: string | null;
  amount: number;
  transaction_type: TransactionType;
  category?: string | null;
  notes?: string | null;
}

export interface ImportRowError {
  row_number: number;
  reason: string;
  raw_value: string | null;
}

export interface CSVImportSummary {
  filename: string;
  total_rows: number;
  imported_count: number;
  duplicate_count: number;
  failed_count: number;
  needs_review_count: number;
  errors: ImportRowError[];
  message: string;
}

export interface SummaryData {
  total_income: string;
  total_expenses: string;
  net_cash_flow: string;
  refund_total?: string;
  refund_count?: number;
  net_spending_after_refunds?: string;
  investment_total?: string;
  financial_charges_total?: string;
  average_transaction_amount?: string;
  average_monthly_spending?: string;
  transaction_count: number;
  income_count: number;
  expense_count: number;
  needs_review_count: number;
  highest_expense_amount: string | null;
  highest_expense_description: string | null;
  highest_expense_date: string | null;
  lowest_expense_amount?: string | null;
  lowest_expense_description?: string | null;
  lowest_expense_date?: string | null;
  top_spending_category: string | null;
  top_spending_category_amount: string | null;
  top_merchant?: string | null;
  top_merchant_amount?: string | null;
  period_start: string | null;
  period_end: string | null;
  disclaimer: string;
}

export interface SubcategoryAnalyticsItem {
  category: string;
  subcategory: string;
  total: string;
  transaction_count: number;
  percentage: number;
}

export interface SubcategoryAnalyticsResponse {
  transaction_type: string;
  total: string;
  subcategories: SubcategoryAnalyticsItem[];
}

export interface MerchantAnalyticsItem {
  merchant: string;
  total: string;
  transaction_count: number;
  percentage: number;
}

export interface MerchantAnalyticsResponse {
  transaction_type: string;
  total: string;
  merchants: MerchantAnalyticsItem[];
}

export interface TrendPoint {
  bucket: string;
  label: string;
  income: string;
  expenses: string;
  net_cash_flow: string;
}

export interface TrendsResponse {
  granularity: 'daily' | 'weekly' | 'monthly';
  points: TrendPoint[];
}

export interface PeriodMetrics {
  label: string;
  start_date: string;
  end_date: string;
  income: string;
  expenses: string;
  refunds: string;
  net_cash_flow: string;
  transaction_count: number;
}

export interface ComparisonResponse {
  period_1: PeriodMetrics;
  period_2: PeriodMetrics;
  expense_difference: string;
  expense_percent_change: number | null;
  income_difference: string;
  income_percent_change: number | null;
}

export interface MonthlyAnalyticsItem {
  month: string;
  label: string;
  income: string;
  expenses: string;
  net_cash_flow: string;
}

export interface MonthlyAnalyticsResponse {
  months: MonthlyAnalyticsItem[];
}

export interface CategoryAnalyticsItem {
  category: string;
  total: string;
  transaction_count: number;
  percentage: number;
}

export interface CategoryAnalyticsResponse {
  transaction_type: string;
  total: string;
  categories: CategoryAnalyticsItem[];
}

export interface CategoryDetail {
  name: string;
  type: string;
  icon: string;
  subcategories: string[];
}

export interface CategoryListResponse {
  expense_categories: string[];
  income_categories: string[];
  needs_review_category: string;
  all_categories: string[];
  category_details?: CategoryDetail[];
}

export interface CategorizePreviewResponse {
  normalized_text: string;
  detected_merchant: string | null;
  category: string;
  subcategory?: string | null;
  confidence: number;
  source: string;
  method?: string;
  review_status?: string;
  evidence?: string;
  payment_rail?: string | null;
  is_refund?: boolean;
  is_transfer?: boolean;
  needs_review: boolean;
  note: string;
}

export interface BulkCategorizeResponse {
  processed_count: number;
  updated_count: number;
  skipped_corrected_count: number;
  needs_review_count: number;
  items: Array<{
    transaction_id: number;
    description: string;
    category: string;
    subcategory: string | null;
    method: string;
    confidence: number;
    review_status: string;
  }>;
}

export interface TransactionCategorizeResponse {
  transaction_id: number | null;
  category: string;
  subcategory: string | null;
  merchant: string | null;
  confidence: number;
  method: string;
  review_status: string;
  evidence: string;
  normalized_text: string;
  payment_rail: string | null;
  is_refund: boolean;
  is_transfer: boolean;
  needs_review: boolean;
  saved: boolean;
  skipped_reason: string | null;
}

export interface MerchantRule {
  id: number;
  owner_id: number | null;
  keyword: string;
  category: string;
  subcategory?: string | null;
  transaction_type: TransactionType;
  priority?: number;
  is_default: boolean;
  created_at: string;
}

export interface ModelStatus {
  total_feedback_entries: number;
  pending_retrain_count: number;
  model_loaded: boolean;
  confidence_threshold: number;
  model_metrics: {
    model_type: string;
    dataset_note: string;
    trained_at: string;
    total_samples: number;
    train_samples: number;
    test_samples: number;
    accuracy: number;
    precision_macro: number;
    recall_macro: number;
    f1_macro: number;
    f1_weighted: number;
  } | null;
}

export interface AssistantQueryResponse {
  question: string;
  intent: string;
  understood: boolean;
  answer: string;
  parameters: Record<string, unknown>;
  data: Record<string, unknown>;
  disclaimer: string | null;
  session_id?: string | null;
  follow_up_used?: boolean;
  needs_clarification?: boolean;
}

export interface BudgetProgress {
  id: number;
  owner_id: number;
  scope: 'overall' | 'category' | 'subcategory';
  category: string | null;
  subcategory: string | null;
  amount: string;
  period_type: 'monthly' | 'custom';
  start_date: string;
  end_date: string;
  is_recurring: boolean;
  alert_thresholds: number[];
  description: string | null;
  is_active: boolean;
  spent: string;
  remaining: string;
  percent_consumed: number;
  days_remaining: number;
  projected_spending: string;
  status: 'normal' | 'warning' | 'exceeded';
  created_at: string;
}

export interface BudgetSummary {
  total_budgeted: string;
  total_spent: string;
  total_remaining: string;
  overall_percent_consumed: number;
  active_budget_count: number;
  warning_count: number;
  exceeded_count: number;
  unread_alert_count: number;
  budgets: BudgetProgress[];
}

export interface BudgetPayload {
  scope: 'overall' | 'category' | 'subcategory';
  category?: string | null;
  subcategory?: string | null;
  amount: number;
  period_type: 'monthly' | 'custom';
  start_date: string;
  end_date: string;
  is_recurring?: boolean;
  alert_thresholds?: number[];
  description?: string | null;
}

export interface RecurringExpense {
  id: number;
  merchant: string;
  category: string;
  subcategory: string | null;
  typical_amount: string;
  frequency: 'weekly' | 'monthly' | 'quarterly' | 'annual';
  last_payment_date: string;
  next_expected_date: string;
  observed_count: number;
  confidence: number;
  status: 'detected' | 'confirmed' | 'paused' | 'rejected';
  reminder_status: 'overdue' | 'due_today' | 'due_soon' | 'upcoming_this_month' | 'later' | 'paused' | 'rejected';
  days_until_due: number;
  notes: string | null;
  created_at: string;
}

export interface RecurringDetectResponse {
  analyzed_transactions: number;
  newly_detected: number;
  updated_existing: number;
  items: RecurringExpense[];
}

export interface NotificationItem {
  id: number;
  type: 'budget_alert' | 'recurring_reminder' | 'system';
  title: string;
  message: string;
  category: string | null;
  severity: 'info' | 'warning' | 'danger';
  reference_type: string | null;
  reference_id: number | null;
  is_read: boolean;
  created_at: string;
}

export interface NotificationListResponse {
  items: NotificationItem[];
  total: number;
  unread_count: number;
}

export type PageRoute =
  | 'dashboard'
  | 'transactions'
  | 'import'
  | 'categories'
  | 'budgets'
  | 'recurring'
  | 'notifications'
  | 'exports'
  | 'analytics'
  | 'assistant'
  | 'settings';
