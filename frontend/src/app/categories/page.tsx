'use client'
import { useState, useEffect, useCallback } from 'react'
import { api } from '@/lib/api'
import { Category, Dashboard, MasterWallet, RefillResult, Wallet } from '@/lib/types'
import { baht, fmt, monthName, pct, today } from '@/lib/utils'
import { useScreen } from '@/lib/screen'
import LimitNotice from '@/components/LimitNotice'
import Modal from '@/components/Modal'

const TAG_COLORS = {
  daily: 'bg-emerald-50 text-emerald-800',
  subscription: 'bg-indigo-50 text-indigo-700',
  unexpected: 'bg-amber-50 text-amber-800',
}

type Form =
  | { kind: 'wallet'; wallet?: Wallet }
  | { kind: 'category'; cat?: Category }

export default function CategoriesPage() {
  const [wallets, setWallets] = useState<Wallet[]>([])
  const [categories, setCategories] = useState<Category[]>([])
  const [dashboard, setDashboard] = useState<Dashboard | null>(null)
  const [master, setMaster] = useState<MasterWallet>({ balance: 0 })
  const [month, setMonth] = useState(today().slice(0, 7))
  const [form, setForm] = useState<Form | null>(null)
  const [formError, setFormError] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [editLimit, setEditLimit] = useState<string | null>(null)
  const [adjustAmount, setAdjustAmount] = useState('')
  const [adjustError, setAdjustError] = useState('')
  const [refillMsg, setRefillMsg] = useState('')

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

  const walletSpent = (id: string) => dashboard?.wallet_breakdown.find((x) => x.wallet.id === id)?.spent ?? 0
  const categorySpent = (id: string) => dashboard?.category_breakdown.find((x) => x.category_id === id)?.spent ?? 0
  const orphans = categories.filter((c) => !wallets.some((w) => w.id === c.wallet_id))
  const totalAllocation = wallets.reduce((a, w) => a + w.budget, 0)

  useScreen({
    page: 'categories',
    title: `Wallets & Categories, ${monthName(month, 'long')}`,
    filters: { month },
    rows: [
      ...wallets.map((w) => ({ id: w.id, kind: 'wallet', name: w.name, spent: walletSpent(w.id), limit: w.budget || null })),
      ...categories.map((c) => ({ id: c.id, kind: 'category', name: c.name, spent: categorySpent(c.id), limit: c.budget })),
    ],
    totals: { master_balance: master.balance, total_limits: totalAllocation },
  }, () => load(month))

  const formTitle = form ? `${(form.kind === 'wallet' ? form.wallet : form.cat) ? 'Edit' : 'Add'} ${form.kind}` : ''
  const open = (f: Form) => { setFormError(''); setBusy(false); setForm(f) }

  const submit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    if (!form) return
    const fd = new FormData(e.currentTarget)
    const text = (name: string) => fd.get(name) as string
    const [path, id, body] = form.kind === 'wallet'
      ? ['/wallets', form.wallet?.id, {
          name: text('name'), budget: parseFloat(text('budget')), icon: text('icon'), color: text('color'),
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

  const saveLimit = (w: Wallet, value: string) => {
    setEditLimit(null)
    const budget = parseFloat(value)
    if (isNaN(budget) || budget < 0 || budget === w.budget) return
    change(() => api.put(`/wallets/${w.id}`, { ...w, budget }))
  }

  const applyAdjust = async (sign: 1 | -1) => {
    const val = parseFloat(adjustAmount)
    if (isNaN(val) || val <= 0) { setAdjustError('Enter a positive amount'); return }
    setAdjustError('')
    try {
      setMaster(await api.post<MasterWallet>('/master-wallet/adjust', { amount: sign * val }))
      setAdjustAmount('')
    } catch (e) {
      setAdjustError((e as Error).message)
    }
  }

  const refill = async () => {
    if (!confirm(`Deduct ฿${fmt(totalAllocation)} from master wallet to refill all wallets?`)) return
    setRefillMsg('')
    try {
      const r = await api.post<RefillResult>('/master-wallet/refill', {})
      setMaster({ balance: r.new_balance })
      setRefillMsg(`Refilled ฿${fmt(r.deducted)} → new master balance ฿${fmt(r.new_balance)}`)
    } catch (e) {
      setRefillMsg((e as Error).message)
    }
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
        <h1 className="text-2xl font-bold">Wallets & Categories</h1>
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

      <div className="grid items-start gap-4 lg:grid-cols-2">
        {wallets.map((w) => {
          const spent = walletSpent(w.id)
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
                {editLimit === w.id ? (
                  <input
                    type="number"
                    aria-label={`Monthly limit of ${w.name} (฿), 0 for none`}
                    defaultValue={w.budget}
                    autoFocus
                    min="0"
                    step="any"
                    className="form-input !w-28 py-0.5"
                    onBlur={(e) => saveLimit(w, e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Escape') e.currentTarget.value = String(w.budget)
                      if (e.key === 'Enter' || e.key === 'Escape') e.currentTarget.blur()
                    }}
                  />
                ) : (
                  <button
                    className="font-medium text-gray-700 underline decoration-dotted hover:text-indigo-600"
                    aria-label={`Change monthly limit of ${w.name}, now ${w.budget ? `฿${fmt(w.budget)}` : 'no limit'}`}
                    onClick={() => setEditLimit(w.id)}
                  >
                    {w.budget ? `฿${fmt(w.budget)}` : 'No limit'}
                  </button>
                )}
              </div>

              {w.budget > 0 && (
                <>
                  {bar(spent, w.budget, w.color)}
                  <div className="text-right text-sm">{left(spent, w.budget)}</div>
                </>
              )}

              <div className="mt-3 border-t border-gray-100">
                {items.length ? categoryList(items, w.color) : <p className="py-2 text-sm text-gray-600">No categories yet</p>}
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

      {/* Master Wallet */}
      <div className="card border-2 border-indigo-200 bg-indigo-50/50 !p-4 sm:!p-6">
        <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
          <div>
            <h2 className="text-lg font-bold text-indigo-800">🏦 Master Wallet</h2>
            <p className="text-sm text-indigo-600">Top-up here, then refill wallets monthly</p>
          </div>
          <div className="sm:text-right">
            <div className="text-3xl font-bold text-indigo-700">{baht(master.balance)}</div>
            <div className="text-xs text-indigo-600 mt-0.5">
              Total allocation: ฿{fmt(totalAllocation)}/mo
              {master.balance >= totalAllocation
                ? <span className="ml-1 text-emerald-700">✓ covered</span>
                : <span className="ml-1 text-red-600">⚠ short ฿{fmt(totalAllocation - master.balance)}</span>}
            </div>
          </div>
        </div>

        <div className="flex flex-wrap gap-2 items-end">
          <div className="flex-1 min-w-[160px]">
            <label htmlFor="master-amount" className="text-xs text-gray-600 mb-1 block">Amount (฿)</label>
            <input
              id="master-amount"
              type="number"
              value={adjustAmount}
              onChange={(e) => { setAdjustAmount(e.target.value); setAdjustError('') }}
              placeholder="e.g. 5000"
              min="0"
              step="100"
              className="form-input"
              onKeyDown={(e) => e.key === 'Enter' && applyAdjust(1)}
            />
            {adjustError && <p role="alert" className="text-xs text-red-600 mt-1">{adjustError}</p>}
          </div>
          <button className="btn bg-emerald-600 text-white hover:bg-emerald-700" onClick={() => applyAdjust(1)}>
            + Add
          </button>
          <button className="btn bg-red-500 text-white hover:bg-red-600" onClick={() => applyAdjust(-1)}>
            − Subtract
          </button>
          <button
            className="btn btn-primary"
            onClick={refill}
            disabled={master.balance < totalAllocation}
            title={master.balance < totalAllocation ? `Need ฿${fmt(totalAllocation)} to refill` : 'Distribute monthly budgets'}
          >
            ↓ Refill Wallets (฿{fmt(totalAllocation)})
          </button>
        </div>
        {refillMsg && (
          <p role="status" className={`text-sm mt-2 ${refillMsg.startsWith('Refilled') ? 'text-emerald-700' : 'text-red-600'}`}>
            {refillMsg}
          </p>
        )}
      </div>

      <Modal open={!!form} label={formTitle} onClose={() => setForm(null)}>
        {form && (
          <>
            <h2 className="text-lg font-semibold mb-4">{formTitle}</h2>
            <form onSubmit={submit}>
              {form.kind === 'wallet' ? (
                <>
                  <div className="form-group">
                    <label className="form-label" htmlFor="wallet-name">Name</label>
                    <input id="wallet-name" name="name" type="text" defaultValue={form.wallet?.name}
                           placeholder="e.g. Food & Dining" required autoFocus className="form-input" />
                  </div>
                  <div className="form-group">
                    <label className="form-label" htmlFor="wallet-budget">Monthly limit (฿)</label>
                    <input id="wallet-budget" name="budget" type="number" defaultValue={form.wallet?.budget ?? ''}
                           placeholder="5000" min="0" step="any" required aria-describedby="wallet-budget-help" className="form-input" />
                    <p id="wallet-budget-help" className="text-xs text-gray-600">0 means no limit.</p>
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
