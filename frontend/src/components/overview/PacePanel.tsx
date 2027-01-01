'use client'
import { Line } from 'react-chartjs-2'
import { CategoryScale, Chart as ChartJS, LinearScale, LineElement, PointElement, Tooltip } from 'chart.js'
import { Overview } from '@/lib/types'
import { baht, fmt, shortDate } from '@/lib/utils'

ChartJS.register(CategoryScale, LinearScale, LineElement, PointElement, Tooltip)

const NOW = '#257de0'
const BEFORE = '#8a8a8a'

export default function PacePanel({ data: d }: { data: Overview }) {
  const diff = d.spent - d.previous_same_day
  const hasPrevious = d.previous_spent > 0
  const dayLabel = (day: number) => {
    const date = new Date(`${d.start}T00:00:00`)
    date.setDate(date.getDate() + day - 1)
    return shortDate(`${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`)
  }
  const endDot = (last: number) => (c: { dataIndex: number }) => (c.dataIndex === last ? 5 : 0)
  const lastBefore = d.pace.findLastIndex((p) => p.previous !== null)

  return (
    <section className="card">
      <h2 className="text-lg font-semibold">
        {!hasPrevious
          ? 'Spending day by day through the month'
          : Math.abs(diff) < 1
            ? 'You are spending at the same pace as last month'
            : `By day ${d.through_day} you had spent ${baht(Math.abs(diff))} ${diff > 0 ? 'more' : 'less'} than last month`}
      </h2>
      <div className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-sm text-gray-600">
        <span className="flex items-center gap-2">
          <span className="h-0.5 w-5" style={{ background: NOW }} /> This month: {baht(d.spent)}
        </span>
        {hasPrevious && (
          <span className="flex items-center gap-2">
            <span className="h-0.5 w-5" style={{ background: BEFORE }} /> Last month: {baht(d.previous_same_day)}
            {d.through_day < d.days && ` by the same day, ${baht(d.previous_spent)} in all`}
          </span>
        )}
      </div>
      <div className="mt-3 h-56">
        <Line
          aria-label="Running total of spending by day of the month, this month against the last one"
          data={{
            labels: d.pace.map((p) => p.day),
            datasets: [
              { label: 'This month', data: d.pace.map((p) => p.current), borderColor: NOW, backgroundColor: NOW,
                borderWidth: 2, pointRadius: endDot(d.through_day - 1), pointHoverRadius: 5, pointBorderColor: '#fff', pointBorderWidth: 2 },
              ...(hasPrevious ? [{ label: 'Last month', data: d.pace.map((p) => p.previous), borderColor: BEFORE,
                backgroundColor: BEFORE, borderWidth: 2, pointRadius: endDot(lastBefore), pointHoverRadius: 5,
                pointBorderColor: '#fff', pointBorderWidth: 2 }] : []),
            ],
          }}
          options={{
            responsive: true, maintainAspectRatio: false, animation: false,
            interaction: { mode: 'index', intersect: false },
            plugins: {
              legend: { display: false },
              tooltip: { callbacks: {
                title: (items) => `Day ${items[0].label} (${dayLabel(Number(items[0].label))})`,
                label: (item) => ` ${item.dataset.label}: ${baht(Number(item.raw))}`,
              } },
            },
            scales: {
              x: { grid: { display: false }, border: { color: '#d9d9d9' }, title: { display: true, text: 'Day of the month' },
                   ticks: { maxTicksLimit: 8, maxRotation: 0 } },
              y: { beginAtZero: true, border: { display: false }, grid: { color: '#ececec' },
                   ticks: { maxTicksLimit: 5, callback: (v) => (Number(v) >= 1000 ? `${fmt(Number(v) / 1000)}K` : v) } },
            },
          }}
        />
      </div>
      {d.sources.some((s) => s.doc_type === 'credit_card' && s.covered_days > 0) && (
        <p className="mt-2 text-xs text-gray-600">Card purchases from {shortDate(d.card_start)} until the month began stand on day 1.</p>
      )}
    </section>
  )
}
