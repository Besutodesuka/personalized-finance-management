'use client'
import { useState } from 'react'
import { api } from '@/lib/api'
import { Category, CategorySuggestion, SuggestionList } from '@/lib/types'
import { baht, PURPOSES, shortDate } from '@/lib/utils'

const REASONS = { remembered: 'Same as last time', rule: 'Known shop name', ai: 'Suggested by the local AI' }

/** What the list holds for a payee: a category id, or `transfer:` and a purpose. */
const suggested = (s: CategorySuggestion) => (s.purpose ? `transfer:${s.purpose}` : s.category_id ?? '')

/** One decision per payee, or per expense where the owner asks for it. Nothing is saved before the button at the bottom is pressed. */
export default function CategorySuggestions({ found, categories, onDone, onCancel }: {
  found: SuggestionList
  categories: Category[]
  onDone: (message: string) => void
  onCancel: () => void
}) {
  const [picked, setPicked] = useState<Record<string, string>>({})
  const [unticked, setUnticked] = useState<Record<string, boolean>>({})
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  // The same receiver can stand for two purposes, so a payee can be answered expense by expense.
  const [split, setSplit] = useState<string[]>([])
  const single = (s: CategorySuggestion, id: string) => `${s.payee}|${id}`
  const items = found.suggestions.flatMap((s): (CategorySuggestion & { single?: boolean })[] => !split.includes(s.payee) ? [s]
    : s.expenses.map((e) => ({ ...s, payee: single(s, e.id), description: e.description, total: e.amount, expenses: [e], single: true })))
  const separate = (s: CategorySuggestion) => {
    const copy = <T,>(value: T) => Object.fromEntries(s.expenses.map((e) => [single(s, e.id), value]))
    setSplit([...split, s.payee])
    setPicked({ ...picked, ...copy(answerOf(s)) })
    setUnticked({ ...unticked, ...copy(!!unticked[s.payee]) })
  }

  const answerOf = (s: CategorySuggestion) => picked[s.payee] ?? suggested(s)
  const chosen = items.filter((s) => answerOf(s) && !unticked[s.payee])
  const leaving = chosen.filter((s) => answerOf(s).startsWith('transfer:')).reduce((sum, s) => sum + s.total, 0)
  const count = chosen.reduce((sum, s) => sum + s.expenses.length, 0)
  const options = categories.filter((c) => c.name.toLowerCase() !== 'uncategorized').sort((a, b) => a.name.localeCompare(b.name))

  const save = async () => {
    setBusy(true)
    setError('')
    try {
      const r = await api.post<{ updated: number; skipped: number }>('/expenses/suggestions/apply', {
        choices: chosen.map((s) => {
          const answer = answerOf(s)
          return {
            expense_ids: s.expenses.map((e) => e.id), edited: !s.single && answer !== suggested(s),
            ...(answer.startsWith('transfer:') ? { purpose: answer.slice('transfer:'.length) } : { category_id: answer }),
          }
        }),
      })
      onDone(`Saved ${r.updated} ${r.updated === 1 ? 'expense' : 'expenses'}.` +
        (r.skipped ? ` ${r.skipped} were left alone, because they were changed or deleted since the search.` : ''))
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }

  return (
    <div className="space-y-5 pb-44 sm:pb-24">
      <div>
        <button onClick={onCancel} className="text-sm text-indigo-700 underline">Back to expenses</button>
        <h1 className="mt-1 text-2xl font-bold">Check the suggested categories</h1>
        <p className="text-sm text-gray-600">Nothing changes until you save. What you choose yourself is remembered for that payee, unless you answer one by one. Money sent to your own account is not spending: pick “To my own account”.</p>
      </div>
      {found.ai_error && (
        <p role="alert" className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900">
          The local AI could not help, so only known shops have a suggestion. {found.ai_error}
        </p>
      )}
      <ul className="card divide-y divide-gray-100 !py-2">
        {items.map((s) => {
          const dates = s.expenses.map((e) => e.date)
          return (
            <li key={s.payee} className="grid grid-cols-[auto_1fr_auto] items-start gap-x-3 gap-y-2 py-3 sm:grid-cols-[auto_1fr_auto_13rem]">
              <input type="checkbox" checked={!!answerOf(s) && !unticked[s.payee]} disabled={!answerOf(s)}
                     aria-label={`Save the answer for ${s.description}`} className="mt-1 h-4 w-4"
                     onChange={(e) => setUnticked({ ...unticked, [s.payee]: !e.target.checked })} />
              <div className="min-w-0">
                <p className="break-words text-sm font-medium">{s.description}</p>
                {s.expenses.length === 1 ? <p className="text-xs text-gray-600">{shortDate(dates[0])}</p> : (
                  <details className="text-xs text-gray-600">
                    <summary className="cursor-pointer">{s.expenses.length} times, {shortDate(dates[0])} to {shortDate(dates[dates.length - 1])}</summary>
                    <ul className="mt-1 space-y-0.5">
                      {s.expenses.map((e) => <li key={e.id} className="break-words">{shortDate(e.date)}, {baht(e.amount)}, {e.description}</li>)}
                    </ul>
                  </details>
                )}
                <p className="text-xs text-gray-600">
                  {picked[s.payee] && picked[s.payee] !== suggested(s) ? 'Your choice' : s.matched_by ? REASONS[s.matched_by] : 'No suggestion'}
                  {s.expenses.length > 1 && (
                    <> · <button onClick={() => separate(s)} className="text-indigo-700 underline">answer one by one</button></>
                  )}
                </p>
              </div>
              <p className="whitespace-nowrap text-right text-sm font-semibold tabular-nums">{baht(s.total)}</p>
              <select aria-label={`What is ${s.description}?`} value={answerOf(s)} className="form-input col-span-3 sm:col-span-1"
                      onChange={(e) => {
                        setPicked({ ...picked, [s.payee]: e.target.value })
                        setUnticked({ ...unticked, [s.payee]: false })
                      }}>
                <option value="">Leave uncategorized</option>
                <optgroup label="Spending">
                  {options.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </optgroup>
                <optgroup label="Moved, not spent">
                  {Object.entries(PURPOSES).map(([k, v]) => <option key={k} value={`transfer:${k}`}>{v}</option>)}
                </optgroup>
              </select>
            </li>
          )
        })}
      </ul>
      <div className="fixed inset-x-0 bottom-0 border-t border-gray-200 bg-white p-3 md:left-56">
        <div className="flex max-w-5xl items-center justify-between gap-3 md:px-3">
          <div className="text-sm">
            <p><b>{chosen.length}</b> of {items.length} answered</p>
            {leaving !== 0 && <p className="text-xs text-gray-600">{baht(leaving)} will no longer count as spending</p>}
            {error && <p role="alert" className="text-xs text-red-700">{error}</p>}
          </div>
          <button onClick={save} disabled={busy || !count} className="btn btn-primary">
            {busy ? 'Saving…' : `Save ${count} ${count === 1 ? 'expense' : 'expenses'}`}
          </button>
        </div>
      </div>
    </div>
  )
}
