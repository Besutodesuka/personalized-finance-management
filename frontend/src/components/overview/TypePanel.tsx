'use client'
import { useState } from 'react'
import CardTag from '@/components/CardTag'
import { TypeSpend } from '@/lib/types'
import { baht } from '@/lib/utils'

export default function TypePanel({ types, compare }: { types: TypeSpend[]; compare: boolean }) {
  const [open, setOpen] = useState<string | null>(null)
  const widest = Math.max(...types.flatMap((t) => [t.amount, t.previous]), 1)
  const width = (n: number) => `${(Math.max(n, 0) / widest) * 100}%`
  const known = types.filter((t) => t.type !== 'Uncategorized')
  const change = [...known].sort((a, b) => Math.abs(b.amount - b.previous) - Math.abs(a.amount - a.previous))[0]
  const delta = change ? change.amount - change.previous : 0
  const unsorted = types.find((t) => t.type === 'Uncategorized')?.amount ?? 0

  return (
    <section className="card">
      <h2 className="text-lg font-semibold">
        {compare && Math.abs(delta) >= 1
          ? `${change.type} changed the most: ${baht(Math.abs(delta))} ${delta > 0 ? 'more' : 'less'} than last month`
          : known[0] ? `Most went to ${known[0].type}` : 'What the money went to'}
      </h2>
      {compare && (
        <div className="mt-2 flex gap-5 text-sm text-gray-600">
          <span className="flex items-center gap-2"><span className="h-2.5 w-4 rounded-sm bg-[#257de0]" /> This month</span>
          <span className="flex items-center gap-2"><span className="h-4 w-0.5 bg-gray-800" /> Last month, same days</span>
        </div>
      )}
      <ul className="mt-3">
        {types.map((t) => {
          const d = t.amount - t.previous
          return (
            <li key={t.type}>
              <button
                onClick={() => setOpen(open === t.type ? null : t.type)}
                aria-expanded={open === t.type}
                className="grid w-full grid-cols-[1fr_auto] items-center gap-x-3 gap-y-1 rounded-lg px-2 py-2 text-left hover:bg-gray-50 sm:grid-cols-[8.5rem_1fr_5rem_6rem]"
              >
                <span className="text-sm font-medium">
                  <span aria-hidden className="mr-1 inline-block w-3 text-gray-400">{open === t.type ? '▾' : '▸'}</span>{t.type}
                </span>
                <span className="relative order-last col-span-2 h-4 sm:order-none sm:col-span-1"
                      title={`${t.type}: ${baht(t.amount)} this month, ${baht(t.previous)} last month`}>
                  <span className="absolute inset-y-0.5 left-0 rounded-r bg-[#257de0]" style={{ width: width(t.amount) }} />
                  {compare && <span className="absolute inset-y-0 w-0.5 bg-gray-800" style={{ left: `calc(${width(t.previous)} - 1px)` }} />}
                </span>
                <span className="text-right text-sm font-semibold tabular-nums">{baht(t.amount)}</span>
                {compare && (
                  <span className="hidden text-right text-sm tabular-nums text-gray-600 sm:block">
                    {Math.abs(d) < 1 ? 'same' : `${d > 0 ? '▲' : '▼'} ${baht(Math.abs(d))}`}
                  </span>
                )}
              </button>
              {open === t.type && (
                <ul className="mb-2 ml-7 mr-2 border-l border-gray-200 pl-3 text-sm text-gray-600">
                  {t.top.map((x) => (
                    <li key={`${x.description}${x.on_card}`} className="flex justify-between gap-3 py-1">
                      <span className="min-w-0 break-words">{x.description}{x.on_card && <CardTag />}</span>
                      <span className="tabular-nums">{baht(x.amount)}</span>
                    </li>
                  ))}
                  {t.top.length === 0 && <li className="py-1">Nothing this month</li>}
                </ul>
              )}
            </li>
          )
        })}
      </ul>
      {unsorted > 0 && (
        <p className="mt-3 text-sm text-gray-600">
          {baht(unsorted)} has no category yet. Set it on the <a className="text-indigo-700 underline" href="/expenses">Expenses</a> page.
        </p>
      )}
    </section>
  )
}
