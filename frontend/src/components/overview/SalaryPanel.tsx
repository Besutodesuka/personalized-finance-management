'use client'
import { useState } from 'react'
import { api } from '@/lib/api'
import { Income, Overview } from '@/lib/types'
import { baht, monthName, shiftMonth, shortDate } from '@/lib/utils'

const LABELS: Record<string, string> = {
  parents: 'Parents',
  savings: 'Emergency fund and savings',
  investment: 'Investment',
  card: 'Credit card and own accounts',
  other: 'Spent straight from the bank',
  left: 'Not moved or spent',
}

export default function SalaryPanel({ salary, onMove }: { salary: Overview['salary']; onMove: (round: string) => void }) {
  const [error, setError] = useState('')
  if (!salary.income) return null
  const move = async (row: Income, for_month: string) => {
    setError('')
    try {
      await api.put(`/income/${row.id}`, { ...row, for_month })
      onMove(for_month)
    } catch (e) {
      setError((e as Error).message)
    }
  }
  const widest = Math.max(...salary.items.map((i) => Math.abs(i.amount)), 1)
  const saved = salary.items.filter((i) => i.key === 'savings' || i.key === 'investment').reduce((s, i) => s + i.amount, 0)
  const share = (n: number) => `${Math.round((n / salary.income) * 100)}%`

  return (
    <section className="card">
      <h2 className="text-lg font-semibold">You put {share(saved)} of your salary into savings and investment</h2>
      <p className="mt-1 text-sm text-gray-600">Where the {baht(salary.income)} salary went, seen from the bank account</p>
      <ul className="mt-3 space-y-2">
        {salary.received.map((r) => (
          <li key={r.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
            <label htmlFor={`salary-${r.id}`}>{baht(r.amount)} received on {shortDate(r.date)} is the salary for</label>
            <select id={`salary-${r.id}`} value={r.for_month!} onChange={(e) => move(r, e.target.value)} className="form-input !w-auto">
              {[...new Set([-1, 0, 1, 2].map((by) => shiftMonth(r.date.slice(0, 7), by)).concat(r.for_month!))].sort().map((m) => (
                <option key={m} value={m}>{monthName(m, 'long')}</option>
              ))}
            </select>
          </li>
        ))}
      </ul>
      {error && <p role="alert" className="mt-2 text-sm text-red-700">Could not move the salary: {error}</p>}
      <ul className="mt-3 space-y-3">
        {salary.items.map((i) => (
          <li key={i.key}>
            <div className="flex justify-between gap-3 text-sm">
              <span>{i.key === 'left' && i.amount < 0 ? 'More went out than the salary' : LABELS[i.key]}</span>
              <span className="whitespace-nowrap tabular-nums"><b>{baht(i.amount)}</b> <span className="text-gray-600">{share(i.amount)}</span></span>
            </div>
            <div className="mt-1 h-3">
              <div className={`h-full rounded-r ${i.key === 'left' ? 'bg-gray-300' : 'bg-[#257de0]'}`}
                   style={{ width: `${(Math.abs(i.amount) / widest) * 100}%` }} />
            </div>
          </li>
        ))}
      </ul>
    </section>
  )
}
