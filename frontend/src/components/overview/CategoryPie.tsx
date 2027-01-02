'use client'
import { Pie } from 'react-chartjs-2'
import { ArcElement, Chart as ChartJS, Tooltip } from 'chart.js'
import { Overview } from '@/lib/types'
import { baht } from '@/lib/utils'

ChartJS.register(ArcElement, Tooltip)

// In this order, neighbours stay apart for colour-blind eyes too. An eighth slice would need the red that means "over the limit".
const COLORS = ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17', '#6a4ce2']
const REST = '#9ca3af'

export default function CategoryPie({ items }: { items: Overview['by_category'] }) {
  const spent = items.filter((i) => i.amount > 0)
  if (!spent.length) return null
  const total = spent.reduce((sum, i) => sum + i.amount, 0)
  const rest = spent.length > COLORS.length + 1 ? spent.slice(COLORS.length) : []
  const slices = [
    ...spent.slice(0, spent.length - rest.length).map((i, n) => ({ ...i, color: COLORS[n] ?? REST })),
    ...(rest.length ? [{ category: `Other (${rest.length})`, amount: rest.reduce((sum, i) => sum + i.amount, 0), color: REST }] : []),
  ]
  const share = (n: number) => `${n / total < 0.01 ? '<1' : Math.round((n / total) * 100)}%`
  const row = (name: string, amount: number, color?: string) => (
    <li key={name} className="flex items-baseline gap-2 py-1 text-sm">
      <span aria-hidden className="h-3 w-3 shrink-0 translate-y-0.5 rounded-sm" style={{ background: color }} />
      <span className="min-w-0 flex-1 break-words">{name}</span>
      <span className="tabular-nums">{baht(amount)}</span>
      <span className="w-10 text-right tabular-nums text-gray-600">{share(amount)}</span>
    </li>
  )

  return (
    <section className="card">
      <h2 className="text-lg font-semibold">Spending by category</h2>
      <div className="mt-3 grid items-center gap-5 sm:grid-cols-[15rem_1fr]">
        <div className="mx-auto w-full max-w-[15rem]">
          <Pie
            role="img"
            aria-label={`Pie chart: ${slices.map((s) => `${s.category} ${share(s.amount)}`).join(', ')}`}
            data={{
              labels: slices.map((s) => s.category),
              datasets: [{ data: slices.map((s) => s.amount), backgroundColor: slices.map((s) => s.color), borderColor: '#fff', borderWidth: 2 }],
            }}
            options={{ plugins: { tooltip: { callbacks: { label: (c) => ` ${baht(Number(c.raw))}, ${share(Number(c.raw))}` } } } }}
          />
        </div>
        <div>
          <ul>{slices.map((s) => row(s.category, s.amount, s.color))}</ul>
          {rest.length > 0 && (
            <details className="text-sm">
              <summary className="cursor-pointer py-1 text-indigo-700">What is in Other</summary>
              <ul>{rest.map((i) => row(i.category, i.amount))}</ul>
            </details>
          )}
        </div>
      </div>
    </section>
  )
}
