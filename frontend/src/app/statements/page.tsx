'use client'
import Link from 'next/link'
import { useCallback, useEffect, useRef, useState } from 'react'
import CardMessages from '@/components/CardMessages'
import StatementReview from '@/components/StatementReview'
import { api } from '@/lib/api'
import { useScreen } from '@/lib/screen'
import { Category, ProviderList, Statement, StatementSummary } from '@/lib/types'
import { baht, shortDate } from '@/lib/utils'

const TYPES = { bank: 'Bank account', credit_card: 'Credit card' }

function Reading({ s }: { s: StatementSummary }) {
  const { done = 0, total = null, latest = null, seconds = 0 } = s.progress ?? {}
  const card = s.doc_type === 'credit_card'
  const label = done === 0 ? 'Reading the document…' : card ? 'Reading transactions…' : 'Sorting transactions…'
  // A card's total is counted from the lines of the PDF, so it can be off by a few.
  const count = done === 0 ? '' : total ? `${done} of ${card ? 'about ' : ''}${total}` : `${done} so far`
  return (
    <div className="w-full text-sm">
      <div className="flex justify-between gap-3">
        <span role="status">{label}</span>
        <span className="whitespace-nowrap tabular-nums">{count}</span>
      </div>
      <div className="progress-bar" role="progressbar" aria-label={`Reading ${s.filename}`}
           aria-valuemin={0} aria-valuemax={total ?? undefined}
           aria-valuenow={done && total ? done : undefined} aria-valuetext={count || undefined}>
        {done && total
          ? <div className="progress-fill bg-indigo-600 duration-1000 ease-linear motion-reduce:transition-none"
                 style={{ width: `${(done / total) * 100}%` }} />
          : <div className="progress-wait bg-indigo-600" />}
      </div>
      <div className="flex justify-between gap-3 text-xs text-gray-600">
        <span className="min-w-0 truncate">
          {latest ? `${latest.description}${typeof latest.amount === 'number' ? `, ${baht(latest.amount)}` : ''}` : 'Usually under a minute'}
        </span>
        <span className="tabular-nums">{Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, '0')}</span>
      </div>
    </div>
  )
}

export default function StatementsPage() {
  const [statements, setStatements] = useState<StatementSummary[] | null>(null)
  const [categories, setCategories] = useState<Category[]>([])
  const [ai, setAi] = useState<ProviderList | null>(null)
  const [provider, setProvider] = useState('')
  const [review, setReview] = useState<Statement | null>(null)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const form = useRef<HTMLFormElement>(null)

  const load = useCallback(async () => {
    try {
      setStatements(await api.get<StatementSummary[]>('/statements'))
    } catch (e) {
      setError((e as Error).message)
    }
  }, [])

  useEffect(() => {
    load()
    api.get<Category[]>('/categories').then(setCategories).catch((e) => setError(e.message))
    api.get<ProviderList>('/statements/providers').then((p) => { setAi(p); setProvider(p.default) }).catch((e) => setError(e.message))
  }, [load])

  const reading = statements?.some((s) => s.status === 'processing') ?? false
  useEffect(() => {
    if (!reading) return
    const timer = setInterval(load, 1000)
    return () => clearInterval(timer)
  }, [reading, load])

  useScreen(review ? {
    page: 'statements',
    title: `Checking ${review.filename}`,
    filters: { statement_id: review.id },
    rows: review.rows.map(({ index, date, description, amount, kind }) => ({ index, date, description, amount, kind })),
  } : {
    page: 'statements',
    title: 'Statements',
    rows: statements?.map((s) => ({
      id: s.id, filename: s.filename, bank: s.bank, type: s.doc_type, status: s.status,
      period: [s.period_start, s.period_end].filter(Boolean).join(' to '),
    })),
  }, load)

  const upload = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    setBusy(true)
    setError('')
    setMessage('')
    try {
      await api.upload('/statements', new FormData(e.currentTarget))
      // Not form.reset(): that would also put the reader back to Claude.
      for (const name of ['file', 'password']) (form.current!.elements.namedItem(name) as HTMLInputElement).value = ''
      await load()
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const open = async (id: string) => {
    setError('')
    setMessage('')
    try {
      setReview(await api.get<Statement>(`/statements/${id}`))
      window.scrollTo(0, 0)
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const remove = async (s: StatementSummary) => {
    const extra = s.status === 'imported' ? ' and every expense, income and transfer it added' : ''
    if (!confirm(`Delete ${s.filename}${extra}?`)) return
    try {
      await api.del(`/statements/${s.id}`)
      await load()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  if (review) {
    return <StatementReview statement={review} categories={categories} onCancel={() => setReview(null)}
                            onDone={(m) => { setReview(null); setMessage(m); load() }} />
  }

  const chosen = ai?.providers.find((p) => p.id === provider)
  return (
    <div className="space-y-5">
      <h1 className="text-2xl font-bold">Statements</h1>
      {error && <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800">{error}</p>}
      {message && (
        <p role="status" className="rounded-lg bg-emerald-50 px-3 py-2 text-sm text-emerald-900">
          {message} <Link href="/" className="underline">See the overview</Link>
        </p>
      )}

      <form ref={form} onSubmit={upload} className="card grid gap-x-4 sm:grid-cols-2">
        <div className="form-group sm:col-span-2">
          <label htmlFor="file" className="form-label">PDF from the bank app</label>
          <input id="file" name="file" type="file" accept="application/pdf,.pdf" required className="form-input" />
          <p className="mt-1 text-xs text-gray-600">
            Only a PDF works here. For a photo of a payment slip, use “Add from photos” on <Link href="/expenses" className="underline">Expenses</Link>.
          </p>
        </div>
        <div className="form-group">
          <label htmlFor="password" className="form-label">PDF password, if it has one</label>
          <input id="password" name="password" type="password" autoComplete="off" className="form-input" />
        </div>
        <div className="form-group">
          <label htmlFor="doc_type" className="form-label">Kind of statement</label>
          <select id="doc_type" name="doc_type" className="form-input">
            <option value="auto">Find out from the file</option>
            <option value="bank">Bank account</option>
            <option value="credit_card">Credit card</option>
          </select>
        </div>
        <div className="form-group">
          <label htmlFor="provider" className="form-label">Read with</label>
          <select id="provider" name="provider" value={provider} onChange={(e) => setProvider(e.target.value)} className="form-input">
            {ai?.providers.map((p) => (
              <option key={p.id} value={p.id} disabled={!p.available}>{p.label}, {p.model}{p.available ? '' : ' (not running or not installed)'}</option>
            ))}
          </select>
        </div>
        <div className="flex items-end pb-4">
          <button disabled={busy || !chosen?.available} className="btn btn-primary w-full justify-center">{busy ? 'Uploading…' : 'Read this PDF'}</button>
        </div>
        <p className="text-xs text-gray-600 sm:col-span-2">
          The PDF and its password stay on this computer and are not saved.{' '}
          {provider === 'claude' && 'Claude receives the text of the transactions. A card statement also contains your printed name and address. Long account numbers are cut to their last 4 digits.'}
        </p>
      </form>

      <CardMessages />

      <section className="card">
        <h2 className="font-semibold">Uploaded</h2>
        {statements?.length === 0 && <p className="mt-2 text-sm text-gray-600">Nothing yet.</p>}
        <ul className="mt-2 divide-y divide-gray-100">
          {statements?.map((s) => (
            <li key={s.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
              <div className="min-w-0">
                <p className="break-words text-sm font-medium">
                  {TYPES[s.doc_type]}{s.account_last4 && ` ••${s.account_last4}`}
                  {s.period_end && `, ${s.period_start ? `${shortDate(s.period_start)} to ` : 'closing '}${shortDate(s.period_end)}`}
                </p>
                <p className="break-words text-xs text-gray-600">
                  {s.filename}{s.row_count > 0 && `, ${s.row_count} rows`}{s.total_due !== null && `, ${baht(s.total_due)} due`}
                </p>
                {s.status === 'failed' && <p className="text-sm text-red-700">{s.error}</p>}
              </div>
              <div className="flex items-center gap-2">
                {s.status === 'review' && <button onClick={() => open(s.id)} className="btn btn-primary">Check</button>}
                {s.status === 'imported' && <span className="text-sm text-emerald-800">✓ In your books</span>}
                {s.status !== 'processing' && <button onClick={() => remove(s)} className="btn btn-secondary">Delete</button>}
              </div>
              {s.status === 'processing' && <Reading s={s} />}
            </li>
          ))}
        </ul>
      </section>
    </div>
  )
}
