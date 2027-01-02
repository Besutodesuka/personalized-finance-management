'use client'
import { Doughnut, Bar } from 'react-chartjs-2'
import { ArcElement, BarElement, CategoryScale, Chart as ChartJS, Legend, LinearScale, Tooltip } from 'chart.js'
import { Category, Dashboard, Wallet } from '@/lib/types'
import { baht, monthName, today } from '@/lib/utils'
import { TAGS } from '@/components/ExpenseForm'
import CardTag from '@/components/CardTag'
import WalletTag from '@/components/WalletTag'

ChartJS.register(ArcElement, Tooltip, Legend, CategoryScale, LinearScale, BarElement)

/** Today, and the totals of the month. */
export function MonthSummary({ d, onAdd }: { d: Dashboard; onAdd: () => void }) {
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl bg-indigo-600 p-6 text-white">
        <div>
          <h2 className="text-lg font-semibold opacity-80">Today · {today()}</h2>
          <div className="mt-1 text-4xl font-bold">{baht(d.today_spent)}</div>
          <div className="mt-1 text-sm opacity-80">
            {d.today_count} transaction{d.today_count !== 1 ? 's' : ''} today
          </div>
        </div>
        <button className="btn bg-white/20 text-white hover:bg-white/30" onClick={onAdd}>+ Add expense</button>
      </div>

      <div className="grid grid-cols-2 gap-4 md:grid-cols-3">
        {[
          {
            label: 'Monthly limit', value: baht(d.total_budget), cls: '',
            note: !d.salary_month ? 'All wallet limits together. It becomes your salary when one is in the app.'
              : `${d.salary_month === d.month ? 'Your salary' : `Your salary of ${monthName(d.salary_month)}, until the one of ${monthName(d.month)} is in the app`}. `
                + `The wallets take ${Math.round((d.wallet_limits / d.total_budget) * 100)}% of it.`,
          },
          { label: 'Spent', value: baht(d.total_spent), cls: 'text-red-600' },
          { label: 'Remaining', value: baht(d.total_remaining), cls: d.total_remaining >= 0 ? 'text-emerald-600' : 'text-red-600' },
          { label: 'Daily average', value: baht(d.daily_average), cls: '' },
          { label: 'Subscriptions', value: baht(d.subscription_total), cls: 'text-amber-600' },
          { label: 'Unexpected', value: `${d.unexpected_count} events`, cls: '' },
        ].map(({ label, value, cls, note }) => (
          <div key={label} className="stat-card">
            <div className="text-sm text-gray-600">{label}</div>
            <div className={`mt-1 text-xl font-bold ${cls}`}>{value}</div>
            {note && <p className="mt-1 text-xs text-gray-600">{note}</p>}
          </div>
        ))}
      </div>
    </>
  )
}

/** The charts, subscriptions and newest expenses of the month. */
export function MonthDetails({ d, wallets, categories }: { d: Dashboard; wallets: Wallet[]; categories: Category[] }) {
  const anySpent = d.wallet_breakdown.some((wb) => wb.spent > 0)
  const walletTag = (id: string) => <WalletTag wallet={wallets.find((w) => w.id === id)} />

  return (
    <>
      <div className="grid gap-6 md:grid-cols-2">
        <div className="card flex flex-col">
          <h2 className="mb-4 text-lg font-semibold">{anySpent ? 'Spending by wallet' : 'Limits by wallet'}</h2>
          <div className="flex flex-1 items-center justify-center">
            <Doughnut
              data={{
                labels: d.wallet_breakdown.map((wb) => wb.wallet.name),
                datasets: [{
                  data: d.wallet_breakdown.map((wb) => (anySpent ? wb.spent : wb.budget)),
                  backgroundColor: d.wallet_breakdown.map((wb) => wb.wallet.color + (anySpent ? 'dd' : '44')),
                  borderWidth: 2,
                  borderColor: '#fff',
                }],
              }}
              options={{ responsive: true, plugins: { legend: { position: 'bottom' } } }}
            />
          </div>
        </div>

        <div className="card">
          <h2 className="mb-4 text-lg font-semibold">Daily spending <span className="badge">{d.month}</span></h2>
          {d.daily_chart.length ? (
            <Bar
              data={{
                labels: d.daily_chart.map((x) => x.date.slice(8)),
                datasets: [{
                  label: 'Daily spending (฿)',
                  data: d.daily_chart.map((x) => x.amount),
                  backgroundColor: '#6366f144',
                  borderColor: '#6366f1',
                  borderWidth: 1,
                  borderRadius: 4,
                }],
              }}
              options={{
                responsive: true,
                plugins: { legend: { display: false } },
                scales: { y: { beginAtZero: true, ticks: { callback: (v) => '฿' + Number(v).toLocaleString() } } },
              }}
            />
          ) : <p className="text-sm text-gray-600">No expenses this month</p>}
        </div>
      </div>

      <div className="grid items-start gap-6 md:grid-cols-2">
        <div className="card">
          <h2 className="mb-4 text-lg font-semibold">
            Active subscriptions <span className="badge">{baht(d.subscription_total)}/mo</span>
          </h2>
          {d.active_subscriptions.length ? d.active_subscriptions.map((s) => (
            <div key={s.id} className="list-item">
              <div>
                <div className="text-sm font-medium">{s.name}{s.on_card && <CardTag />}</div>
                <div className="mt-0.5 text-xs text-gray-600">
                  {s.billing_cycle === 'yearly' ? 'Yearly' : `Day ${s.billing_day}`} · {categories.find((c) => c.id === s.category_id)?.name ?? 'No category'}
                </div>
              </div>
              <div className="text-sm font-semibold">{baht(s.amount)}{s.billing_cycle === 'yearly' ? '/yr' : ''}</div>
            </div>
          )) : <p className="text-sm text-gray-600">No subscriptions</p>}
        </div>

        <div className="card">
          <h2 className="mb-4 text-lg font-semibold">Recent expenses</h2>
          {d.recent_expenses.length ? d.recent_expenses.map((e) => (
            <div key={e.id} className="list-item">
              <div>
                <div className="text-sm font-medium">
                  {e.description}{e.on_card && <CardTag />}{' '}
                  {e.type && (
                    <span className={`type-tag ${e.type === 'unexpected' ? 'bg-amber-50 text-amber-800' : 'bg-indigo-50 text-indigo-700'}`}>
                      {TAGS[e.type]}
                    </span>
                  )}
                </div>
                <div className="mt-0.5 text-xs text-gray-600">
                  {e.date} · {categories.find((c) => c.id === e.category_id)?.name ?? '—'} · {walletTag(e.wallet_id)}
                </div>
              </div>
              <div className="text-sm font-semibold">{baht(e.amount)}</div>
            </div>
          )) : <p className="text-sm text-gray-600">No expenses this month</p>}
        </div>
      </div>
    </>
  )
}
