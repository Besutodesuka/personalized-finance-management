export interface Wallet {
  id: string
  name: string
  /** Monthly limit in baht; 0 = none. */
  budget: number
  /** Monthly limit as a percent of the salary; it takes the place of `budget`. */
  budget_percent: number | null
  color: string
  icon: string
}

export interface Category {
  id: string
  name: string
  wallet_id: string
  type: 'daily' | 'subscription' | 'unexpected' | null
  /** Monthly limit; null = no limit. */
  budget: number | null
}

export interface Expense {
  id: string
  date: string
  amount: number
  description: string
  category_id: string
  wallet_id: string
  /** Optional tag; null = none. */
  type: 'planned' | 'unexpected' | null
  subscription_id?: string | null
  /** It comes from a credit card bill, or from an SMS about the card. */
  on_card?: boolean
}

export interface CategorySuggestion {
  payee: string
  description: string
  total: number
  category_id: string | null
  /** Set when this payee was marked as a transfer before. */
  purpose: string | null
  matched_by: 'remembered' | 'rule' | 'ai' | null
  expenses: Pick<Expense, 'id' | 'date' | 'amount' | 'description'>[]
}

export interface SuggestionList {
  /** Why the local AI could not answer; the other suggestions are still there. */
  ai_error: string | null
  suggestions: CategorySuggestion[]
}

export interface Subscription {
  id: string
  name: string
  amount: number
  billing_day: number
  billing_cycle: 'monthly' | 'yearly'
  renewal_date: string | null
  /** Also of its charges; the wallet follows from it. */
  category_id: string | null
  active: boolean
  /** The credit card paid the last charge. */
  on_card?: boolean
  history?: {
    total_paid: number
    count: number
    last_date: string | null
    last_amount: number | null
    price_changes: { date: string; from: number; to: number }[]
    /** What was charged in each calendar month, 'YYYY-MM'. */
    by_month: Record<string, number>
    /** Expected dates without a charge, although a statement for that day was read. */
    missed: string[]
    /** Expected dates that no statement covers, so nobody knows. */
    no_statement: string[]
  }
}

export interface SubscriptionCandidate {
  name: string
  amount: number
  billing_cycle: 'monthly' | 'yearly'
  /** An existing subscription with the same payee and price. */
  subscription_id: string | null
  category_id: string | null
  on_card: boolean
  /** The last expected charge did not come, although it would have been seen. */
  ended: boolean
  /** Seen for the first time, and the next charge is not due yet. */
  new: boolean
  charges: Pick<Expense, 'id' | 'date' | 'amount'>[]
}

export type InsuranceType =
  | 'health'
  | 'life'
  | 'accident'
  | 'travel'
  | 'auto'
  | 'gadget'
  | 'home'
  | 'pension'

export type TaxDeductionBucket = 'life' | 'health_self' | 'health_parent' | 'pension'

export interface InsurancePolicy {
  id: string
  type: InsuranceType
  insurer: string
  policy_number: string | null
  premium: number
  billing_cycle: 'monthly' | 'yearly'
  renewal_date: string | null
  coverage_amount: number | null
  beneficiary: string | null
  deductible: number | null
  tax_deductible: 0 | 1
  tax_deduction_bucket: TaxDeductionBucket | null
  tax_deductible_amount: number | null
  subscription_id: string | null
  document_path: string | null
  notes: string | null
  active: boolean
}

export type ClaimStatus = 'submitted' | 'approved' | 'paid' | 'rejected'

export interface InsuranceClaim {
  id: string
  policy_id: string
  date: string
  amount_claimed: number | null
  amount_paid: number | null
  status: ClaimStatus
  notes: string | null
}

export interface MasterWallet {
  opening: number
  salary: number
  other_in: number
  spent: number
  card: number
  saved: number
  balance: number
}

export interface WalletBreakdown {
  wallet: Wallet
  spent: number
  /** The limit in baht, also when it is set as a percent; 0 = none. */
  budget: number
  /** The limit as a percent of the salary; null = no salary is known. */
  share: number | null
  remaining: number
  pct: number
}

export interface Dashboard {
  month: string
  /** The salary, or the sum of `wallet_limits` when no salary is known. */
  total_budget: number
  /** The month the salary counts for; an earlier one while this month's is not in the books. */
  salary_month: string | null
  wallet_limits: number
  total_spent: number
  total_remaining: number
  daily_average: number
  wallet_breakdown: WalletBreakdown[]
  subscription_total: number
  active_subscriptions: Subscription[]
  unexpected_count: number
  today_spent: number
  today_count: number
  recent_expenses: Expense[]
  daily_chart: { date: string; amount: number }[]
  category_breakdown: { category_id: string; name: string; wallet_id: string; spent: number; budget: number | null }[]
  over_limit: { kind: 'wallet' | 'category'; id: string; name: string; spent: number; budget: number; over: number }[]
}

export type IncomeSource = 'salary' | 'transfer' | 'refund' | 'interest' | 'investment' | 'other'

export interface Income {
  id: string
  date: string
  amount: number
  description: string
  source: IncomeSource
  wallet_id: string | null
  /** 'YYYY-MM': the month a salary counts for. */
  for_month: string | null
}

/** What was read from the photo of a payment slip. Empty where it could not be read. */
export interface Slip {
  date: string | null
  amount: number | null
  description: string
  slip_ref: string | null
  /** Payments of the same amount on that day that are already in the books. */
  already: string[]
}

/** The program that reads the bank's SMS on the Mac. The numbers are from the last read that worked. */
export interface CardReader {
  available: boolean
  state: 'off' | 'no_access' | 'no_messages' | 'failed' | 'ok'
  read_at?: string | null
  messages?: number | null
  purchases?: number | null
  added?: number | null
  /** About the card, but in a form that the app does not know. */
  unread?: number | null
}

export type RowKind = 'expense' | 'income' | 'transfer'

export interface StatementRow {
  index: number
  payee: string
  date: string
  description: string
  amount: number
  direction: 'debit' | 'credit'
  kind: RowKind
  category_id: string | null
  purpose: string | null
  source: string | null
  line_type: string | null
  installment_no: number | null
  installment_total: number | null
  matched_by: 'rule' | 'ai' | 'remembered' | null
  duplicate: boolean
  include: boolean
}

export interface StatementSummary {
  id: string
  created_at: string
  status: 'processing' | 'review' | 'imported' | 'failed'
  error: string | null
  provider: string
  filename: string
  doc_type: 'bank' | 'credit_card'
  bank: string | null
  account_last4: string | null
  period_start: string | null
  period_end: string | null
  due_date: string | null
  total_due: number | null
  check: { ok: boolean; difference: number | null; message: string } | null
  row_count: number
  /** Pages of the original that can be shown. 0 once the app was restarted or the rows were added. */
  pages: number
  /** Only while the file is being read. `total` is null when the PDF's lines could not be counted. */
  progress: {
    done: number
    total: number | null
    latest: { description: string; amount: unknown } | null
    seconds: number
  } | null
}

export interface Statement extends StatementSummary {
  rows: StatementRow[]
}

export interface ProviderList {
  default: string
  providers: { id: string; label: string; model: string; available: boolean }[]
}

export interface Source {
  doc_type: 'bank' | 'credit_card'
  covered_days: number
  days: number
  last_day: number
}

export interface Bill {
  round: string
  statement_date: string
  due_date: string | null
  status: 'paid_full' | 'partly_paid' | 'unpaid' | 'unknown'
  carried_over: number
  purchases: number
  installments: number
  interest: number
  fees: number
  total_due: number
  minimum_due: number | null
  paid: number | null
}

/** One round of the credit card. Without a bill it is worked out from the bank's SMS. */
export interface CardRound {
  round: string
  start: string
  end: string
  /** The day after the round closes. */
  pay_on: string
  days_to_pay: number
  source: 'bill' | 'messages'
  purchases: number
  installments: number
  carried_over: number
  charges: number
  total: number
  paid: number | null
  paid_on: string | null
  bank_reaches_pay_day: boolean
  status: Bill['status'] | 'open' | 'covered' | 'short'
  /** The bank's own last day, from the bill. */
  due_date: string | null
  minimum_due: number | null
}

export interface CardLine {
  id: string
  date: string
  description: string
  amount: number
  /** null = from before the first statement, so it was never sorted. */
  type: string | null
  line_type: string
  subscription: string | null
  in_books: boolean
  on_bill: boolean
}

export interface CardView {
  round: string
  /** Newest first. */
  rounds: CardRound[]
  lines: CardLine[]
  previous_same_day: number | null
  installments: Installment[]
  /** The rounds right before look paid less than their SMS show. Not in the total. */
  maybe_left: number
  /** SMS about the card that the app could not read. */
  unread_messages: number
}

export interface Installment {
  key: string
  label: string
  named: boolean
  monthly: number
  no: number | null
  total: number | null
  remaining_months: number | null
  remaining_amount: number | null
  ends: string | null
  last_billed: string
  status: 'active' | 'finished' | 'stopped'
}

export interface TypeSpend {
  type: string
  amount: number
  previous: number
  top: { description: string; on_card: boolean; amount: number }[]
}

export interface PacePoint {
  day: number
  current: number | null
  previous: number | null
}

/** What entered and left the bank account in one month. */
export interface CashFlow {
  month: string
  salary: number
  other_in: number
  spent: number
  card: number
  saved: number
  left: number
}

export interface Overview {
  /** The month, 'YYYY-MM'. */
  round: string
  start: string
  end: string
  /** The card round that closes in this month. */
  card_start: string
  card_end: string
  days: number
  through_day: number
  is_open: boolean
  rounds: string[]
  spent: number
  /** The part of `spent` that comes from the card bill. */
  spent_on_card: number
  previous_spent: number
  previous_same_day: number
  pace: PacePoint[]
  by_type: TypeSpend[]
  /** Largest first. Below 0 when more came back than was spent. */
  by_category: { category: string; amount: number }[]
  /** `by_hand` was typed in or added in the chat: the app does not know how it was paid. */
  by_payment: { mobile_banking: number; credit_card: number; by_hand: number }
  sources: Source[]
  previous_sources: Source[]
  previous_missing: string[]
  cash_flow: CashFlow[]
  bills: Bill[]
  installments: Installment[]
  salary: { income: number; items: { key: string; amount: number }[]; received: Income[] }
}
