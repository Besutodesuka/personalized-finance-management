'use client'
import { Line } from 'react-chartjs-2'
import { CategoryScale, Chart as ChartJS, LinearScale, LineElement, PointElement, Tooltip } from 'chart.js'
import { Subscription } from '@/lib/types'
import { baht, monthName, shiftMonth, today } from '@/lib/utils'

ChartJS.register(CategoryScale, LinearScale, LineElement, PointElement, Tooltip)

const BLUE = '#257de0'

/** What was charged in each month. The running month is apart: its charges are still coming, so a line would always drop. */
export function chargedByMonth(subs: Subscription[]) {
  const now = today().slice(0, 7)
  const first = subs.flatMap((s) => Object.keys(s.history?.by_month ?? {})).sort()[0]
  const total = (m: string) => subs.reduce((sum, s) => sum + (s.history?.by_month[m] ?? 0), 0)
  const finished: { month: string; amount: number }[] = []
  for (let m = shiftMonth(now, -12); m < now; m = shiftMonth(m, 1)) if (first && m >= first) finished.push({ month: m, amount: total(m) })
  return { any: !!first, finished, now: { month: now, amount: total(now) } }
}

export default function SubscriptionTrend({ subs }: { subs: Subscription[] }) {
  const { any, finished, now } = chargedByMonth(subs)
  if (!any) return null
  const [before, last] = [finished.at(-2), finished.at(-1)]
  const diff = last && before ? last.amount - before.amount : 0
  const unknown = finished.filter(({ month }) => subs.some((s) => s.history?.no_statement.some((d) => d.startsWith(month))))

  return (
    <section className="card">
      <h2 className="text-lg font-semibold">
        {!last ? 'Subscriptions in each month'
          : !before ? `Subscriptions cost ${baht(last.amount)} in ${monthName(last.month)}`
            : Math.abs(diff) < 1 ? `Subscriptions cost the same in ${monthName(last.month)} as the month before: ${baht(last.amount)}`
              : `Subscriptions went ${diff > 0 ? 'up' : 'down'} by ${baht(Math.abs(diff))} in ${monthName(last.month)}, to ${baht(last.amount)}`}
      </h2>
      {finished.length > 0 && (
        <div className="mt-3 h-52">
          <Line
            role="img"
            aria-label={`Charged in each month: ${finished.map((m) => `${monthName(m.month)} ${baht(m.amount)}`).join(', ')}`}
            data={{
              labels: finished.map((m) => monthName(m.month)),
              datasets: [{ data: finished.map((m) => m.amount), borderColor: BLUE, backgroundColor: BLUE, borderWidth: 2,
                pointRadius: 4, pointHoverRadius: 6, pointBorderColor: '#fff', pointBorderWidth: 2 }],
            }}
            options={{
              responsive: true, maintainAspectRatio: false, animation: false,
              interaction: { mode: 'index', intersect: false },
              plugins: { legend: { display: false }, tooltip: { callbacks: {
                label: (c) => ` ${baht(Number(c.raw))} in all`,
                afterBody: ([c]) => subs.flatMap((s) => {
                  const paid = s.history?.by_month[finished[c.dataIndex].month]
                  return paid ? [`${s.name}: ${baht(paid)}`] : []
                }),
              } } },
              scales: {
                x: { offset: true, grid: { display: false }, border: { color: '#d9d9d9' }, ticks: { maxTicksLimit: 6, maxRotation: 0 } },
                y: { beginAtZero: true, border: { display: false }, grid: { color: '#ececec' }, ticks: { maxTicksLimit: 5, callback: (v) => baht(Number(v)) } },
              },
            }}
          />
        </div>
      )}
      <p className="mt-2 text-sm text-gray-600">{monthName(now.month)} so far: {baht(now.amount)}. {finished.length === 0 ? 'The line starts when this month is over.' : 'It joins the line when the month is over.'}</p>
      {unknown.length > 0 && (
        <p className="mt-1 text-sm text-amber-800">Incomplete, a statement is missing: {unknown.map((m) => monthName(m.month)).join(', ')}</p>
      )}
    </section>
  )
}
