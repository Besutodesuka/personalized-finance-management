'use client'
import { useState } from 'react'
import { api } from '@/lib/api'
import { Installment } from '@/lib/types'
import { baht, monthName } from '@/lib/utils'

export default function InstallmentPanel({ plans, onChange }: { plans: Installment[]; onChange: () => void }) {
  const [editing, setEditing] = useState<string | null>(null)
  const [error, setError] = useState('')
  if (!plans.length) return null
  const active = plans.filter((p) => p.status === 'active')
  const left = active.reduce((sum, p) => sum + (p.remaining_amount ?? 0), 0)

  const save = async (e: React.FormEvent<HTMLFormElement>, key: string) => {
    e.preventDefault()
    const label = String(new FormData(e.currentTarget).get('label'))
    try {
      await api.put('/overview/installments', { key, label })
      setEditing(null)
      setError('')
      onChange()
    } catch (err) {
      setError((err as Error).message)
    }
  }

  return (
    <section className="card">
      <h2 className="text-lg font-semibold">
        {active.length
          ? `${active.length} installment plan${active.length > 1 ? 's' : ''} running, ${baht(left)} still to pay`
          : 'All installment plans are finished'}
      </h2>
      {error && <p role="alert" className="mt-2 text-sm text-red-700">{error}</p>}
      <ul className="mt-3 divide-y divide-gray-100">
        {plans.map((p) => (
          <li key={p.key} className="py-3">
            {editing === p.key ? (
              <form onSubmit={(e) => save(e, p.key)} className="flex gap-2">
                <input name="label" aria-label="Product name" defaultValue={p.label} autoFocus className="form-input" />
                <button className="btn btn-primary">Save</button>
              </form>
            ) : (
              <div className="flex items-baseline justify-between gap-3">
                <span className="min-w-0 break-words text-sm font-medium">
                  {p.label}{' '}
                  <button onClick={() => setEditing(p.key)} className="text-xs font-normal text-indigo-700 underline">
                    {p.named ? 'rename' : 'name the product'}
                  </button>
                </span>
                <span className="whitespace-nowrap text-sm font-semibold tabular-nums">{baht(p.monthly)} / month</span>
              </div>
            )}
            {p.no !== null && p.total !== null && (
              <div className="mt-2 h-2 overflow-hidden rounded-full bg-gray-100" role="img" aria-label={`${p.no} of ${p.total} paid`}>
                <div className={`h-full rounded-full ${p.status === 'finished' ? 'bg-emerald-600' : 'bg-[#f47230]'}`}
                     style={{ width: `${(p.no / p.total) * 100}%` }} />
              </div>
            )}
            <p className="mt-1 text-xs text-gray-600">
              {p.no === null || p.total === null
                ? 'The statement does not print which installment this is.'
                : p.status === 'finished'
                  ? `✓ Finished: ${p.no} of ${p.total} billed, the last one in ${monthName(p.last_billed)}`
                  : `${p.no} of ${p.total} billed. ${baht(p.remaining_amount ?? 0)} to go, ends ${monthName(p.ends!)}`}
              {p.status === 'stopped' && `. Not on the latest bill (last seen ${monthName(p.last_billed)})`}
            </p>
          </li>
        ))}
      </ul>
    </section>
  )
}
