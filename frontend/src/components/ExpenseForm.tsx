'use client'
import { useState } from 'react'
import { api } from '@/lib/api'
import { Category, Expense, Wallet } from '@/lib/types'
import { today } from '@/lib/utils'
import Modal from '@/components/Modal'

export const TAGS = { planned: 'Planned', unexpected: 'Unexpected' }

interface Props {
  /** Set to edit this expense; leave out to add one. */
  expense?: Expense
  wallets: Wallet[]
  categories: Category[]
  onClose: () => void
  onSaved: () => void
}

/** Mount it to open it. */
export default function ExpenseForm({ expense, wallets, categories, onClose, onSaved }: Props) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const groups = [
    ...wallets.map((w) => ({ label: `${w.icon} ${w.name}`, items: categories.filter((c) => c.wallet_id === w.id) })),
    { label: 'No wallet', items: categories.filter((c) => !wallets.some((w) => w.id === c.wallet_id)) },
  ].filter((g) => g.items.length)
  // An expense whose category was deleted can still be edited without picking a new one.
  const orphan = expense && !categories.some((c) => c.id === expense.category_id)

  const submit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    const fd = new FormData(e.currentTarget)
    const category_id = fd.get('category_id') as string
    const body = {
      date: fd.get('date') as string,
      description: fd.get('description') as string,
      amount: parseFloat(fd.get('amount') as string),
      category_id,
      wallet_id: expense && category_id === expense.category_id
        ? expense.wallet_id
        : categories.find((c) => c.id === category_id)!.wallet_id,
      type: (fd.get('type') as string) || null,
    }
    setBusy(true)
    setError('')
    try {
      if (expense) await api.put(`/expenses/${expense.id}`, body)
      else await api.post('/expenses', body)
      onSaved()
    } catch (err) {
      setError((err as Error).message)
      setBusy(false)
    }
  }

  return (
    <Modal open label={expense ? 'Edit expense' : 'Add expense'} onClose={onClose}>
      <h2 className="text-lg font-semibold mb-4">{expense ? 'Edit expense' : 'Add expense'}</h2>
      <form onSubmit={submit}>
        <div className="form-group">
          <label className="form-label" htmlFor="expense-date">Date</label>
          <input id="expense-date" name="date" type="date" required className="form-input"
                 defaultValue={expense?.date ?? today()} />
        </div>
        <div className="form-group">
          <label className="form-label" htmlFor="expense-description">Description</label>
          <input id="expense-description" name="description" type="text" required autoFocus className="form-input"
                 defaultValue={expense?.description} placeholder="e.g. Starbucks latte" />
        </div>
        <div className="form-group">
          <label className="form-label" htmlFor="expense-amount">Amount (฿)</label>
          <input id="expense-amount" name="amount" type="number" step="0.01" required className="form-input"
                 min={expense ? undefined : 0} defaultValue={expense?.amount} placeholder="0" />
        </div>
        <div className="form-group">
          <label className="form-label" htmlFor="expense-category">Category</label>
          <select id="expense-category" name="category_id" required={!orphan} className="form-input"
                  defaultValue={expense?.category_id ?? ''}>
            {orphan ? <option value={expense.category_id}>Uncategorized</option> : <option value="">— Select category —</option>}
            {groups.map((g) => (
              <optgroup key={g.label} label={g.label}>
                {g.items.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
              </optgroup>
            ))}
          </select>
          {!categories.length && <p className="text-xs text-gray-600">Add a category first, on the Categories page.</p>}
        </div>
        <div className="form-group">
          <label className="form-label" htmlFor="expense-tag">Tag</label>
          <select id="expense-tag" name="type" className="form-input" defaultValue={expense?.type ?? ''}>
            <option value="">No tag</option>
            {Object.entries(TAGS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </div>
        {error && <p role="alert" className="mb-3 text-sm text-red-700">{error}</p>}
        <div className="flex gap-2 justify-end mt-2">
          <button type="button" className="btn btn-secondary" onClick={onClose}>Cancel</button>
          <button type="submit" className="btn btn-primary" disabled={busy}>Save</button>
        </div>
      </form>
    </Modal>
  )
}
