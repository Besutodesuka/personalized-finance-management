'use client'
import Link from 'next/link'
import { useCallback, useEffect, useState } from 'react'
import BillPanel from '@/components/overview/BillPanel'
import CashFlowPanel from '@/components/overview/CashFlowPanel'
import InstallmentPanel from '@/components/overview/InstallmentPanel'
import PacePanel from '@/components/overview/PacePanel'
import SalaryPanel from '@/components/overview/SalaryPanel'
import SpendingPie from '@/components/overview/SpendingPie'
import TypePanel from '@/components/overview/TypePanel'
import { api } from '@/lib/api'
import { useScreen } from '@/lib/screen'
import { Overview, Source } from '@/lib/types'
import { baht, monthName, shortDate } from '@/lib/utils'

const NAMES = { bank: 'bank account', credit_card: 'credit card' }

/** Say what is missing, so a half-filled month is never read as low spending. */
function gaps(sources: Source[]) {
  return sources.filter((s) => s.covered_days < s.days).map((s) =>
    s.covered_days === 0 ? `no ${NAMES[s.doc_type]} statement` : `${NAMES[s.doc_type]} for ${s.covered_days} of ${s.days} days`)
}

export default function OverviewPage() {
  const [data, setData] = useState<Overview | null>(null)
  const [error, setError] = useState('')

  const load = useCallback(async (round?: string) => {
    try {
      setData(await api.get<Overview>(`/overview${round ? `?round=${round}` : ''}`))
      setError('')
    } catch (e) {
      setError((e as Error).message)
    }
  }, [])
  useEffect(() => { load() }, [load])
  useScreen(data?.rounds.length ? {
    page: 'overview',
    title: `Overview, ${monthName(data.round, 'long')}: bank ${data.start} to ${data.end}, credit card ${data.card_start} to ${data.card_end}`,
    filters: { round: data.round },
    totals: { spent: data.spent, spent_by_credit_card: data.spent_on_card, previous: data.previous_spent },
    rows: data.by_type.map(({ type, amount, previous }) => ({ type, amount, previous })),
  } : null, () => load(data?.round))

  if (error) return <p role="alert" className="card text-red-700">Could not load the overview: {error}</p>
  if (!data) return <p className="text-gray-500">Loading…</p>

  if (!data.rounds.length) {
    return (
      <div className="card text-center">
        <h1 className="text-xl font-bold">Start with a statement</h1>
        <p className="mx-auto mt-2 max-w-md text-gray-600">
          Upload the PDF of your Krungthai account and your Bangkok Bank credit card. The overview fills in from those.
        </p>
        <Link href="/statements" className="btn btn-primary mt-4">Upload a statement</Link>
      </div>
    )
  }

  const missing = gaps(data.sources)
  const missingBefore = gaps(data.previous_sources)
  const compare = data.previous_spent > 0

  return (
    <div className="space-y-5">
      <header>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h1 className="text-2xl font-bold">{monthName(data.round, 'long')}</h1>
          <select aria-label="Month" value={data.round} onChange={(e) => load(e.target.value)} className="form-input !w-auto">
            {[...new Set([...data.rounds, data.round])].sort().reverse().map((r) => (
              <option key={r} value={r}>{monthName(r)}</option>
            ))}
          </select>
        </div>
        <p className="text-sm text-gray-600">
          Bank account and cash: {shortDate(data.start)} to {shortDate(data.end)}. Credit card: {shortDate(data.card_start)} to {shortDate(data.card_end)}, the bill that closes this month.
          {data.is_open && ' This month is not over yet.'}
        </p>
        <p className="mt-3 text-4xl font-bold">{baht(data.spent)} <span className="text-base font-normal text-gray-600">spent</span></p>
        <p className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-sm">
          <span>💳 Credit card: <b>{baht(data.spent_on_card)}</b></span>
          <span>🏦 Bank account and cash: <b>{baht(data.spent - data.spent_on_card)}</b></span>
        </p>
        <p className="text-sm text-gray-600">Moving money between your own accounts and paying the card are not counted.</p>
        {(missing.length > 0 || (compare && missingBefore.length > 0)) && (
          <p className="mt-3 rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900">
            {missing.length > 0 && <>This month is incomplete: {missing.join(', ')}. </>}
            {compare && missingBefore.length > 0 && <>The last month is incomplete too, so read the comparison with care: {missingBefore.join(', ')}. </>}
            <Link href="/statements" className="underline">Upload a statement</Link>
          </p>
        )}
      </header>
      <CashFlowPanel flow={data.cash_flow} month={data.round} />
      <BillPanel bills={data.bills} round={data.round} onPick={load} />
      <SpendingPie title="Spending by category" items={data.by_category.map((c) => ({ name: c.category, amount: c.amount }))} />
      <SpendingPie title="Mobile banking and credit card" items={[
        { name: 'Mobile banking', amount: data.by_payment.mobile_banking },
        { name: 'Credit card', amount: data.by_payment.credit_card },
        { name: 'Added by hand', amount: data.by_payment.by_hand },
      ]} />
      <TypePanel types={data.by_type} compare={compare} />
      <PacePanel data={data} />
      <InstallmentPanel plans={data.installments} onChange={() => load(data.round)} />
      <SalaryPanel salary={data.salary} onMove={load} />
    </div>
  )
}
