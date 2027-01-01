'use client'
import { useState, useEffect, useCallback } from 'react'
import { api } from '@/lib/api'
import { useScreen } from '@/lib/screen'
import {
  InsurancePolicy,
  InsuranceClaim,
  InsuranceType,
  TaxDeductionBucket,
  ClaimStatus,
} from '@/lib/types'
import { fmt, today } from '@/lib/utils'
import Modal from '@/components/Modal'

// ---------------------------------------------------------------------------
// Type metadata
// ---------------------------------------------------------------------------
const TYPE_META: Record<InsuranceType, { icon: string; label: string; cls: string }> = {
  health: { icon: '🩺', label: 'Health', cls: 'bg-emerald-100 text-emerald-700' },
  life: { icon: '🌱', label: 'Life', cls: 'bg-sky-100 text-sky-700' },
  accident: { icon: '🩹', label: 'Accident', cls: 'bg-rose-100 text-rose-700' },
  travel: { icon: '✈️', label: 'Travel', cls: 'bg-amber-100 text-amber-700' },
  auto: { icon: '🏍️', label: 'Auto', cls: 'bg-orange-100 text-orange-700' },
  gadget: { icon: '📱', label: 'Gadget', cls: 'bg-violet-100 text-violet-700' },
  home: { icon: '🏠', label: 'Home', cls: 'bg-teal-100 text-teal-700' },
  pension: { icon: '👵', label: 'Pension', cls: 'bg-indigo-100 text-indigo-700' },
}

const TYPE_ORDER = Object.keys(TYPE_META) as InsuranceType[]

// Tax-flag guardrails (mirror server / Part 1 of the spec) -------------------
// Types that the Thai Revenue Dept gives ZERO PIT relief on — flag is blocked.
const TAX_BLOCKED: InsuranceType[] = ['travel', 'auto', 'gadget', 'home']
// Types where only the health-classified PORTION qualifies — must be entered.
const TAX_PORTION_ONLY: InsuranceType[] = ['accident']

function isTaxBlocked(t: InsuranceType) {
  return TAX_BLOCKED.includes(t)
}
function isPortionOnly(t: InsuranceType) {
  return TAX_PORTION_ONLY.includes(t)
}

// Sensible buckets per type --------------------------------------------------
function bucketsFor(t: InsuranceType): { value: TaxDeductionBucket; label: string }[] {
  switch (t) {
    case 'life':
      return [{ value: 'life', label: 'Life insurance — self' }]
    case 'health':
      return [
        { value: 'health_self', label: 'Health — self' },
        { value: 'health_parent', label: "Health — parents" },
      ]
    case 'pension':
      return [{ value: 'pension', label: 'Pension / annuity' }]
    case 'accident':
      return [
        { value: 'health_self', label: 'Health — self (health portion)' },
        { value: 'health_parent', label: "Health — parents (health portion)" },
      ]
    default:
      return []
  }
}

const BUCKET_LABEL: Record<TaxDeductionBucket, string> = {
  life: 'Life — self',
  health_self: 'Health — self',
  health_parent: "Health — parents",
  pension: 'Pension / annuity',
}

const CLAIM_STATUS_META: Record<ClaimStatus, string> = {
  submitted: 'bg-gray-100 text-gray-600',
  approved: 'bg-sky-100 text-sky-700',
  paid: 'bg-emerald-100 text-emerald-700',
  rejected: 'bg-rose-100 text-rose-700',
}

function daysUntil(dateStr: string | null): number | null {
  if (!dateStr) return null
  const diff = new Date(dateStr).getTime() - new Date().setHours(0, 0, 0, 0)
  return Math.ceil(diff / 86400000)
}

// Renewal urgency colour (30 / 7 / 1 day states) -----------------------------
function urgency(days: number | null): { cls: string; label: string } | null {
  if (days === null) return null
  if (days < 0) return { cls: 'bg-rose-100 text-rose-700', label: `${-days}d overdue` }
  if (days === 0) return { cls: 'bg-rose-100 text-rose-700', label: 'today' }
  if (days <= 1) return { cls: 'bg-rose-100 text-rose-700', label: 'in 1d' }
  if (days <= 7) return { cls: 'bg-amber-100 text-amber-700', label: `in ${days}d` }
  if (days <= 30) return { cls: 'bg-yellow-50 text-yellow-700', label: `in ${days}d` }
  return { cls: 'bg-gray-100 text-gray-500', label: `in ${days}d` }
}

// ---------------------------------------------------------------------------
// Page
// ---------------------------------------------------------------------------
export default function InsurancePage() {
  const [policies, setPolicies] = useState<InsurancePolicy[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [showInactive, setShowInactive] = useState(false)

  const [editModal, setEditModal] = useState<{ open: boolean; policy?: InsurancePolicy }>({ open: false })
  const [detail, setDetail] = useState<InsurancePolicy | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const q = showInactive ? '?include_inactive=true' : ''
      const data = await api.get<InsurancePolicy[]>(`/insurance${q}`)
      setPolicies(data)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load policies')
    } finally {
      setLoading(false)
    }
  }, [showInactive])

  useEffect(() => {
    load()
  }, [load])
  useScreen({
    page: 'insurance',
    title: 'Insurance',
    rows: policies.map((p) => ({
      id: p.id, type: p.type, insurer: p.insurer, premium: p.premium, cycle: p.billing_cycle, renewal_date: p.renewal_date,
    })),
  }, load)

  const del = async (id: string) => {
    if (!confirm('Delete (deactivate) this policy?')) return
    await api.del(`/insurance/${id}`)
    load()
  }

  // Derived ------------------------------------------------------------------
  const visible = policies
  const deductible = visible.filter((p) => p.tax_deductible === 1 && p.active)
  const protectionOnly = visible.filter((p) => p.tax_deductible !== 1 && p.active)

  const renewals = [...visible]
    .filter((p) => p.active && p.renewal_date)
    .map((p) => ({ p, days: daysUntil(p.renewal_date) }))
    .filter((r) => r.days !== null && (r.days as number) <= 60)
    .sort((a, b) => (a.days as number) - (b.days as number))

  const totalDeductibleAmount = deductible.reduce(
    (a, p) => a + (p.tax_deductible_amount ?? 0),
    0,
  )

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div>
          <h1 className="text-2xl font-bold flex items-center gap-2">🛡️ Insurance &amp; Protection Vault</h1>
          <p className="text-sm text-gray-500 mt-0.5">Every policy in one place — renewals, claims, and the few that actually cut your tax.</p>
        </div>
        <button className="btn btn-primary" onClick={() => setEditModal({ open: true })}>
          + Add Policy
        </button>
      </div>

      {/* Summary strip --------------------------------------------------- */}
      {!loading && !error && visible.length > 0 && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          {[
            { label: 'Active Policies', value: String(visible.filter((p) => p.active).length), cls: '' },
            { label: 'Tax-deductible', value: String(deductible.length), cls: 'text-emerald-600' },
            { label: 'Protection-only', value: String(protectionOnly.length), cls: 'text-gray-600' },
            { label: 'Deductible Premium', value: `฿${fmt(totalDeductibleAmount)}`, cls: 'text-emerald-600' },
          ].map(({ label, value, cls }) => (
            <div key={label} className="stat-card">
              <div className="text-sm text-gray-500">{label}</div>
              <div className={`text-xl font-bold mt-1 ${cls}`}>{value}</div>
            </div>
          ))}
        </div>
      )}

      {/* Upcoming renewals strip ---------------------------------------- */}
      {!loading && !error && renewals.length > 0 && (
        <div className="card">
          <div className="flex items-center justify-between mb-3">
            <h2 className="font-semibold flex items-center gap-2">⏰ Upcoming Renewals</h2>
            <span className="text-xs text-gray-400">Reminders fire at 30 / 7 / 1 days</span>
          </div>
          <div className="flex gap-3 overflow-x-auto pb-1">
            {renewals.map(({ p, days }) => {
              const u = urgency(days)
              return (
                <button
                  key={p.id}
                  onClick={() => setDetail(p)}
                  className="shrink-0 text-left border border-gray-100 rounded-lg p-3 min-w-[150px] hover:bg-gray-50 transition-colors"
                >
                  <div className="text-sm font-medium flex items-center gap-1">
                    <span>{TYPE_META[p.type].icon}</span>
                    {p.insurer}
                  </div>
                  <div className="text-xs text-gray-500 mt-1">{p.renewal_date}</div>
                  {u && (
                    <span className={`type-tag mt-2 inline-block ${u.cls}`}>{u.label}</span>
                  )}
                </button>
              )
            })}
          </div>
        </div>
      )}

      {/* Inactive toggle ------------------------------------------------- */}
      <label className="flex items-center gap-2 text-sm text-gray-600 cursor-pointer w-fit">
        <input
          type="checkbox"
          checked={showInactive}
          onChange={(e) => setShowInactive(e.target.checked)}
          className="rounded"
        />
        Show inactive policies
      </label>

      {/* Body states ----------------------------------------------------- */}
      {loading ? (
        <div className="card text-center text-gray-400 text-sm py-10">Loading policies…</div>
      ) : error ? (
        <div className="card text-center py-10">
          <p className="text-rose-600 text-sm font-medium">⚠️ {error}</p>
          <button className="btn btn-secondary mt-3" onClick={() => load()}>
            Retry
          </button>
        </div>
      ) : visible.length === 0 ? (
        <EmptyState onAdd={() => setEditModal({ open: true })} />
      ) : (
        <>
          {deductible.length > 0 && (
            <Section title="✅ Tax-deductible policies" hint="Counts toward your Thai PIT deductions (caps applied in the Tax Optimizer).">
              <PolicyGrid policies={deductible} onEdit={(p) => setEditModal({ open: true, policy: p })} onDelete={del} onOpen={setDetail} />
            </Section>
          )}
          {protectionOnly.length > 0 && (
            <Section title="🛡️ Protection-only policies" hint="No PIT relief in Thailand — held purely for protection.">
              <PolicyGrid policies={protectionOnly} onEdit={(p) => setEditModal({ open: true, policy: p })} onDelete={del} onOpen={setDetail} />
            </Section>
          )}
          {/* Inactive */}
          {showInactive && visible.some((p) => !p.active) && (
            <Section title="💤 Inactive policies" hint="Soft-deleted / lapsed policies.">
              <PolicyGrid
                policies={visible.filter((p) => !p.active)}
                onEdit={(p) => setEditModal({ open: true, policy: p })}
                onDelete={del}
                onOpen={setDetail}
              />
            </Section>
          )}
        </>
      )}

      {editModal.open && (
        <PolicyModal
          policy={editModal.policy}
          onClose={() => setEditModal({ open: false })}
          onSaved={() => {
            setEditModal({ open: false })
            load()
          }}
        />
      )}

      {detail && (
        <PolicyDetailModal
          policy={detail}
          onClose={() => setDetail(null)}
          onEdit={() => {
            setEditModal({ open: true, policy: detail })
            setDetail(null)
          }}
        />
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Empty state
// ---------------------------------------------------------------------------
function EmptyState({ onAdd }: { onAdd: () => void }) {
  return (
    <div className="card text-center py-12">
      <div className="text-5xl mb-3">🛡️</div>
      <h2 className="text-lg font-semibold">Your vault is empty</h2>
      <p className="text-sm text-gray-500 mt-1 max-w-md mx-auto">
        Add your health, life, travel, motorbike or gadget policies to track renewals, claims, and the few that cut your tax.
      </p>
      <button className="btn btn-primary mt-4" onClick={onAdd}>
        + Add your first policy
      </button>
      <p className="text-xs text-gray-400 mt-4">
        💡 Or just ask the AI chat —{' '}
        <span className="italic">&ldquo;add my AIA health policy, ฿25,000/yr&rdquo;</span>
      </p>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Section + grid
// ---------------------------------------------------------------------------
function Section({ title, hint, children }: { title: string; hint?: string; children: React.ReactNode }) {
  return (
    <div className="space-y-3">
      <div>
        <h2 className="font-semibold">{title}</h2>
        {hint && <p className="text-xs text-gray-400">{hint}</p>}
      </div>
      {children}
    </div>
  )
}

function PolicyGrid({
  policies,
  onEdit,
  onDelete,
  onOpen,
}: {
  policies: InsurancePolicy[]
  onEdit: (p: InsurancePolicy) => void
  onDelete: (id: string) => void
  onOpen: (p: InsurancePolicy) => void
}) {
  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
      {policies.map((p) => {
        const meta = TYPE_META[p.type]
        const days = daysUntil(p.renewal_date)
        const u = urgency(days)
        return (
          <div
            key={p.id}
            className={`stat-card flex flex-col gap-3 ${!p.active ? 'opacity-50' : ''}`}
          >
            <div className="flex items-start justify-between gap-2">
              <button onClick={() => onOpen(p)} className="text-left flex items-center gap-2 min-w-0">
                <span className="text-2xl shrink-0">{meta.icon}</span>
                <div className="min-w-0">
                  <div className="font-semibold text-sm truncate">{p.insurer}</div>
                  <span className={`type-tag ${meta.cls}`}>{meta.label}</span>
                </div>
              </button>
              <div className="flex gap-1 shrink-0">
                <button className="btn-icon" title="Edit" onClick={() => onEdit(p)}>✏️</button>
                <button className="btn-icon" title="Delete" onClick={() => onDelete(p.id)}>🗑️</button>
              </div>
            </div>

            {/* Tax badge */}
            <div>
              {p.tax_deductible === 1 ? (
                <span className="type-tag bg-emerald-100 text-emerald-700">
                  Tax-deductible ✓{p.tax_deduction_bucket ? ` · ${BUCKET_LABEL[p.tax_deduction_bucket]}` : ''}
                </span>
              ) : (
                <span className="type-tag bg-gray-100 text-gray-500">Protection only</span>
              )}
            </div>

            <dl className="text-xs text-gray-600 space-y-1">
              <div className="flex justify-between">
                <dt className="text-gray-400">Premium</dt>
                <dd className="font-medium text-gray-800">
                  ฿{fmt(p.premium)}/{p.billing_cycle === 'yearly' ? 'yr' : 'mo'}
                </dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-gray-400">Sum insured</dt>
                <dd className="font-medium text-gray-800">{p.coverage_amount != null ? `฿${fmt(p.coverage_amount)}` : '—'}</dd>
              </div>
              <div className="flex justify-between items-center">
                <dt className="text-gray-400">Renewal</dt>
                <dd className="font-medium text-gray-800 flex items-center gap-1.5">
                  {p.renewal_date ?? '—'}
                  {u && <span className={`type-tag ${u.cls}`}>{u.label}</span>}
                </dd>
              </div>
              {p.tax_deductible === 1 && (
                <div className="flex justify-between">
                  <dt className="text-gray-400">Deductible amt</dt>
                  <dd className="font-medium text-emerald-700">฿{fmt(p.tax_deductible_amount ?? 0)}</dd>
                </div>
              )}
            </dl>
          </div>
        )
      })}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Add / Edit policy modal (Screen 2) — the tax-flag guardrail lives here
// ---------------------------------------------------------------------------
function PolicyModal({
  policy,
  onClose,
  onSaved,
}: {
  policy?: InsurancePolicy
  onClose: () => void
  onSaved: () => void
}) {
  const [type, setType] = useState<InsuranceType>(policy?.type ?? 'health')
  const [billingCycle, setBillingCycle] = useState<'monthly' | 'yearly'>(policy?.billing_cycle ?? 'yearly')
  const [premium, setPremium] = useState<string>(policy?.premium != null ? String(policy.premium) : '')
  const [taxOn, setTaxOn] = useState<boolean>(policy?.tax_deductible === 1)
  const [bucket, setBucket] = useState<TaxDeductionBucket | ''>(policy?.tax_deduction_bucket ?? '')
  const [taxAmount, setTaxAmount] = useState<string>(
    policy?.tax_deductible_amount != null ? String(policy.tax_deductible_amount) : '',
  )
  const [saving, setSaving] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)

  const blocked = isTaxBlocked(type)
  const portionOnly = isPortionOnly(type)
  const buckets = bucketsFor(type)

  // When the type changes to a blocked type, force the flag off.
  const onTypeChange = (t: InsuranceType) => {
    setType(t)
    setFormError(null)
    if (isTaxBlocked(t)) {
      setTaxOn(false)
      setBucket('')
      setTaxAmount('')
      return
    }
    // Reset bucket if it no longer applies to the new type
    const valid = bucketsFor(t).map((b) => b.value)
    setBucket((b) => (b && valid.includes(b) ? b : ''))
  }

  // Enabling the tax flag for pure life/health/pension defaults the amount to premium.
  const onTaxToggle = (on: boolean) => {
    setTaxOn(on)
    setFormError(null)
    if (on && !portionOnly && !taxAmount && premium) {
      setTaxAmount(premium)
    }
    if (!on) {
      setBucket('')
      setTaxAmount('')
    }
  }

  const submit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    setFormError(null)

    const premiumNum = parseFloat(premium)
    if (!(premiumNum > 0)) {
      setFormError('Premium must be greater than 0.')
      return
    }

    let tax_deductible: 0 | 1 = 0
    let tax_deduction_bucket: TaxDeductionBucket | null = null
    let tax_deductible_amount: number | null = null

    if (taxOn && !blocked) {
      if (!bucket) {
        setFormError('Choose a tax-deduction bucket.')
        return
      }
      const amt = parseFloat(taxAmount)
      if (!(amt > 0)) {
        setFormError(
          portionOnly
            ? 'Enter the health-classified portion that qualifies (not the full premium).'
            : 'Enter the deductible amount.',
        )
        return
      }
      if (portionOnly && amt >= premiumNum) {
        setFormError('For accident policies only the health portion qualifies — it must be less than the full premium.')
        return
      }
      tax_deductible = 1
      tax_deduction_bucket = bucket
      tax_deductible_amount = amt
    }

    const fd = new FormData(e.currentTarget)
    const body = {
      type,
      insurer: fd.get('insurer') as string,
      policy_number: ((fd.get('policy_number') as string) || '') || null,
      premium: premiumNum,
      billing_cycle: billingCycle,
      renewal_date: ((fd.get('renewal_date') as string) || '') || null,
      coverage_amount: fd.get('coverage_amount') ? parseFloat(fd.get('coverage_amount') as string) : null,
      beneficiary: ((fd.get('beneficiary') as string) || '') || null,
      deductible: fd.get('deductible') ? parseFloat(fd.get('deductible') as string) : null,
      tax_deductible,
      tax_deduction_bucket,
      tax_deductible_amount,
      document_path: policy?.document_path ?? null,
      notes: ((fd.get('notes') as string) || '') || null,
      active: policy?.active ?? true,
    }

    setSaving(true)
    try {
      if (policy) {
        await api.put(`/insurance/${policy.id}`, body)
      } else {
        await api.post('/insurance', body)
      }
      onSaved()
    } catch (err) {
      setFormError(err instanceof Error ? err.message : 'Failed to save policy')
    } finally {
      setSaving(false)
    }
  }

  return (
    <Modal open label={policy ? 'Edit Policy' : 'Add Policy'} onClose={onClose}>
      <h2 className="text-lg font-semibold mb-4">{policy ? 'Edit Policy' : 'Add Policy'}</h2>
      <form onSubmit={submit} className="max-h-[70vh] overflow-y-auto pr-1">
        <div className="form-group">
          <label className="form-label" htmlFor="type">Type</label>
          <select
            id="type"
            className="form-input"
            value={type}
            onChange={(e) => onTypeChange(e.target.value as InsuranceType)}
          >
            {TYPE_ORDER.map((t) => (
              <option key={t} value={t}>
                {TYPE_META[t].icon} {TYPE_META[t].label}
              </option>
            ))}
          </select>
        </div>

        <div className="form-group">
          <label className="form-label" htmlFor="insurer">Insurer</label>
          <input id="insurer" name="insurer" type="text" required autoFocus defaultValue={policy?.insurer ?? ''} placeholder="AIA, Muang Thai, Viriyah…" className="form-input" />
        </div>

        <div className="form-group">
          <label className="form-label" htmlFor="policy_number">Policy Number</label>
          <input id="policy_number" name="policy_number" type="text" defaultValue={policy?.policy_number ?? ''} placeholder="optional" className="form-input" />
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div className="form-group">
            <label className="form-label" htmlFor="billing_cycle">Billing Cycle</label>
            <select id="billing_cycle" className="form-input" value={billingCycle} onChange={(e) => setBillingCycle(e.target.value as 'monthly' | 'yearly')}>
              <option value="yearly">Yearly</option>
              <option value="monthly">Monthly</option>
            </select>
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="premium">Premium (฿/{billingCycle === 'yearly' ? 'yr' : 'mo'})</label>
            <input id="premium" type="number" min="0" step="1" required value={premium} onChange={(e) => setPremium(e.target.value)} placeholder="25000" className="form-input" />
          </div>
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div className="form-group">
            <label className="form-label" htmlFor="renewal_date">Renewal Date</label>
            <input id="renewal_date" name="renewal_date" type="date" defaultValue={policy?.renewal_date ?? ''} className="form-input" />
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="coverage_amount">Sum Insured (฿)</label>
            <input id="coverage_amount" name="coverage_amount" type="number" min="0" step="1" defaultValue={policy?.coverage_amount ?? ''} placeholder="1000000" className="form-input" />
          </div>
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div className="form-group">
            <label className="form-label" htmlFor="beneficiary">Beneficiary</label>
            <input id="beneficiary" name="beneficiary" type="text" defaultValue={policy?.beneficiary ?? ''} placeholder="optional" className="form-input" />
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="deductible">Policy Excess (฿)</label>
            <input id="deductible" name="deductible" type="number" min="0" step="1" defaultValue={policy?.deductible ?? ''} placeholder="deductible / excess" className="form-input" />
          </div>
        </div>

        {/* ---------------- TAX SECTION (the guardrail) ---------------- */}
        <div className="border border-gray-200 rounded-lg p-3 mb-4 bg-gray-50/60">
          <div className="flex items-center justify-between gap-2">
            <div>
              <div className="text-sm font-medium flex items-center gap-1.5">💸 Tax-deductible (Thai PIT)</div>
              <p className="text-xs text-gray-500 mt-0.5">Off by default — most policies give no tax relief.</p>
            </div>
            <label className="inline-flex items-center cursor-pointer">
              <input
                type="checkbox"
                className="sr-only peer"
                checked={taxOn}
                disabled={blocked}
                onChange={(e) => onTaxToggle(e.target.checked)}
                aria-label="Mark policy as tax-deductible"
              />
              <span className={`w-10 h-5 rounded-full relative transition-colors ${blocked ? 'bg-gray-200 cursor-not-allowed' : taxOn ? 'bg-emerald-500' : 'bg-gray-300'} peer-focus:ring-2 peer-focus:ring-indigo-400`}>
                <span className={`absolute top-0.5 left-0.5 w-4 h-4 bg-white rounded-full transition-transform ${taxOn ? 'translate-x-5' : ''}`} />
              </span>
            </label>
          </div>

          {blocked && (
            <p className="text-xs text-amber-700 bg-amber-50 border border-amber-100 rounded px-2 py-1.5 mt-2">
              🚫 Not PIT-deductible in Thailand — {TYPE_META[type].label.toLowerCase()} premiums give zero tax relief.
            </p>
          )}

          {!blocked && portionOnly && (
            <p className="text-xs text-amber-700 bg-amber-50 border border-amber-100 rounded px-2 py-1.5 mt-2">
              ⚠️ Only the <strong>health-classified portion</strong> of an accident policy qualifies — enter that amount, not the full premium (needs the insurer&rsquo;s breakdown).
            </p>
          )}

          {taxOn && !blocked && (
            <div className="mt-3 space-y-3">
              <div className="form-group mb-0">
                <label className="form-label" htmlFor="bucket">Deduction bucket</label>
                <select id="bucket" className="form-input" value={bucket} onChange={(e) => setBucket(e.target.value as TaxDeductionBucket)}>
                  <option value="">— Select bucket —</option>
                  {buckets.map((b) => (
                    <option key={b.value} value={b.value}>{b.label}</option>
                  ))}
                </select>
              </div>
              <div className="form-group mb-0">
                <label className="form-label" htmlFor="tax_amount">
                  {portionOnly ? 'Health-portion amount (฿)' : 'Deductible amount (฿)'}
                </label>
                <input
                  id="tax_amount"
                  type="number"
                  min="0"
                  step="1"
                  value={taxAmount}
                  onChange={(e) => setTaxAmount(e.target.value)}
                  placeholder={portionOnly ? 'health portion only' : 'defaults to premium'}
                  className="form-input"
                />
                <p className="text-xs text-gray-400">
                  Caps (฿100k life+health · ฿15k parents · ฿500k retirement) are applied later in the Tax Optimizer — illustrative / configurable.
                </p>
              </div>
            </div>
          )}
        </div>

        <div className="form-group">
          <label className="form-label" htmlFor="notes">Notes</label>
          <textarea id="notes" name="notes" rows={2} defaultValue={policy?.notes ?? ''} className="form-input" placeholder="optional" />
        </div>

        {formError && <p className="text-sm text-rose-600 mb-3">⚠️ {formError}</p>}

        <div className="flex gap-2 justify-end mt-1">
          <button type="button" className="btn btn-secondary" onClick={onClose}>Cancel</button>
          <button type="submit" className="btn btn-primary" disabled={saving}>
            {saving ? 'Saving…' : policy ? 'Update' : 'Add'}
          </button>
        </div>
      </form>
    </Modal>
  )
}

// ---------------------------------------------------------------------------
// Policy detail + claims (Screen 3)
// ---------------------------------------------------------------------------
function PolicyDetailModal({
  policy,
  onClose,
  onEdit,
}: {
  policy: InsurancePolicy
  onClose: () => void
  onEdit: () => void
}) {
  const [claims, setClaims] = useState<InsuranceClaim[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [adding, setAdding] = useState(false)
  const [saving, setSaving] = useState(false)
  const meta = TYPE_META[policy.type]

  const loadClaims = useCallback(async () => {
    setError(null)
    try {
      const data = await api.get<InsuranceClaim[]>(`/insurance/${policy.id}/claims`)
      setClaims(data)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load claims')
      setClaims([])
    }
  }, [policy.id])

  useEffect(() => {
    loadClaims()
  }, [loadClaims])

  const addClaim = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    const fd = new FormData(e.currentTarget)
    const body = {
      policy_id: policy.id,
      date: fd.get('date') as string,
      amount_claimed: fd.get('amount_claimed') ? parseFloat(fd.get('amount_claimed') as string) : null,
      amount_paid: fd.get('amount_paid') ? parseFloat(fd.get('amount_paid') as string) : null,
      status: fd.get('status') as ClaimStatus,
      notes: ((fd.get('notes') as string) || '') || null,
    }
    setSaving(true)
    try {
      await api.post(`/insurance/${policy.id}/claims`, body)
      setAdding(false)
      loadClaims()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to add claim')
    } finally {
      setSaving(false)
    }
  }

  const totalClaimed = (claims ?? []).reduce((a, c) => a + (c.amount_claimed ?? 0), 0)
  const totalPaid = (claims ?? []).reduce((a, c) => a + (c.amount_paid ?? 0), 0)

  return (
    <Modal open label="Policy details" onClose={onClose}>
      <div className="max-h-[75vh] overflow-y-auto pr-1">
        <div className="flex items-start gap-3 mb-4">
          <span className="text-3xl">{meta.icon}</span>
          <div>
            <h2 className="text-lg font-semibold">{policy.insurer}</h2>
            <div className="flex items-center gap-1.5 mt-1">
              <span className={`type-tag ${meta.cls}`}>{meta.label}</span>
              {policy.tax_deductible === 1 ? (
                <span className="type-tag bg-emerald-100 text-emerald-700">Tax-deductible ✓</span>
              ) : (
                <span className="type-tag bg-gray-100 text-gray-500">Protection only</span>
              )}
            </div>
          </div>
        </div>

        <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm mb-5">
          <Field label="Premium" value={`฿${fmt(policy.premium)}/${policy.billing_cycle === 'yearly' ? 'yr' : 'mo'}`} />
          <Field label="Sum insured" value={policy.coverage_amount != null ? `฿${fmt(policy.coverage_amount)}` : '—'} />
          <Field label="Renewal" value={policy.renewal_date ?? '—'} />
          <Field label="Policy excess" value={policy.deductible != null ? `฿${fmt(policy.deductible)}` : '—'} />
          <Field label="Policy no." value={policy.policy_number ?? '—'} />
          <Field label="Beneficiary" value={policy.beneficiary ?? '—'} />
          {policy.tax_deductible === 1 && (
            <>
              <Field label="Tax bucket" value={policy.tax_deduction_bucket ? BUCKET_LABEL[policy.tax_deduction_bucket] : '—'} />
              <Field label="Deductible amt" value={`฿${fmt(policy.tax_deductible_amount ?? 0)}`} />
            </>
          )}
        </dl>
        {policy.notes && <p className="text-sm text-gray-600 mb-5 whitespace-pre-wrap">{policy.notes}</p>}

        {/* Claims --------------------------------------------------- */}
        <div className="flex items-center justify-between mb-2">
          <h3 className="font-semibold flex items-center gap-1.5">📄 Claims</h3>
          {!adding && (
            <button className="btn btn-secondary text-xs px-2 py-1" onClick={() => setAdding(true)}>+ Add claim</button>
          )}
        </div>

        {error && <p className="text-sm text-rose-600 mb-2">⚠️ {error}</p>}

        {adding && (
          <form onSubmit={addClaim} className="border border-gray-200 rounded-lg p-3 mb-3 space-y-3">
            <div className="grid grid-cols-2 gap-3">
              <div className="form-group mb-0">
                <label className="form-label" htmlFor="c_date">Date</label>
                <input id="c_date" name="date" type="date" required className="form-input" defaultValue={today()} />
              </div>
              <div className="form-group mb-0">
                <label className="form-label" htmlFor="c_status">Status</label>
                <select id="c_status" name="status" className="form-input" defaultValue="submitted">
                  <option value="submitted">Submitted</option>
                  <option value="approved">Approved</option>
                  <option value="paid">Paid</option>
                  <option value="rejected">Rejected</option>
                </select>
              </div>
              <div className="form-group mb-0">
                <label className="form-label" htmlFor="c_claimed">Amount claimed (฿)</label>
                <input id="c_claimed" name="amount_claimed" type="number" min="0" step="1" className="form-input" />
              </div>
              <div className="form-group mb-0">
                <label className="form-label" htmlFor="c_paid">Amount paid (฿)</label>
                <input id="c_paid" name="amount_paid" type="number" min="0" step="1" className="form-input" />
              </div>
            </div>
            <div className="form-group mb-0">
              <label className="form-label" htmlFor="c_notes">Notes</label>
              <input id="c_notes" name="notes" type="text" className="form-input" placeholder="optional" />
            </div>
            <div className="flex gap-2 justify-end">
              <button type="button" className="btn btn-secondary text-xs px-2 py-1" onClick={() => setAdding(false)}>Cancel</button>
              <button type="submit" className="btn btn-primary text-xs px-2 py-1" disabled={saving}>{saving ? 'Saving…' : 'Save claim'}</button>
            </div>
          </form>
        )}

        {claims === null ? (
          <p className="text-sm text-gray-400 py-3">Loading claims…</p>
        ) : claims.length === 0 ? (
          <p className="text-sm text-gray-400 py-3">No claims logged yet.</p>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs text-gray-400 border-b border-gray-100">
                    <th className="py-1.5 pr-2 font-medium">Date</th>
                    <th className="py-1.5 pr-2 font-medium text-right">Claimed</th>
                    <th className="py-1.5 pr-2 font-medium text-right">Paid</th>
                    <th className="py-1.5 font-medium">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {claims.map((c) => (
                    <tr key={c.id} className="border-b border-gray-50 last:border-0">
                      <td className="py-1.5 pr-2">{c.date}</td>
                      <td className="py-1.5 pr-2 text-right">{c.amount_claimed != null ? `฿${fmt(c.amount_claimed)}` : '—'}</td>
                      <td className="py-1.5 pr-2 text-right">{c.amount_paid != null ? `฿${fmt(c.amount_paid)}` : '—'}</td>
                      <td className="py-1.5"><span className={`type-tag ${CLAIM_STATUS_META[c.status]}`}>{c.status}</span></td>
                    </tr>
                  ))}
                </tbody>
                <tfoot>
                  <tr className="text-xs text-gray-500 font-medium">
                    <td className="py-1.5 pr-2">Total</td>
                    <td className="py-1.5 pr-2 text-right">฿{fmt(totalClaimed)}</td>
                    <td className="py-1.5 pr-2 text-right">฿{fmt(totalPaid)}</td>
                    <td />
                  </tr>
                </tfoot>
              </table>
            </div>
          </>
        )}

        <div className="flex gap-2 justify-end mt-5">
          <button className="btn btn-secondary" onClick={onEdit}>✏️ Edit policy</button>
          <button className="btn btn-primary" onClick={onClose}>Close</button>
        </div>
      </div>
    </Modal>
  )
}

function Field({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-xs text-gray-400">{label}</dt>
      <dd className="font-medium text-gray-800">{value}</dd>
    </div>
  )
}
