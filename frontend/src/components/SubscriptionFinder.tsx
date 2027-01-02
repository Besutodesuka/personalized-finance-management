'use client'
import { useState } from 'react'
import { api } from '@/lib/api'
import { Category, Subscription, SubscriptionCandidate } from '@/lib/types'
import { baht, choices, shortDate } from '@/lib/utils'

/** Charges that look like a subscription. Nothing is saved before the button is pressed. */
export default function SubscriptionFinder({ found, subs, categories, onDone, onCancel }: {
  found: SubscriptionCandidate[]
  subs: Subscription[]
  categories: Category[]
  onDone: (message: string) => void
  onCancel: () => void
}) {
  const [ticked, setTicked] = useState<Record<number, boolean>>({})
  const [names, setNames] = useState<Record<number, string>>({})
  const [picked, setPicked] = useState<Record<number, string>>({})
  const [links, setLinks] = useState<Record<number, string>>({})
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const linkOf = (c: SubscriptionCandidate, i: number) => links[i] ?? c.subscription_id ?? ''
  const count = found.filter((_, i) => ticked[i]).length

  const save = async () => {
    setBusy(true)
    setError('')
    try {
      const choices = found.flatMap((c, i) => ticked[i] ? [{
        expense_ids: c.charges.map((e) => e.id), name: names[i] ?? c.name, subscription_id: linkOf(c, i) || null,
        category_id: picked[i] ?? c.category_id,
      }] : [])
      const r = await api.post<{ subscriptions: number; expenses: number }>('/subscriptions/candidates/apply', { choices })
      onDone(`Saved ${r.subscriptions} ${r.subscriptions === 1 ? 'subscription' : 'subscriptions'} and marked ${r.expenses} ${r.expenses === 1 ? 'charge' : 'charges'}.`)
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }

  return (
    <section className="card" aria-label="Found subscriptions">
      <div className="flex items-start justify-between gap-3">
        <h2 className="font-semibold">
          {found.length ? `${found.length} possible ${found.length === 1 ? 'subscription' : 'subscriptions'}` : 'No new subscriptions found'}
        </h2>
        <button onClick={onCancel} className="text-sm text-indigo-700 underline">Close</button>
      </div>
      <p className="text-sm text-gray-600">
        {found.length
          ? 'Tick the ones that are right. Nothing is saved before that. Their charges stay where they are and get a tag.'
          : 'A subscription shows up after two charges a month or a year apart. If you pay by card, connect iMessage or upload the card statements too, on the Statements page.'}
      </p>
      <ul className="divide-y divide-gray-100">
        {found.map((c, i) => (
          <li key={c.charges[0].id} className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-2 py-3 sm:grid-cols-[auto_1fr_15rem]">
            <input type="checkbox" checked={!!ticked[i]} aria-label={`${c.name} is a subscription`} className="mt-1 h-4 w-4"
                   onChange={(e) => setTicked({ ...ticked, [i]: e.target.checked })} />
            <div className="min-w-0">
              <p className="break-words text-sm font-medium">{c.name}</p>
              <p className="text-sm">{baht(c.amount)} {c.billing_cycle === 'yearly' ? 'a year' : 'a month'}</p>
              <p className="text-xs text-gray-600">
                {c.charges.length} {c.charges.length === 1 ? 'charge' : 'charges'}: {c.charges.map((e) => `${shortDate(e.date)} ${e.date.slice(0, 4)} ${baht(e.amount)}`).join(', ')}
              </p>
              {c.new && <p className="text-xs text-gray-600">Too new to tell: the next charge is not due yet. Tick it if you subscribed, and give it a name.</p>}
              {c.ended && <p className="text-xs font-medium text-amber-800">It may have ended: the next charge did not come. It is saved as paused.</p>}
            </div>
            <div className="col-start-2 space-y-2 sm:col-start-auto">
              <select aria-label={`Where to save ${c.name}`} value={linkOf(c, i)} className="form-input"
                      onChange={(e) => setLinks({ ...links, [i]: e.target.value })}>
                <option value="">New subscription</option>
                {subs.map((s) => <option key={s.id} value={s.id}>Same as {s.name}</option>)}
              </select>
              {!linkOf(c, i) && (
                <>
                  <input aria-label={`Name for ${c.name}`} value={names[i] ?? c.name} className="form-input"
                         onChange={(e) => setNames({ ...names, [i]: e.target.value })} />
                  <select aria-label={`Category for ${c.name}`} value={picked[i] ?? c.category_id ?? ''} className="form-input"
                          onChange={(e) => setPicked({ ...picked, [i]: e.target.value })}>
                    {!c.category_id && <option value="">— Select category —</option>}
                    {choices(categories).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
                  </select>
                </>
              )}
            </div>
          </li>
        ))}
      </ul>
      {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
      {found.length > 0 && (
        <button onClick={save} disabled={busy || !count} className="btn btn-primary mt-3">{busy ? 'Saving…' : `Save ${count}`}</button>
      )}
    </section>
  )
}
