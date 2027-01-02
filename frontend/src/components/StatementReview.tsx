'use client'
import { useMemo, useState } from 'react'
import { api, BASE } from '@/lib/api'
import { Category, RowKind, Statement, StatementRow } from '@/lib/types'
import { baht, PURPOSES, shortDate } from '@/lib/utils'

const SOURCES = { salary: 'Salary', transfer: 'From a person', refund: 'Refund', interest: 'Interest', investment: 'Investment return', other: 'Other income' }

type Decision = Pick<StatementRow, 'kind' | 'category_id' | 'purpose' | 'source'>
interface Group { key: string; rows: StatementRow[]; first: StatementRow; single?: boolean }

const encode = (d: Decision) =>
  d.kind === 'expense' ? (d.category_id ? `expense:${d.category_id}` : '') : `${d.kind}:${d.kind === 'transfer' ? d.purpose : d.source}`

function decode(value: string): Decision {
  const at = value.indexOf(':')
  const kind = (at < 0 ? 'expense' : value.slice(0, at)) as RowKind
  const detail = at < 0 ? null : value.slice(at + 1)
  return {
    kind,
    category_id: kind === 'expense' ? detail : null,
    purpose: kind === 'transfer' ? detail : null,
    source: kind === 'income' ? detail : null,
  }
}

/** One decision per payee instead of one per row: sixty rows are usually fifteen payees. */
function group(rows: StatementRow[]): Group[] {
  const found = new Map<string, StatementRow[]>()
  for (const r of rows) {
    const key = [r.payee, r.duplicate, r.line_type, r.kind, r.category_id, r.purpose, r.source].join('|')
    found.set(key, [...(found.get(key) ?? []), r])
  }
  return [...found].map(([key, list]) => ({ key, rows: list, first: list[0] }))
    .sort((a, b) => total(b.rows) - total(a.rows))
}
const total = (rows: StatementRow[]) => rows.reduce((sum, r) => sum + r.amount, 0)

const LINE_TYPES: Record<string, string> = { payment: 'Payment', refund: 'Refund', installment: 'Installment', interest: 'Interest', fee: 'Fee' }

/** The bank's own pages beside what was read, both in the order of the file. */
function Compare({ statement: s }: { statement: Statement }) {
  return (
    <details className="card" open>
      <summary className="cursor-pointer font-semibold">Compare with the original</summary>
      <div className="mt-3 grid gap-4 lg:grid-cols-[3fr_2fr]">
        <div tabIndex={0} role="region" aria-label="Original statement" className="h-[70vh] overflow-auto rounded-lg border border-gray-200 bg-gray-100">
          {s.pages === 0 && (
            <p className="p-4 text-sm text-gray-700">
              The original is no longer here. The app keeps it only in memory, until you add the rows or the app restarts.
              To see it, delete this statement and upload the PDF again.
            </p>
          )}
          {Array.from({ length: s.pages }, (_, i) => {
            const src = `${BASE}/statements/${s.id}/pages/${i + 1}`
            return (
              <a key={src} href={src} target="_blank" rel="noreferrer" title="Open this page larger">
                {/* eslint-disable-next-line @next/next/no-img-element -- next/image would keep a copy on disk */}
                <img src={src} alt={`Page ${i + 1} of ${s.pages}`} className="mb-2 w-full min-w-[36rem] bg-white lg:min-w-0" />
              </a>
            )
          })}
        </div>
        <div tabIndex={0} role="region" aria-label="What was read" className="h-[70vh] overflow-auto rounded-lg border border-gray-200">
          <table className="w-full text-xs">
            <caption className="p-2 text-left text-gray-600">{s.rows.length} rows read, in the order of the file</caption>
            <tbody className="divide-y divide-gray-100">
              {s.rows.map((r) => (
                <tr key={r.index} className="align-top">
                  <td className="whitespace-nowrap p-2 text-gray-600">{shortDate(r.date)}</td>
                  <td className="break-words py-2">
                    {r.description || 'No description'}
                    {r.line_type && LINE_TYPES[r.line_type] && (
                      <span className="block text-gray-600">
                        {LINE_TYPES[r.line_type]}{r.installment_no && r.installment_total ? ` ${r.installment_no} of ${r.installment_total}` : ''}
                      </span>
                    )}
                  </td>
                  <td className="whitespace-nowrap p-2 text-right font-medium tabular-nums">{r.direction === 'credit' ? '+' : ''}{r.amount.toLocaleString('en-US', { minimumFractionDigits: 2 })}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </details>
  )
}

export default function StatementReview({ statement, categories, onDone, onCancel }: {
  statement: Statement
  categories: Category[]
  onDone: (message: string) => void
  onCancel: () => void
}) {
  const [decisions, setDecisions] = useState<Record<string, string>>({})
  const [ticked, setTicked] = useState<Record<string, boolean>>({})
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  // "BILLPAYMENT" can be a different shop every time, so a group can be answered row by row.
  const [split, setSplit] = useState<string[]>([])
  const groups = useMemo(() => group(statement.rows).flatMap((g): Group[] =>
    split.includes(g.key) ? g.rows.map((r) => ({ key: `${g.key}|${r.index}`, rows: [r], first: r, single: true })) : [g],
  ), [statement, split])
  const duplicates = groups.filter((g) => g.first.duplicate)
  const asks = groups.filter((g) => !g.first.duplicate && !g.first.matched_by)
  const sorted = groups.filter((g) => !g.first.duplicate && g.first.matched_by)
  const isTicked = (g: Group) => ticked[g.key] ?? g.first.include
  const decided = (g: Group) => (g.key in decisions ? decode(decisions[g.key]) : g.first)
  const spending = groups.filter((g) => isTicked(g) && decided(g).kind === 'expense')
    .reduce((sum, g) => sum + (g.first.direction === 'debit' ? 1 : -1) * total(g.rows), 0)
  const unanswered = asks.filter((g) => isTicked(g) && encode(decided(g)) === '').length

  const submit = async () => {
    setBusy(true)
    setError('')
    try {
      const rows = groups.flatMap((g) => {
        const d = decided(g)
        return g.rows.map((r) => ({
          index: r.index, include: isTicked(g), kind: d.kind, category_id: d.category_id, purpose: d.purpose,
          source: d.source, edited: !g.single && !!decisions[g.key],
        }))
      })
      const r = await api.post<{ expenses: number; income: number; transfers: number; skipped_duplicates: number; messages_left: number }>(
        `/statements/${statement.id}/import`, { rows })
      onDone(`Added ${r.expenses} expenses, ${r.income} income and ${r.transfers} transfers.` +
        (r.skipped_duplicates ? ` ${r.skipped_duplicates} rows were already in your books and were skipped.` : '') +
        (r.messages_left ? ` ${r.messages_left} purchases from SMS of this round are not on the bill. They stay on the Expenses page.` : ''))
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }

  const row = (g: Group) => {
    const credit = g.first.direction === 'credit'
    const name = g.first.description || 'No description'
    const dates = g.rows.map((r) => r.date).sort()
    return (
      <li key={g.key} className="grid grid-cols-[auto_1fr_auto] items-start gap-x-3 gap-y-2 py-3 sm:grid-cols-[auto_1fr_auto_15rem]">
        <input type="checkbox" checked={isTicked(g)} aria-label={`Include ${name}`} className="mt-1 h-4 w-4"
               onChange={(e) => setTicked({ ...ticked, [g.key]: e.target.checked })} />
        <div className="min-w-0">
          <p className="break-words text-sm font-medium">{name}</p>
          <p className="text-xs text-gray-600">
            {g.rows.length > 1 ? `${g.rows.length} times, ${shortDate(dates[0])} to ${shortDate(dates[dates.length - 1])}` : shortDate(dates[0])}
            {g.first.installment_no && g.first.installment_total ? `, installment ${g.first.installment_no} of ${g.first.installment_total}` : ''}
            {g.first.matched_by === 'remembered' && ', same as last time'}
            {g.rows.length > 1 && (
              <> · <button onClick={() => setSplit([...split, g.key])} className="text-indigo-700 underline">answer one by one</button></>
            )}
          </p>
        </div>
        <p className="whitespace-nowrap text-right text-sm font-semibold tabular-nums">{credit ? '+' : ''}{baht(total(g.rows))}</p>
        <select aria-label={`What is ${name}?`} value={decisions[g.key] ?? encode(g.first)} disabled={!isTicked(g)}
                onChange={(e) => setDecisions({ ...decisions, [g.key]: e.target.value })}
                className="form-input col-span-3 sm:col-span-1">
          {!credit && <option value="">What is this?</option>}
          {(!credit || g.first.kind === 'expense') && (
            <optgroup label="Spending">
              {[...categories].sort((a, b) => a.name.localeCompare(b.name)).map((c) => <option key={c.id} value={`expense:${c.id}`}>{c.name}</option>)}
            </optgroup>
          )}
          <optgroup label="Moved, not spent">
            {Object.entries(PURPOSES).map(([k, v]) => <option key={k} value={`transfer:${k}`}>{v}</option>)}
          </optgroup>
          {credit && (
            <optgroup label="Income">
              {Object.entries(SOURCES).map(([k, v]) => <option key={k} value={`income:${k}`}>{v}</option>)}
            </optgroup>
          )}
        </select>
      </li>
    )
  }

  return (
    <div className="space-y-5 pb-44 sm:pb-24">
      <div>
        <button onClick={onCancel} className="text-sm text-indigo-700 underline">Back to statements</button>
        <h1 className="mt-1 text-2xl font-bold">Check before it counts</h1>
        <p className="break-words text-sm text-gray-600">{statement.filename}</p>
      </div>
      {statement.check && (
        <p className={`rounded-lg px-3 py-2 text-sm ${statement.check.ok ? 'bg-emerald-50 text-emerald-900' : 'bg-amber-50 text-amber-900'}`}>
          <span aria-hidden>{statement.check.ok ? '✓' : '!'}</span> {statement.check.message}
        </p>
      )}
      <Compare statement={statement} />
      {asks.length > 0 && (
        <section className="card">
          <h2 className="font-semibold">{asks.length} {asks.length === 1 ? 'question' : 'questions'} for you</h2>
          <p className="text-sm text-gray-600">The statement does not say what these are. An answer for a payee is remembered for next time.</p>
          <ul className="mt-2 divide-y divide-gray-100">{asks.map(row)}</ul>
        </section>
      )}
      {sorted.length > 0 && (
        <details className="card" open={asks.length === 0}>
          <summary className="cursor-pointer font-semibold">{sorted.length} already sorted. Open to check them</summary>
          <ul className="mt-2 divide-y divide-gray-100">{sorted.map(row)}</ul>
        </details>
      )}
      {duplicates.length > 0 && (
        <details className="card">
          <summary className="cursor-pointer font-semibold">{duplicates.length} already in your books, left out</summary>
          <ul className="mt-2 divide-y divide-gray-100">{duplicates.map(row)}</ul>
        </details>
      )}
      <div className="fixed inset-x-0 bottom-0 border-t border-gray-200 bg-white p-3 md:left-56">
        <div className="flex max-w-5xl items-center justify-between gap-3 md:px-3">
          <div className="text-sm">
            <p><b>{baht(spending)}</b> of spending</p>
            {unanswered > 0 && <p className="text-xs text-gray-600">{unanswered} unanswered will be Uncategorized</p>}
            {error && <p role="alert" className="text-xs text-red-700">{error}</p>}
          </div>
          <button onClick={submit} disabled={busy} className="btn btn-primary">{busy ? 'Adding…' : 'Add to my books'}</button>
        </div>
      </div>
    </div>
  )
}
