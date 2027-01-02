import { Category } from './types'

/** The categories to choose from, by name. */
export const choices = (categories: Category[]) =>
  categories.filter((c) => c.name.toLowerCase() !== 'uncategorized').sort((a, b) => a.name.localeCompare(b.name))

export const fmt = (n: number) =>
  (n ?? 0).toLocaleString('th-TH', { minimumFractionDigits: 0, maximumFractionDigits: 0 })

export const baht = (n: number) => `${n < 0 ? '−' : ''}฿${fmt(Math.abs(n))}`

/** YYYY-MM-DD where the owner is. toISOString() would give yesterday until 07:00 in Thailand. */
export const today = () => new Date().toLocaleDateString('sv-SE')

export const pct = (spent: number, budget: number) =>
  budget ? Math.min(100, Math.round((spent / budget) * 100)) : 0

/** '2026-12' → 'Dec 2026' */
export const monthName = (month: string, style: 'short' | 'long' = 'short') =>
  new Date(`${month}-01T00:00:00`).toLocaleDateString('en-GB', { month: style, year: 'numeric' })

/** '2026-12-18' → '18 Dec' */
export const shortDate = (day: string) =>
  new Date(`${day}T00:00:00`).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })

/** '2027-01' moved by -1 → '2026-12' */
export const shiftMonth = (month: string, by: number) => {
  const n = Number(month.slice(0, 4)) * 12 + Number(month.slice(5)) - 1 + by
  return `${Math.floor(n / 12)}-${String((n % 12) + 1).padStart(2, '0')}`
}

/** Money that moved but was not spent. */
export const PURPOSES = {
  own_account: 'To my own account',
  card_payment: 'Credit card payment',
  savings: 'Emergency fund or savings',
  investment: 'Investment',
}
