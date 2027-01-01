'use client'
import { useState, useEffect, useCallback } from 'react'
import { api } from '@/lib/api'
import { Expense, Wallet, Category, Dashboard, Slip, SuggestionList } from '@/lib/types'
import { fmt, monthName, today } from '@/lib/utils'
import { useScreen } from '@/lib/screen'
import CategorySuggestions from '@/components/CategorySuggestions'
import CardTag from '@/components/CardTag'
import ExpenseForm, { TAGS } from '@/components/ExpenseForm'
import LimitNotice from '@/components/LimitNotice'
import WalletTag from '@/components/WalletTag'

const FOLDED = ['Date', 'Category', 'Wallet', 'Tag']  // shown under the description when there is no room

export default function ExpensesPage() {
  const [expenses, setExpenses] = useState<Expense[]>([])
  const [wallets, setWallets] = useState<Wallet[]>([])
  const [categories, setCategories] = useState<Category[]>([])
  const [month, setMonth] = useState(today().slice(0, 7))
  const [dashboard, setDashboard] = useState<Dashboard | null>(null)
  const [form, setForm] = useState<{ expense?: Expense } | null>(null)
  const [searching, setSearching] = useState(false)
  const [reading, setReading] = useState('')
  const [slips, setSlips] = useState<(Slip & { photo: string; place: string })[]>([])
  const [found, setFound] = useState<SuggestionList | null>(null)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  const load = useCallback(async (m: string) => {
    const [e, w, c, d] = await Promise.all([
      api.get<Expense[]>(`/expenses?month=${m}`),
      api.get<Wallet[]>('/wallets'),
      api.get<Category[]>('/categories'),
      api.get<Dashboard>(`/dashboard?month=${m}`),
    ])
    setExpenses(e)
    setWallets(w)
    setCategories(c)
    setDashboard(d)
  }, [])

  useEffect(() => { load(month) }, [month, load])

  const suggest = async () => {
    setSearching(true)
    setMessage('')
    setError('')
    try {
      const r = await api.post<SuggestionList>('/expenses/suggestions', {})
      if (r.suggestions.length) setFound(r)
      else setMessage('Every expense already has a category.')
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setSearching(false)
    }
  }

  const readPhotos = async (files: File[]) => {
    setMessage('')
    setError('')
    const read: Slip[] = [], photos: string[] = [], failed: string[] = []
    for (const [i, file] of files.entries()) {
      setReading(`Reading photo ${i + 1} of ${files.length}. The first one can take 15 seconds.`)
      const form = new FormData()
      form.append('file', file)
      try {
        read.push(await api.upload<Slip>('/expenses/slip', form))
        photos.push(URL.createObjectURL(file))
      } catch (e) {
        failed.push(`Photo ${i + 1}: ${(e as Error).message}`)
      }
    }
    setReading('')
    setError(failed.join('. '))
    setSlips(read.map((s, i) => ({ ...s, photo: photos[i], place: `${i + 1} of ${read.length}` })))
  }

  const nextPhoto = () => {
    URL.revokeObjectURL(slips[0].photo)
    setSlips(slips.slice(1))
  }

  const deleteExpense = async (id: string) => {
    if (!confirm('Delete this expense?')) return
    await api.del(`/expenses/${id}`)
    load(month)
  }

  const sorted = [...expenses].sort((a, b) => b.date.localeCompare(a.date))
  useScreen({
    page: 'expenses',
    title: `Expenses, ${monthName(month, 'long')}`,
    filters: { month },
    rows: sorted.map((e) => ({
      id: e.id, date: e.date, description: e.description, amount: e.amount,
      category: categories.find((c) => c.id === e.category_id)?.name ?? null,
      wallet: wallets.find((w) => w.id === e.wallet_id)?.name ?? null,
      ...(e.type && { tag: e.type }),
      ...(e.on_card && { paid_by: 'credit card' }),
    })),
  }, () => load(month))

  if (found) {
    return <CategorySuggestions found={found} categories={categories} onCancel={() => setFound(null)}
                                onDone={(m) => { setFound(null); setMessage(m); load(month) }} />
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold">Expenses</h1>
        <div className="flex flex-wrap items-center gap-2">
          <label htmlFor="month" className="sr-only">Month</label>
          <input id="month" type="month" value={month} onChange={(e) => e.target.value && setMonth(e.target.value)} className="form-input !w-auto" />
          <button className="btn btn-secondary" onClick={suggest} disabled={searching}>{searching ? 'Looking…' : 'Suggest categories'}</button>
          <label className={`btn btn-secondary focus-within:ring-2 focus-within:ring-indigo-500 ${reading ? 'opacity-50' : 'cursor-pointer'}`}>
            Add from photos
            <input type="file" accept="image/*" multiple disabled={!!reading} className="sr-only"
                   onChange={(e) => { const files = [...(e.target.files ?? [])]; e.target.value = ''; if (files.length) readPhotos(files) }} />
          </label>
          <button className="btn btn-primary" onClick={() => setForm({})}>+ Add expense</button>
        </div>
      </div>

      <LimitNotice items={dashboard?.over_limit} />

      {searching && (
        <p role="status" className="rounded-lg bg-indigo-50 px-3 py-2 text-sm text-indigo-900">
          Looking through all months for expenses without a category. The local AI can take a minute. Nothing changes yet.
        </p>
      )}
      {reading && <p role="status" className="rounded-lg bg-indigo-50 px-3 py-2 text-sm text-indigo-900">{reading}</p>}
      {message && <p role="status" className="rounded-lg bg-emerald-50 px-3 py-2 text-sm text-emerald-900">{message}</p>}
      {error && <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800">{error}</p>}

      <div className="card fold-table overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-gray-100 text-gray-500 text-left">
              {['Date', 'Description', 'Category', 'Wallet', 'Tag', 'Amount', ''].map((h) => (
                <th key={h} className={`pb-3 font-medium ${h === 'Amount' ? 'text-right pr-4' : ''} ${FOLDED.includes(h) ? 'wide-only' : ''}`}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {sorted.length === 0 ? (
              <tr><td colSpan={7} className="py-8 text-center text-gray-400">No expenses this month</td></tr>
            ) : sorted.map((e) => {
              const cat = categories.find((c) => c.id === e.category_id)
              const w = wallets.find((ww) => ww.id === e.wallet_id)
              const tag = e.type && (
                <span className={`type-tag ${e.type === 'unexpected' ? 'bg-amber-50 text-amber-800' : 'bg-indigo-50 text-indigo-700'}`}>
                  {TAGS[e.type]}
                </span>
              )
              return (
                <tr key={e.id} className="border-b border-gray-50 hover:bg-gray-50">
                  <td className="wide-only py-3 pr-4 whitespace-nowrap">{e.date}</td>
                  <td className="py-3 pr-4 [overflow-wrap:anywhere]">
                    {e.description}
                    {e.on_card && <CardTag />}
                    {e.subscription_id && <span className="type-tag ml-1.5 whitespace-nowrap bg-amber-50 text-amber-800">subscription</span>}
                    <div className="narrow-only mt-1 flex-wrap items-center gap-x-2 gap-y-1 text-xs text-gray-500">
                      <span className="whitespace-nowrap">{e.date}</span>
                      <span>{cat?.name ?? '—'}</span>
                      <WalletTag wallet={w} />
                      {tag}
                    </div>
                  </td>
                  <td className="wide-only py-3 pr-4">{cat?.name ?? '—'}</td>
                  <td className="wide-only py-3 pr-4"><WalletTag wallet={w} /></td>
                  <td className="wide-only py-3 pr-4">{tag}</td>
                  <td className="py-3 pr-4 text-right font-medium">฿{fmt(e.amount)}</td>
                  <td className="py-3 flex flex-wrap gap-1 justify-end">
                    <button className="btn-icon" aria-label={`Edit expense ${e.description}`} onClick={() => setForm({ expense: e })}>✏️</button>
                    <button className="btn-icon" aria-label={`Delete expense ${e.description}`} onClick={() => deleteExpense(e.id)}>🗑️</button>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>

      {form && (
        <ExpenseForm expense={form.expense} wallets={wallets} categories={categories}
                     onClose={() => setForm(null)} onSaved={() => { setForm(null); load(month) }} />
      )}
      {slips.length > 0 && (
        <ExpenseForm key={slips[0].photo} slip={slips[0]} wallets={wallets} categories={categories} onClose={nextPhoto}
                     onSaved={() => {
                       const saved = slips[0].date?.slice(0, 7) ?? month  // show the month it went to
                       nextPhoto()
                       setMonth(saved)
                       load(saved)
                     }} />
      )}
    </div>
  )
}
