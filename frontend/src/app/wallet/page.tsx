'use client'
import { useState, useEffect, useCallback } from 'react'
import { api } from '@/lib/api'
import { Category, Dashboard, MasterWallet, Wallet } from '@/lib/types'
import { baht, fmt, monthName, pct, today } from '@/lib/utils'
import { useScreen } from '@/lib/screen'
import ExpenseForm from '@/components/ExpenseForm'
import LimitNotice from '@/components/LimitNotice'
import Modal from '@/components/Modal'
import { MonthDetails, MonthSummary } from '@/components/wallet/MonthPanels'

const TAG_COLORS = {
  daily: 'bg-emerald-50 text-emerald-800',
  subscription: 'bg-indigo-50 text-indigo-700',
  unexpected: 'bg-amber-50 text-amber-800',
}

type Form =
  | { kind: 'wallet'; wallet?: Wallet }
  | { kind: 'category'; cat?: Category }
  | { kind: 'contents'; wallet: Wallet }

export default function WalletPage() {
  const [wallets, setWallets] = useState<Wallet[]>([])
  const [categories, setCategories] = useState<Category[]>([])
  const [dashboard, setDashboard] = useState<Dashboard | null>(null)
  const [master, setMaster] = useState<MasterWallet | null>(null)
  const [month, setMonth] = useState(today().slice(0, 7))
  const [form, setForm] = useState<Form | null>(null)
  const [formError, setFormError] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [adding, setAdding] = useState(false)
  const [editLimit, setEditLimit] = useState<{ id: string; percent: boolean } | null>(null)

  const load = useCallback(async (m: string) => {
    try {
      const [w, c, d, mw] = await Promise.all([
        api.get<Wallet[]>('/wallets'),
        api.get<Category[]>('/categories'),
        api.get<Dashboard>(`/dashboard?month=${m}`),
        api.get<MasterWallet>('/master-wallet'),
      ])
      setWallets(w)
      setCategories(c)
      setDashboard(d)
      setMaster(mw)
    } catch (e) {
      setError((e as Error).message)
    }
  }, [])

  useEffect(() => { load(month) }, [month, load])

  const board = (id: string) => dashboard?.wallet_breakdown.find((x) => x.wallet.id === id)
  const categorySpent = (id: string) => dashboard?.category_breakdown.find((x) => x.category_id === id)?.spent ?? 0
  const orphans = categories.filter((c) => !wallets.some((w) => w.id === c.wallet_id))

  useScreen({
    page: 'wallet',
    title: `Wallet, ${monthName(month, 'long')}`,
    filters: { month },
    rows: [
      ...wallets.map((w) => ({ id: w.id, kind: 'wallet', name: w.name, spent: board(w.id)?.spent ?? 0, limit: board(w.id)?.budget || null, percent_of_salary: board(w.id)?.share ?? null })),
      ...categories.map((c) => ({ id: c.id, kind: 'category', name: c.name, spent: categorySpent(c.id), limit: c.budget })),
    ],
    totals: dashboard && master ? {
      master_balance: master.balance,
      monthly_limit: dashboard.total_budget,
      all_wallet_limits: dashboard.wallet_limits,
      total_spent: dashboard.total_spent,
      remaining: dashboard.total_remaining,
      daily_average: dashboard.daily_average,
      subscriptions: dashboard.subscription_total,
      unexpected_count: dashboard.unexpected_count,
    } : {},
  }, () => load(month))

  const formTitle = !form ? '' : form.kind === 'contents' ? `Categories in ${form.wallet.name}`
    : `${(form.kind === 'wallet' ? form.wallet : form.cat) ? 'Edit' : 'Add'} ${form.kind}`
  const open = (f: Form) => { setFormError(''); setBusy(false); setForm(f) }

  const submit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    if (!form) return
    const fd = new FormData(e.currentTarget)
    const text = (name: string) => fd.get(name) as string
    const [path, id, body] = form.kind === 'contents'
      ? ['/wallets', `${form.wallet.id}/categories`, { category_ids: fd.getAll('category') }]
      : form.kind === 'wallet'
      ? ['/wallets', form.wallet?.id, {
          name: text('name'), ...limitOf(parseFloat(text('budget')), text('unit') === 'percent'), icon: text('icon'), color: text('color'),
        }]
      : ['/categories', form.cat?.id, {
          name: text('name'), wallet_id: text('wallet_id'),
          budget: text('budget') ? parseFloat(text('budget')) : null, type: text('type') || null,
        }]
    setBusy(true)
    setFormError('')
    try {
      if (id) await api.put(`${path}/${id}`, body)
      else await api.post(path, body)
      setForm(null)
      load(month)
    } catch (err) {
      setFormError((err as Error).message)
      setBusy(false)
    }
  }

  const change = async (request: () => Promise<unknown>) => {
    setError('')
    try {
      await request()
      await load(month)
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const deleteWallet = (w: Wallet) => {
    if (!confirm(`Delete wallet "${w.name}"? Its expenses stay, without a wallet. Its categories move to "No wallet".`)) return
    change(() => api.del(`/wallets/${w.id}`))
  }

  const deleteCategory = (c: Category) => {
    if (!confirm(`Delete category "${c.name}"? Its expenses stay and become uncategorized.`)) return
    change(() => api.del(`/categories/${c.id}`))
  }

  /** A limit is an amount in baht, or a percent of the salary. */
  const limitOf = (n: number, percent: boolean) => percent && n ? { budget: 0, budget_percent: n } : { budget: n, budget_percent: null }

  const saveLimit = (w: Wallet, value: string, was: number, percent: boolean) => {
    setEditLimit(null)
    const n = parseFloat(value)
    if (isNaN(n) || n < 0 || n === was) return
    change(() => api.put(`/wallets/${w.id}`, { ...w, ...limitOf(n, percent) }))
  }

  const bar = (spent: number, limit: number, color: string, thin = false) => (
    <div className={`progress-bar ${thin ? '!h-1' : ''}`} aria-hidden>
      <div className="progress-fill" style={{ width: `${Math.max(0, pct(spent, limit))}%`, background: color }} />
    </div>
  )

  const left = (spent: number, limit: number) => (
    <span className={spent > limit ? 'font-medium text-red-600' : 'font-medium text-emerald-700'}>
      {spent > limit ? `Over the limit by ฿${fmt(spent - limit)}` : `฿${fmt(limit - spent)} left`}
    </span>
  )

  const categoryList = (items: Category[], color: string) => (
    <ul className="divide-y divide-gray-100">
      {items.map((c) => {
        const spent = categorySpent(c.id)
        return (
          <li key={c.id} className="flex items-start gap-3 py-2">
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-x-2 text-sm">
                <span className="font-medium break-words">{c.name}</span>
                {c.type && <span className={`type-tag capitalize ${TAG_COLORS[c.type]}`}>{c.type}</span>}
              </div>
              <div className="flex flex-wrap justify-between gap-x-3 text-xs text-gray-600">
                <span>Spent {baht(spent)}{c.budget != null && ` of ฿${fmt(c.budget)}`}</span>
                {c.budget != null && left(spent, c.budget)}
              </div>
              {c.budget != null && bar(spent, c.budget, color, true)}
            </div>
            <div className="flex gap-1">
              <button className="btn-icon" aria-label={`Edit category ${c.name}`} onClick={() => open({ kind: 'category', cat: c })}>✏️</button>
              <button className="btn-icon" aria-label={`Delete category ${c.name}`} onClick={() => deleteCategory(c)}>🗑️</button>
            </div>
          </li>
        )
      })}
    </ul>
  )

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold">Wallet</h1>
        <div className="flex flex-wrap items-center gap-2">
          <label htmlFor="month" className="sr-only">Month</label>
          <input id="month" type="month" value={month} onChange={(e) => e.target.value && setMonth(e.target.value)} className="form-input !w-auto" />
          <button className="btn btn-secondary" onClick={() => open({ kind: 'category' })}>+ Add category</button>
          <button className="btn btn-primary" onClick={() => open({ kind: 'wallet' })}>+ Add wallet</button>
        </div>
      </div>

      <LimitNotice items={dashboard?.over_limit} />
      {error && <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800">{error}</p>}
      {dashboard && !wallets.length && <p className="text-sm text-gray-600">No wallets yet</p>}

      {dashboard && <MonthSummary d={dashboard} onAdd={() => setAdding(true)} />}

      {master && (
        <section aria-label="Master Wallet" className="card border-2 border-indigo-200 bg-indigo-50/50 !p-4 sm:!p-6">
          <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
            <div className="max-w-prose">
              <h2 className="text-lg font-bold text-indigo-800">🏦 Master Wallet</h2>
              <p className="text-sm text-indigo-700">
                What your account held before your first bank statement, plus money in, minus money out.
                To change it, upload a bank statement, or add, edit or delete an item.
                Card purchases are not in it: the payment of the card bill is.
              </p>
            </div>
            <div className="text-3xl font-bold text-indigo-700">{baht(master.balance)}</div>
          </div>
          <dl className="mt-3 flex flex-wrap gap-x-6 gap-y-1 text-sm text-gray-700">
            {([
              ['At the start', master.opening],
              ['Money in', master.salary + master.other_in],
              ['Spent from the bank', master.spent],
              ['Saved and invested', master.saved],
              ['Card payment and own accounts', master.card],
            ] as const).map(([label, amount]) => (
              <div key={label} className="flex gap-1"><dt>{label}:</dt><dd className="font-medium">{baht(amount)}</dd></div>
            ))}
          </dl>
        </section>
      )}

      <div className="grid items-start gap-4 lg:grid-cols-2">
        {wallets.map((w) => {
          const { spent, budget, share } = board(w.id) ?? { spent: 0, budget: w.budget, share: null }
          const edit = (percent: boolean, label: string) => (
            <button
              className="font-medium text-gray-700 underline decoration-dotted hover:text-indigo-600"
              aria-label={`Change monthly limit of ${w.name}${percent ? ' in percent of the salary' : ''}, now ${label}`}
              onClick={() => setEditLimit({ id: w.id, percent })}
            >
              {label}
            </button>
          )
          const items = categories.filter((c) => c.wallet_id === w.id)
          return (
            <section key={w.id} aria-label={w.name} className="card !p-4 sm:!p-6" style={{ borderTop: `4px solid ${w.color}` }}>
              <div className="flex items-start justify-between gap-3">
                <h2 className="min-w-0 break-words text-lg font-semibold">
                  <span aria-hidden className="mr-2">{w.icon}</span>{w.name}
                </h2>
                <div className="flex gap-1">
                  <button className="btn-icon" aria-label={`Edit wallet ${w.name}`} onClick={() => open({ kind: 'wallet', wallet: w })}>✏️</button>
                  <button className="btn-icon" aria-label={`Delete wallet ${w.name}`} onClick={() => deleteWallet(w)}>🗑️</button>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-x-2 text-sm text-gray-600">
                <span>Spent {baht(spent)}</span>
                <span>·</span>
                <span>Monthly limit:</span>
                {editLimit?.id === w.id ? (
                  <>
                    <input
                      type="number"
                      aria-label={`Monthly limit of ${w.name} (${editLimit.percent ? '% of the salary' : '฿'}), 0 for none`}
                      defaultValue={(editLimit.percent ? share : budget) ?? 0}
                      autoFocus
                      min="0"
                      max={editLimit.percent ? 100 : undefined}
                      step="any"
                      className="form-input !w-28 py-0.5"
                      onBlur={(e) => saveLimit(w, e.target.value, (editLimit.percent ? share : budget) ?? 0, editLimit.percent)}
                      onKeyDown={(e) => {
                        if (e.key === 'Escape') e.currentTarget.value = ''
                        if (e.key === 'Enter' || e.key === 'Escape') e.currentTarget.blur()
                      }}
                    />
                    <span>{editLimit.percent ? '% of salary' : '฿'}</span>
                  </>
                ) : (
                  <>
                    {edit(false, budget ? `฿${fmt(budget)}` : 'No limit')}
                    {share !== null && <><span>·</span>{edit(true, `${share}% of salary`)}</>}
                  </>
                )}
              </div>

              {budget > 0 && (
                <>
                  {bar(spent, budget, w.color)}
                  <div className="flex justify-between text-sm">
                    {left(spent, budget)}<span className="text-gray-600">{pct(spent, budget)}% used</span>
                  </div>
                </>
              )}

              <div className="mt-3 border-t border-gray-100">
                {items.length ? categoryList(items, w.color) : <p className="py-2 text-sm text-gray-600">No categories yet</p>}
                <button className="btn btn-secondary mt-2 w-full justify-center" aria-label={`Choose categories of ${w.name}`}
                        onClick={() => open({ kind: 'contents', wallet: w })}>Choose categories</button>
              </div>
            </section>
          )
        })}

        {dashboard && orphans.length > 0 && (
          <section aria-label="No wallet" className="card !p-4 sm:!p-6">
            <h2 className="text-lg font-semibold">No wallet</h2>
            {categoryList(orphans, '#9ca3af')}
          </section>
        )}
      </div>

      {dashboard && <MonthDetails d={dashboard} wallets={wallets} categories={categories} />}

      {adding && (
        <ExpenseForm wallets={wallets} categories={categories} onClose={() => setAdding(false)}
                     onSaved={() => { setAdding(false); load(month) }} />
      )}

      <Modal open={!!form} label={formTitle} onClose={() => setForm(null)}>
        {form && (
          <>
            <h2 className="text-lg font-semibold mb-4">{formTitle}</h2>
            <form onSubmit={submit}>
              {form.kind === 'contents' ? (
                <fieldset className="mb-4">
                  <legend className="mb-2 text-sm text-gray-600">
                    A category is in one wallet at a time, and its expenses move with it. One you untick has no wallet until another wallet takes it.
                  </legend>
                  {[...categories].sort((a, b) => Number(b.wallet_id === form.wallet.id) - Number(a.wallet_id === form.wallet.id)
                    || a.name.localeCompare(b.name)).map((c) => (
                    <label key={c.id} className="flex cursor-pointer items-center gap-3 border-b border-gray-100 py-2.5">
                      <input type="checkbox" name="category" value={c.id} defaultChecked={c.wallet_id === form.wallet.id}
                             className="h-5 w-5 shrink-0" />
                      <span className="min-w-0 flex-1 break-words text-sm font-medium">{c.name}</span>
                      {c.wallet_id !== form.wallet.id && (
                        <span className="text-right text-xs text-gray-600">{wallets.find((w) => w.id === c.wallet_id)?.name ?? 'No wallet'}</span>
                      )}
                    </label>
                  ))}
                  {!categories.length && <p className="text-sm text-gray-600">No categories yet. Add one first.</p>}
                </fieldset>
              ) : form.kind === 'wallet' ? (
                <>
                  <div className="form-group">
                    <label className="form-label" htmlFor="wallet-name">Name</label>
                    <input id="wallet-name" name="name" type="text" defaultValue={form.wallet?.name}
                           placeholder="e.g. Food & Dining" required autoFocus className="form-input" />
                  </div>
                  <div className="form-group">
                    <label className="form-label" htmlFor="wallet-budget">Monthly limit</label>
                    <div className="flex gap-2">
                      <input id="wallet-budget" name="budget" type="number" defaultValue={form.wallet?.budget_percent ?? form.wallet?.budget ?? ''}
                             min="0" step="any" required aria-describedby="wallet-budget-help" className="form-input" />
                      <select name="unit" aria-label="Unit of the limit" className="form-input !w-auto"
                              defaultValue={form.wallet?.budget_percent ? 'percent' : 'baht'}>
                        <option value="baht">฿</option>
                        <option value="percent">% of salary</option>
                      </select>
                    </div>
                    <p id="wallet-budget-help" className="text-xs text-gray-600">0 means no limit. A percent follows your salary when it changes.</p>
                  </div>
                  <div className="form-group">
                    <label className="form-label" htmlFor="wallet-icon">Icon (emoji)</label>
                    <input id="wallet-icon" name="icon" type="text" defaultValue={form.wallet?.icon ?? '💰'}
                           maxLength={4} className="form-input" />
                  </div>
                  <div className="form-group">
                    <label className="form-label" htmlFor="wallet-color">Color</label>
                    <input id="wallet-color" name="color" type="color" defaultValue={form.wallet?.color ?? '#6366f1'}
                           className="form-input h-10 cursor-pointer" />
                  </div>
                </>
              ) : (
                <>
                  <div className="form-group">
                    <label className="form-label" htmlFor="category-name">Name</label>
                    <input id="category-name" name="name" type="text" defaultValue={form.cat?.name}
                           placeholder="e.g. Cafe, Taxi, Gym" required autoFocus className="form-input" />
                  </div>
                  <div className="form-group">
                    <label className="form-label" htmlFor="category-wallet">Wallet</label>
                    <select id="category-wallet" name="wallet_id" required className="form-input"
                            defaultValue={wallets.some((w) => w.id === form.cat?.wallet_id) ? form.cat?.wallet_id : ''}>
                      <option value="">— Select wallet —</option>
                      {wallets.map((w) => <option key={w.id} value={w.id}>{w.icon} {w.name}</option>)}
                    </select>
                  </div>
                  <div className="form-group">
                    <label className="form-label" htmlFor="category-budget">Monthly limit (฿)</label>
                    <input id="category-budget" name="budget" type="number" defaultValue={form.cat?.budget ?? ''}
                           min="0.01" step="any" aria-describedby="category-budget-help" className="form-input" />
                    <p id="category-budget-help" className="text-xs text-gray-600">Optional. Leave empty for no limit.</p>
                  </div>
                  <div className="form-group">
                    <label className="form-label" htmlFor="category-tag">Tag</label>
                    <select id="category-tag" name="type" className="form-input" defaultValue={form.cat?.type ?? ''}>
                      <option value="">No tag</option>
                      <option value="daily">Daily</option>
                      <option value="subscription">Subscription</option>
                      <option value="unexpected">Unexpected</option>
                    </select>
                  </div>
                </>
              )}
              {formError && <p role="alert" className="mb-3 text-sm text-red-700">{formError}</p>}
              <div className="flex gap-2 justify-end mt-2">
                <button type="button" className="btn btn-secondary" onClick={() => setForm(null)}>Cancel</button>
                <button type="submit" className="btn btn-primary" disabled={busy}>Save</button>
              </div>
            </form>
          </>
        )}
      </Modal>
    </div>
  )
}
