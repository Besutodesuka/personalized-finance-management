'use client'
import { Bar } from 'react-chartjs-2'
import { BarElement, CategoryScale, Chart as ChartJS, LinearScale, Tooltip } from 'chart.js'
import { CashFlow } from '@/lib/types'
import { baht, fmt, monthName } from '@/lib/utils'

ChartJS.register(CategoryScale, LinearScale, BarElement, Tooltip)

const SERIES = [
  { label: 'Money in', color: '#257de0', stack: 'in', of: (f: CashFlow) => f.salary + f.other_in },
  { label: 'Spent from the bank', color: '#f47230', stack: 'out', of: (f: CashFlow) => f.spent },
  { label: 'Saved and invested', color: '#00b894', stack: 'out', of: (f: CashFlow) => f.saved },
  { label: 'Card payment and own accounts', color: '#ec4647', stack: 'out', of: (f: CashFlow) => f.card },
]

export default function CashFlowPanel({ flow, month }: { flow: CashFlow[]; month: string }) {
  const now = flow.find((f) => f.month === month)
  if (!now) return null

  return (
    <section className="card">
      <h2 className="text-lg font-semibold">
        {now.left >= 0 ? `${baht(now.left)} more came in than went out` : `${baht(-now.left)} more went out than came in`}
      </h2>
      <p className="mt-1 text-sm text-gray-600">
        Cash flow of the bank account. Card purchases are not in it, because the card payment pays them.
        {!now.salary && ` No salary counts for ${monthName(month, 'long')} yet.`}
      </p>
      <ul className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-sm text-gray-600">
        {SERIES.map((s) => (
          <li key={s.label} className="flex items-center gap-2">
            <span className="h-2.5 w-2.5 rounded-sm" style={{ background: s.color }} /> {s.label}: {baht(s.of(now))}
          </li>
        ))}
      </ul>
      <div className="mt-3 h-56">
        <Bar
          aria-label="Money in against money out for each month. The table below has the numbers."
          data={{
            labels: flow.map((f) => monthName(f.month)),
            datasets: SERIES.map((s) => ({
              label: s.label, stack: s.stack, data: flow.map(s.of), backgroundColor: s.color,
              borderColor: '#fff', borderWidth: { top: 2 }, borderSkipped: false, maxBarThickness: 36,
            })),
          }}
          options={{
            responsive: true, maintainAspectRatio: false, animation: false,
            interaction: { mode: 'index', intersect: false },
            plugins: { legend: { display: false }, tooltip: { callbacks: { label: (i) => ` ${i.dataset.label}: ${baht(Number(i.raw))}` } } },
            scales: {
              x: { stacked: true, grid: { display: false }, border: { color: '#d9d9d9' } },
              y: { stacked: true, border: { display: false }, grid: { color: '#ececec' },
                   ticks: { maxTicksLimit: 5, callback: (v) => (Math.abs(Number(v)) >= 1000 ? `${fmt(Number(v) / 1000)}K` : v) } },
            },
          }}
        />
      </div>
      <details className="mt-3 text-sm">
        <summary className="cursor-pointer text-indigo-700">Show the numbers</summary>
        <div className="overflow-x-auto">
          <table className="mt-2 w-full text-right tabular-nums">
            <thead className="text-gray-600">
              <tr>{['Month', 'Salary', 'Other in', 'Spent', 'Saved', 'Card', 'Left'].map((h) => (
                <th key={h} className="whitespace-nowrap py-1 pl-3 font-medium first:pl-0 first:text-left">{h}</th>))}</tr>
            </thead>
            <tbody>
              {flow.map((f) => (
                <tr key={f.month} className={f.month === month ? 'font-semibold' : ''}>
                  <th scope="row" className="whitespace-nowrap py-1 text-left font-[inherit]">{monthName(f.month)}</th>
                  {[f.salary, f.other_in, f.spent, f.saved, f.card, f.left].map((n, i) => <td key={i} className="py-1 pl-3">{baht(n)}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </section>
  )
}
