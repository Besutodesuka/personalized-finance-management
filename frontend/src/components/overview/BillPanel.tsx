import { Bill } from '@/lib/types'
import { baht, monthName, shortDate } from '@/lib/utils'

const PARTS = [
  { key: 'purchases', label: 'New purchases', color: '#257de0' },
  { key: 'installments', label: 'Installments', color: '#f47230' },
  { key: 'carried_over', label: 'Carried over', color: '#00b894' },
  { key: 'charges', label: 'Interest and fees', color: '#ec4647' },
] as const

const STATUS = {
  paid_full: { icon: '✓', label: 'Paid in full', cls: 'bg-emerald-50 text-emerald-800' },
  partly_paid: { icon: '◐', label: 'Partly paid', cls: 'bg-amber-50 text-amber-800' },
  unpaid: { icon: '!', label: 'Not paid', cls: 'bg-red-50 text-red-800' },
  unknown: { icon: '?', label: 'Payment not seen yet', cls: 'bg-gray-100 text-gray-700' },
  // Only for a round without a bill, worked out from the bank's SMS.
  open: { icon: '○', label: 'Not due yet', cls: 'bg-indigo-50 text-indigo-800' },
  covered: { icon: '✓', label: 'Paid', cls: 'bg-emerald-50 text-emerald-800' },
  short: { icon: '◐', label: 'Paid less than this', cls: 'bg-amber-50 text-amber-800' },
}

const parts = (b: Bill) =>
  PARTS.map((p) => ({ ...p, amount: p.key === 'charges' ? b.interest + b.fees : b[p.key] }))

export function Status({ status, label }: { status: keyof typeof STATUS; label?: string }) {
  const s = STATUS[status]
  return (
    <span className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium ${s.cls}`}>
      <span aria-hidden>{s.icon}</span> {label ?? s.label}
    </span>
  )
}

function finding(b: Bill, previous?: Bill) {
  const charges = b.interest + b.fees
  if (charges > 0 && b.carried_over > 0)
    return `${baht(b.carried_over)} was carried over, and it cost ${baht(charges)} in interest and fees`
  if (charges > 0) return `This bill includes ${baht(charges)} of interest and fees`
  if (b.carried_over > 0) return `${baht(b.carried_over)} was carried over from the last bill`
  if (previous) return 'Nothing carried over, no interest charged'
  return 'No interest charged'
}

export default function BillPanel({ bills, round, onPick }: {
  bills: Bill[]
  round: string
  onPick: (round: string) => void
}) {
  const at = bills.findIndex((b) => b.round === round)
  const bill = bills[at]
  if (!bills.length) return null
  const widest = Math.max(...bills.map((b) => parts(b).reduce((sum, p) => sum + Math.max(p.amount, 0), 0)), 1)

  return (
    <section className="card">
      <h2 className="text-lg font-semibold">
        {bill ? finding(bill, bills[at - 1]) : `The card statement for ${monthName(round, 'long')} is not here yet`}
      </h2>

      {bill && (
        <>
          <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1">
            <span className="text-3xl font-bold">{baht(bill.total_due)}</span>
            <Status status={bill.status} />
          </div>
          <p className="mt-1 text-sm text-gray-600">
            Full amount of the {shortDate(bill.statement_date)} bill
            {bill.due_date && `, due ${shortDate(bill.due_date)}`}
            {bill.status === 'partly_paid' && bill.paid !== null &&
              `. Paid ${baht(bill.paid)}, still owed ${baht(bill.total_due - bill.paid)}`}
          </p>
          {bill.status === 'unknown' && (
            <p className="mt-1 text-sm text-gray-600">
              The next card statement, or a bank statement that shows the card payment, will settle this.
            </p>
          )}
          <dl className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
            {parts(bill).map((p) => (
              <div key={p.key}>
                <dt className="flex items-center gap-1.5 text-xs text-gray-600">
                  <span className="h-2.5 w-2.5 shrink-0 rounded-sm" style={{ background: p.color }} />
                  {p.label}
                </dt>
                <dd className="font-semibold tabular-nums">{baht(p.amount)}</dd>
              </div>
            ))}
          </dl>
          {bill.minimum_due !== null && bill.status !== 'paid_full' && (
            <p className="mt-3 text-xs text-gray-500">
              The minimum is {baht(bill.minimum_due)}, but paying less than the full amount adds interest.
            </p>
          )}
        </>
      )}

      <h3 className="mt-6 mb-2 text-sm font-medium text-gray-700">What each bill was made of</h3>
      <ul className="space-y-1">
        {bills.map((b) => (
          <li key={b.round}>
            <button
              onClick={() => onPick(b.round)}
              aria-current={b.round === round}
              className={`grid w-full grid-cols-[4.5rem_1fr_auto] items-center gap-x-3 gap-y-1 rounded-lg px-2 py-2 text-left hover:bg-gray-50 ${
                b.round === round ? 'bg-gray-50' : ''
              }`}
            >
              <span className={`text-sm ${b.round === round ? 'font-semibold' : 'text-gray-600'}`}>{monthName(b.round)}</span>
              <span className="flex h-4 gap-0.5">
                {parts(b).filter((p) => p.amount > 0).map((p) => (
                  <span
                    key={p.key}
                    title={`${p.label}: ${baht(p.amount)}`}
                    className="h-full last:rounded-r"
                    style={{ width: `${(p.amount / widest) * 100}%`, background: p.color, minWidth: 3 }}
                  />
                ))}
              </span>
              <span className="text-right text-sm font-medium tabular-nums">{baht(b.total_due)}</span>
              <span className="col-start-2 col-span-2"><Status status={b.status} /></span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}
