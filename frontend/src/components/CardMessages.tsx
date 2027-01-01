'use client'
import Link from 'next/link'
import { useEffect, useState } from 'react'
import { api } from '@/lib/api'
import { CardReader } from '@/lib/types'

const PROGRAM = 'Expense Card Messages'

/** Turns on reading the bank's SMS about the credit card, and shows what was found. */
export default function CardMessages() {
  const [reader, setReader] = useState<CardReader | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    api.get<CardReader>('/card-reader').then(setReader).catch((e) => setError(e.message))
  }, [])

  // The owner turns the switch on in System Settings, so look again until the Mac lets the reader in.
  useEffect(() => {
    if (reader?.state !== 'no_access' || busy) return
    const timer = setTimeout(() => {
      api.post<CardReader>('/card-reader/check', {}).then(setReader).catch(() => setReader({ ...reader }))
    }, 4000)
    return () => clearTimeout(timer)
  }, [reader, busy])

  const run = async (action: () => Promise<CardReader>) => {
    setBusy(true)
    setError('')
    try {
      setReader(await action())
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  const connect = () => run(() => api.post('/card-reader/connect', {}))
  const check = () => run(() => api.post('/card-reader/check', {}))
  const disconnect = () => {
    if (confirm(`Stop reading the bank's SMS? The expenses stay. You can also turn off ${PROGRAM} under Full Disk Access on the Mac.`)) {
      run(() => api.del('/card-reader'))
    }
  }

  if (!reader?.available) return null
  const { state } = reader
  return (
    <section className="card space-y-3 text-sm">
      <h2 className="text-base font-semibold">Card purchases from iMessage</h2>
      {error && <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-red-800">{error}</p>}

      <div role="status" className="space-y-3">
        {state === 'off' && (
          <p>The SMS that BANGKOKBANK sends for each card purchase can go to Expenses by itself, old ones too. Only those messages are read, on this Mac.</p>
        )}
        {state === 'no_access' && (
          <>
            <p className="font-medium">One step is left, on the Mac:</p>
            <ol className="list-decimal space-y-1 pl-5">
              <li>Open System Settings, Privacy &amp; Security, Full Disk Access. It should be open already.</li>
              <li>Turn on <b>{PROGRAM}</b>. Not in the list? Drag it there from the Finder window.</li>
              <li>Already on? Turn it off and on again.</li>
            </ol>
            <p className="text-gray-600">This page notices it by itself.</p>
          </>
        )}
        {state === 'no_messages' && (
          <>
            <p className="font-medium">There is no SMS from BANGKOKBANK on this Mac yet. To get them here:</p>
            <ol className="list-decimal space-y-1 pl-5">
              <li>On the iPhone: Settings, your name, iCloud, Messages, turn on Use on this iPhone. This brings the old messages.</li>
              <li>On the Mac: Messages, Settings, iMessage, turn on Messages in iCloud, with the same Apple Account.</li>
              <li>On the iPhone: Settings, Apps, Messages, Text Message Forwarding, turn on this Mac. This brings the new ones.</li>
            </ol>
            <p className="text-gray-600">Old messages can take a while to arrive. The app looks again every 5 minutes.</p>
          </>
        )}
        {state === 'failed' && <p>The last try did not work. The app tries again every 5 minutes.</p>}
        {state === 'ok' && (
          <p>
            <span className="text-emerald-800">✓ Connected.</span> {reader.purchases} card purchases in {reader.messages} SMS, {reader.added} new
            {' '}at the last look, {new Date(reader.read_at!).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}.
            {' '}Purchases from before your first statement are only on the <Link href="/card" className="underline">Credit card</Link> page.
            {!!reader.unread && ` ${reader.unread} SMS about the card could not be read.`}
          </p>
        )}
      </div>

      <div className="flex flex-wrap gap-2">
        {state === 'off' && <button onClick={connect} disabled={busy} className="btn btn-primary">{busy ? 'Connecting…' : 'Connect iMessage'}</button>}
        {state === 'no_access' && <button onClick={connect} disabled={busy} className="btn btn-primary">Open it on the Mac again</button>}
        {state !== 'off' && state !== 'no_access' && <button onClick={check} disabled={busy} className="btn btn-secondary">{busy ? 'Looking…' : 'Check now'}</button>}
        {state !== 'off' && <button onClick={disconnect} disabled={busy} className="btn btn-secondary">Disconnect</button>}
      </div>
    </section>
  )
}
