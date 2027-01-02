'use client'
import Link from 'next/link'
import { useCallback, useEffect, useState } from 'react'
import { Status } from '@/components/overview/BillPanel'
import InstallmentPanel from '@/components/overview/InstallmentPanel'
import SubscriptionFinder from '@/components/SubscriptionFinder'
import SubscriptionTag from '@/components/SubscriptionTag'
import { api } from '@/lib/api'
import { useScreen } from '@/lib/screen'
import { CardLine, CardRound, CardView, Category, Subscription, SubscriptionCandidate } from '@/lib/types'
import { baht, monthName, shortDate } from '@/lib/utils'

const PARTS = [
  { key: 'purchases', label: 'Purchases' },
  { key: 'installments', label: 'Installments' },
  { key: 'carried_over', label: 'Left from the last bill' },
  { key: 'charges', label: 'Interest and fees' },
] as const

const days = (n: number) => `${n} ${n === 1 ? 'day' : 'days'}`

function PayStatus({ r }: { r: CardRound }) {
  return <Status status={r.status} label={r.status === 'unknown' && !r.bank_reaches_pay_day ? 'No bank statement yet' : undefined} />
}

/** When it was paid, against the rule to pay on the day after the round closes. */
function paidOn(r: CardRound) {
  if (r.paid === null) return ''
  if (!r.paid_on) return `Paid ${baht(r.paid)}`
  const late = Math.round((Date.parse(r.paid_on) - Date.parse(r.pay_on)) / 86400000)
  return `Paid ${baht(r.paid)} on ${shortDate(r.paid_on)}, ${late ? `${days(late)} after the pay day` : 'on the pay day'}`
}

function title(r: CardRound) {
  if (r.days_to_pay === 0 && r.paid === null) return 'To pay today'
  return r.days_to_pay > 0 ? `To pay on ${shortDate(r.pay_on)}` : `Was to be paid on ${shortDate(r.pay_on)}`
}

function byType(lines: CardLine[]) {
  const sums = new Map<string, number>()
  for (const l of lines) sums.set(l.type ?? 'Not sorted', (sums.get(l.type ?? 'Not sorted') ?? 0) + l.amount)
  return [...sums].sort((a, b) => b[1] - a[1])
}

export default function CardPage() {
  const [data, setData] = useState<CardView | null>(null)
  const [found, setFound] = useState<SubscriptionCandidate[]>([])
  const [subs, setSubs] = useState<Subscription[]>([])
  const [categories, setCategories] = useState<Category[]>([])
  const [reviewing, setReviewing] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  const load = useCallback(async (round?: string) => {
    try {
      const [view, candidates, saved, all] = await Promise.all([
        api.get<CardView>(`/card${round ? `?round=${round}` : ''}`),
        api.get<SubscriptionCandidate[]>('/subscriptions/candidates'),
        api.get<Subscription[]>('/subscriptions'),
        api.get<Category[]>('/categories'),
      ])
      setData(view)
      setFound(candidates.filter((c) => c.on_card))
      setSubs(saved)
      setCategories(all)
      setError('')
    } catch (e) {
      setError((e as Error).message)
    }
  }, [])
  useEffect(() => { load() }, [load])

  const r = data?.rounds.find((x) => x.round === data.round)
  useScreen(data && r ? {
    page: 'card',
    title: `Credit card, round of ${monthName(data.round, 'long')}: ${r.start} to ${r.end}, pay day ${r.pay_on}`,
    filters: { round: data.round },
    totals: { to_pay: r.total, maybe_left_from_before: data.maybe_left, purchases: r.purchases, installments: r.installments, paid: r.paid ?? 'not seen', status: r.status },
    rows: data.lines.map((l) => ({
      id: l.in_books ? l.id : null, date: l.date, description: l.description, amount: l.amount, category: l.type, subscription: l.subscription,
    })),
  } : null, () => load(data?.round))

  if (error && !data) return <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800">{error}</p>
  if (!data || !r) return <p className="text-gray-500">Loading…</p>

  if (data.rounds.every((x) => !x.total) && !data.lines.length) {
    return (
      <div className="card text-center">
        <h1 className="text-xl font-bold">No card purchases yet</h1>
        <p className="mx-auto mt-2 max-w-md text-gray-600">
          Connect iMessage to read the bank&apos;s SMS, or upload the PDF of a credit card bill. Both are on the Statements page.
        </p>
        <Link href="/statements" className="btn btn-primary mt-4">Go to Statements</Link>
      </div>
    )
  }

  const more = data.previous_same_day === null ? null : r.purchases - data.previous_same_day
  const widest = Math.max(...data.rounds.map((x) => x.total), 1)
  const older = data.lines.filter((l) => !l.in_books).length

  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Credit card</h1>
          <p className="text-sm text-gray-600">The round closes on the {Number(r.end.slice(8))}th. Pay it in full on the {Number(r.pay_on.slice(8))}th.</p>
        </div>
        <select aria-label="Round" value={data.round} onChange={(e) => load(e.target.value)} className="form-input !w-auto">
          {data.rounds.map((x) => <option key={x.round} value={x.round}>{monthName(x.round)}</option>)}
        </select>
      </header>
      {error && <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800">{error}</p>}
      {message && <p role="status" className="rounded-lg bg-emerald-50 px-3 py-2 text-sm text-emerald-900">{message}</p>}

      <section className="card" aria-label="To pay">
        <h2 className="text-lg font-semibold">{title(r)}</h2>
        <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1">
          <span className="text-4xl font-bold">{baht(r.total)}</span>
          <PayStatus r={r} />
        </div>
        <p className="mt-1 text-sm text-gray-600">
          Round of {shortDate(r.start)} to {shortDate(r.end)}.
          {r.days_to_pay > 1 && ` It is still open, so this can grow. ${days(r.days_to_pay)} to the pay day.`}
          {r.days_to_pay === 1 && ' It closes today. The pay day is tomorrow.'}
          {r.paid !== null && ` ${paidOn(r)}.`}
          {r.due_date && ` The last day the bank takes it is ${shortDate(r.due_date)}.`}
        </p>
        {more !== null && (
          <p className="mt-1 text-sm">
            {Math.abs(more) < 1 ? 'Purchases are the same as' : <>Purchases are <b>{baht(Math.abs(more))} {more > 0 ? 'more' : 'less'}</b> than</>}
            {r.days_to_pay > 0 ? ' on the same day of the round before.' : ' in the round before.'}
          </p>
        )}
        <dl className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
          {PARTS.map((p) => (
            <div key={p.key}>
              <dt className="text-xs text-gray-600">{p.label}</dt>
              <dd className="font-semibold tabular-nums">{baht(r[p.key])}</dd>
            </div>
          ))}
        </dl>
        {data.maybe_left > 0 && (
          <p className="mt-3 rounded-lg bg-amber-50 px-3 py-2 text-sm font-medium text-amber-900">
            About {baht(data.maybe_left)} may be left from the rounds before, and it is not in this amount. The bill can hold it, with interest.
          </p>
        )}
        {r.source === 'messages' ? (
          <p className="mt-3 rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900">
            Worked out from the bank&apos;s SMS, not from the bill. The bill can also hold interest, fees, refunds and new installments.{' '}
            {data.unread_messages > 0 && `${data.unread_messages} SMS about the card could not be read, so this can be too low. `}
            <Link href="/statements" className="underline">Upload the bill</Link>
          </p>
        ) : r.minimum_due !== null && r.status !== 'paid_full' && (
          <p className="mt-3 text-xs text-gray-500">The minimum is {baht(r.minimum_due)}, but paying less than the full amount adds interest.</p>
        )}
      </section>

      {found.length > 0 && !reviewing && (
        <div className="card flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm">
            🔁 <b>{found.length} possible {found.length === 1 ? 'subscription' : 'subscriptions'}</b> in your card purchases.
          </p>
          <button className="btn btn-primary" onClick={() => { setMessage(''); setReviewing(true) }}>Check them</button>
        </div>
      )}
      {reviewing && (
        <SubscriptionFinder found={found} subs={subs} categories={categories} onCancel={() => setReviewing(false)}
                            onDone={(m) => { setReviewing(false); setMessage(m); load(data.round) }} />
      )}

      <section className="card">
        <h2 className="text-lg font-semibold">Each round, and whether it was paid</h2>
        <ul className="mt-2 space-y-1">
          {data.rounds.map((x) => (
            <li key={x.round}>
              <button
                onClick={() => load(x.round)}
                aria-current={x.round === data.round}
                className={`grid w-full grid-cols-[4.5rem_1fr_auto] items-center gap-x-3 gap-y-1 rounded-lg px-2 py-2 text-left hover:bg-gray-50 ${x.round === data.round ? 'bg-gray-50' : ''}`}
              >
                <span className={`text-sm ${x.round === data.round ? 'font-semibold' : 'text-gray-600'}`}>{monthName(x.round)}</span>
                <span className="h-4"><span className="block h-full rounded-r bg-[#257de0]" style={{ width: `${Math.max((x.total / widest) * 100, 0)}%`, minWidth: 3 }} /></span>
                <span className="text-right text-sm font-medium tabular-nums">{baht(x.total)}</span>
                <span className="col-span-2 col-start-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-gray-600">
                  <PayStatus r={x} /> {paidOn(x)}
                </span>
              </button>
            </li>
          ))}
        </ul>
      </section>

      <InstallmentPanel plans={data.installments} onChange={() => load(data.round)} />

      <section className="card">
        <h2 className="text-lg font-semibold">
          {data.lines.length ? `${data.lines.length} ${data.lines.length === 1 ? 'line' : 'lines'} in this round` : 'Nothing bought in this round'}
        </h2>
        {older > 0 && (
          <p className="mt-1 text-sm text-gray-600">
            {older === data.lines.length ? 'They are' : `${older} of them are`} from before your first statement, so they count on this page only, not in your monthly totals.
          </p>
        )}
        <p className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-sm">
          {byType(data.lines).map(([type, amount]) => <span key={type}>{type}: <b className="tabular-nums">{baht(amount)}</b></span>)}
        </p>
        <ul className="mt-3 divide-y divide-gray-100">
          {data.lines.map((l) => (
            <li key={l.id} className="flex items-baseline justify-between gap-3 py-2">
              <div className="min-w-0">
                <p className="break-words text-sm font-medium">
                  {l.description}
                  {l.subscription && <SubscriptionTag name={l.subscription} />}
                  {r.source === 'bill' && !l.on_bill && <>{' '}<span className="type-tag whitespace-nowrap bg-amber-50 text-amber-800">not on the bill</span></>}
                </p>
                <p className="text-xs text-gray-600">{shortDate(l.date)}{l.type && ` · ${l.type}`}{l.line_type !== 'purchase' && ` · ${l.line_type}`}</p>
              </div>
              <span className="whitespace-nowrap text-sm font-semibold tabular-nums">{baht(l.amount)}</span>
            </li>
          ))}
        </ul>
      </section>
    </div>
  )
}
