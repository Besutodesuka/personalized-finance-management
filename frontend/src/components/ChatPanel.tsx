'use client'
import { usePathname } from 'next/navigation'
import { useCallback, useEffect, useRef, useState } from 'react'
import Markdown from '@/components/Markdown'
import { api, BASE } from '@/lib/api'
import { currentScreen, refreshScreen, useCurrentScreen } from '@/lib/screen'

interface Action {
  ok: boolean
  action?: string
  summary?: string
  error?: string
  change_id?: string
  undone?: boolean
  pending_id?: string
  /** Only in chats saved before actions had a summary. */
  description?: string
  name?: string
  amount?: number
}

/** What happened to an action after the answer arrived. */
type Outcome = Partial<Action> & { note?: string; declined?: boolean; busy?: boolean }

interface Message {
  role: 'user' | 'assistant'
  content: string
  thinking?: string
  actions?: Action[]
}

interface Session {
  id: string
  title: string
  updated_at: string
  message_count: number
}

const WELCOME: Message = {
  role: 'assistant',
  content:
    "Hi! I'm your finance assistant. Tell me about expenses (\"I spent 150 on coffee at Relax\") or ask about what is on this page. I can add and update records directly.",
}
const OPEN_KEY = 'chat-open'
/** The app says something every 5 seconds, so after this long the line is dead. */
const DEAD_LINE = 20_000

interface Saved {
  messages: Message[]
  /** The Mac is still working out the answer. */
  running: boolean
}

/** A saved conversation as it is shown. A question at the end waits for its answer, or the answer broke off. */
function shown({ messages, running }: Saved): Message[] {
  const waiting = running || messages[messages.length - 1]?.role === 'user'
  return [WELCOME, ...messages, ...(waiting ? [{ role: 'assistant' as const, content: running ? '' : 'The answer stopped early. Ask again.' }] : [])]
}

function ThinkingBlock({ text, live }: { text: string; live?: boolean }) {
  const [open, setOpen] = useState(live ?? false)
  return (
    <div className="max-w-[90%] mb-1">
      <button onClick={() => setOpen((o) => !o)} aria-expanded={open}
              className="text-xs text-gray-500 hover:text-gray-700 flex items-center gap-1">
        <span aria-hidden>{open ? '▾' : '▸'}</span> {live ? 'Thinking…' : 'Thought process'}
      </button>
      {open && (
        <pre className="mt-1 text-xs text-gray-600 bg-gray-50 border border-gray-200 rounded-lg px-3 py-2 whitespace-pre-wrap break-words font-sans leading-relaxed">
          {text}
        </pre>
      )}
    </div>
  )
}

function ActionLine({ action: a, onUndo, onApply, onDecline }: {
  action: Action & Outcome
  onUndo: () => void
  onApply: () => void
  onDecline: () => void
}) {
  const text = a.ok
    ? a.summary ?? [a.action?.replace(/_/g, ' '), a.description ?? a.name, a.amount?.toLocaleString('th-TH')].filter(Boolean).join(' · ')
    : a.error ?? a.summary
  return (
    <div className={`w-full rounded-lg px-3 py-2 text-xs break-words ${
      !a.ok ? 'bg-red-50 text-red-800' : a.declined || (a.note && !a.change_id) ? 'bg-gray-100 text-gray-800' : a.pending_id ? 'bg-amber-50 text-amber-900' : 'bg-emerald-50 text-emerald-900'
    }`}>
      <p>{text}</p>
      {a.note && <p className="mt-1 font-medium text-red-800">{a.note}</p>}
      {a.declined && <p className="mt-1 font-medium">Not changed</p>}
      {a.ok && a.change_id && (a.undone
        ? <p className="mt-1 font-medium">Undone</p>
        : <button onClick={onUndo} disabled={a.busy} className="btn btn-secondary mt-1 !px-2 !py-1 !text-xs">Undo</button>)}
      {a.ok && a.pending_id && (
        <div className="mt-1 flex flex-wrap gap-2">
          <button onClick={onApply} disabled={a.busy} className="btn btn-primary !px-2 !py-1 !text-xs">Yes, change them</button>
          <button onClick={onDecline} disabled={a.busy} className="btn btn-secondary !px-2 !py-1 !text-xs">No</button>
        </div>
      )}
    </div>
  )
}

export default function ChatPanel() {
  const [open, setOpen] = useState(false)
  const [history, setHistory] = useState(false)
  const [messages, setMessages] = useState<Message[]>([WELCOME])
  const [sessions, setSessions] = useState<Session[]>([])
  const [sessionId, setSessionId] = useState<string | null>(null)
  const [model, setModel] = useState('Local model')
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [lost, setLost] = useState(false)
  const [outcomes, setOutcomes] = useState<Record<string, Outcome>>({})
  const [announce, setAnnounce] = useState('')
  const screen = useCurrentScreen()
  const pathname = usePathname()
  const panel = useRef<HTMLDivElement>(null)
  const field = useRef<HTMLInputElement>(null)
  const opener = useRef<HTMLButtonElement>(null)
  const list = useRef<HTMLDivElement>(null)
  const focusNext = useRef<'field' | 'opener' | null>(null)
  const started = useRef(false)
  // A conversation that arrives late must not replace what is on the screen by then.
  const wanted = useRef(0)

  const show = useCallback((next: boolean) => {
    focusNext.current = next ? 'field' : 'opener'
    sessionStorage.setItem(OPEN_KEY, next ? '1' : '')
    setOpen(next)
  }, [])

  useEffect(() => {
    const url = new URL(window.location.href)
    if (url.searchParams.get('chat') === 'open') {
      url.searchParams.delete('chat')
      window.history.replaceState(null, '', url)
      show(true)
    } else if (sessionStorage.getItem(OPEN_KEY)) {
      setOpen(true)
    }
  }, [pathname, show])

  useEffect(() => {
    if (focusNext.current === 'field' && open) field.current?.focus()
    else if (focusNext.current === 'opener' && !open) opener.current?.focus()
    else return
    focusNext.current = null
  }, [open])

  const loadSessions = useCallback(async () => {
    try {
      const res = await api.get<{ sessions: Session[] }>('/chat/sessions')
      setSessions(res.sessions)
      return res.sessions
    } catch {
      return []
    }
  }, [])

  /** Waits for an answer that the Mac is working out, also through a phone that was locked or offline. */
  const follow = useCallback(async (id: string, mine: number) => {
    let answer = ''
    setLoading(true)
    while (mine === wanted.current) {
      await new Promise((r) => setTimeout(r, 2000))
      try {
        const saved = await api.get<Saved>(`/chat/sessions/${id}/messages`)
        if (mine !== wanted.current) break
        setLost(false)
        const now = shown(saved)
        setMessages(now)
        if (saved.running) continue
        const last = now[now.length - 1]
        if (last.actions?.some((a) => a.change_id)) refreshScreen()
        answer = last.content
        break
      } catch (e) {
        if ((e as Error).message === 'Session not found') break
        setLost(true)
      }
    }
    setLost(false)
    setLoading(false)
    return answer
  }, [])

  const openSession = useCallback(async (id: string) => {
    const mine = ++wanted.current
    setSessionId(id)
    setHistory(false)
    try {
      const saved = await api.get<Saved>(`/chat/sessions/${id}/messages`)
      if (mine !== wanted.current) return
      setOutcomes({})
      setMessages(shown(saved))
      if (saved.running) setAnnounce(await follow(id, mine))
    } catch {
      if (mine === wanted.current) setMessages([WELCOME])
    }
  }, [follow])

  // The first time the panel opens: model name and the newest conversation.
  useEffect(() => {
    if (!open || started.current) return
    started.current = true
    const before = wanted.current
    api.get<{ model: string }>('/health').then((h) => h.model && setModel(h.model)).catch(() => {})
    loadSessions().then((all) => {
      if (all.length > 0 && wanted.current === before) openSession(all[0].id)
    })
  }, [open, loadSessions, openSession])

  useEffect(() => {
    if (list.current) list.current.scrollTop = list.current.scrollHeight
  }, [messages, open, history])

  // Cleared again, so the answer is not on the page twice.
  useEffect(() => {
    if (!announce) return
    const timer = setTimeout(() => setAnnounce(''), 1500)
    return () => clearTimeout(timer)
  }, [announce])

  const newChat = () => {
    if (loading) return
    wanted.current++
    setSessionId(null)
    setMessages([WELCOME])
    setOutcomes({})
    setHistory(false)
    field.current?.focus()
  }

  const deleteSession = async (id: string) => {
    try {
      await api.del(`/chat/sessions/${id}`)
    } catch {}
    panel.current?.focus()
    const all = await loadSessions()
    if (id !== sessionId) return
    if (all.length > 0) openSession(all[0].id)
    else newChat()
  }

  const outcome = (key: string, next: Outcome) => setOutcomes((all) => ({ ...all, [key]: { ...all[key], ...next } }))

  /** POST for Undo, Yes and No. A 404 or 409 is final, so `gone` takes the buttons away. */
  const change = async <T,>(key: string, path: string, done: (result: T) => Outcome, gone: Outcome) => {
    panel.current?.focus()
    outcome(key, { busy: true, note: undefined })
    try {
      const res = await fetch(BASE + path, { method: 'POST' })
      const body = await res.json().catch(() => ({}))
      if (!res.ok) {
        const note = typeof body.detail === 'string' ? body.detail : `Request failed (${res.status})`
        outcome(key, { busy: false, note, ...(res.status === 404 || res.status === 409 ? gone : {}) })
        setAnnounce(note)
        return
      }
      const next = done(body as T)
      outcome(key, { busy: false, ...next })
      setAnnounce(next.undone ? 'Undone' : next.declined ? 'Not changed' : next.summary ?? next.error ?? 'Changed')
      refreshScreen()
    } catch {
      outcome(key, { busy: false, note: 'Could not reach the app. Try again.' })
    }
  }

  const send = async () => {
    const msg = input.trim()
    if (!msg || loading) return
    const mine = ++wanted.current
    setInput('')
    setHistory(false)
    setAnnounce('')
    // The empty assistant message is what we stream into.
    setMessages((prev) => [...prev, { role: 'user', content: msg }, { role: 'assistant', content: '', thinking: '', actions: [] }])
    setLoading(true)

    const patchLast = (fn: (m: Message) => Message) =>
      setMessages((prev) => prev.map((m, i) => (i === prev.length - 1 ? fn(m) : m)))
    let reply = ''
    const summaries: string[] = []
    const fail = (message: string) => {
      reply = message
      patchLast((m) => ({ ...m, content: message }))
    }

    let id = ''
    const connection = new AbortController()
    let silence: ReturnType<typeof setTimeout> | undefined
    const heard = () => {
      clearTimeout(silence)
      silence = setTimeout(() => connection.abort(), DEAD_LINE)
    }

    try {
      heard()
      const res = await fetch(`${BASE}/chat/stream`, {
        method: 'POST',
        signal: connection.signal,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: msg, session_id: sessionId, screen: currentScreen() }),
      })
      if (res.status === 409) return fail((await res.json()).detail)
      if (!res.ok || !res.body) throw new Error('no stream')

      const reader = res.body.getReader()
      const decoder = new TextDecoder()
      let buf = ''
      let finished = false

      while (true) {
        const { done, value } = await reader.read()
        if (done) break
        heard()
        buf += decoder.decode(value, { stream: true })
        const parts = buf.split('\n\n')
        buf = parts.pop() ?? ''
        for (const part of parts) {
          const line = part.trim()
          if (!line.startsWith('data:')) continue
          const ev = JSON.parse(line.slice(5).trim())
          if (ev.type === 'session') {
            id = ev.session_id
            setSessionId(id)
          } else if (ev.type === 'thinking') {
            patchLast((m) => ({ ...m, thinking: (m.thinking ?? '') + ev.delta }))
          } else if (ev.type === 'content') {
            reply += ev.delta
            patchLast((m) => ({ ...m, content: m.content + ev.delta }))
          } else if (ev.type === 'action') {
            const a: Action = ev.data
            summaries.push(a.summary ?? a.error ?? '')
            patchLast((m) => ({ ...m, actions: [...(m.actions ?? []), a] }))
            if (a.change_id) refreshScreen()
          } else if (ev.type === 'done') {
            finished = true
            reply = ev.reply || reply
            patchLast((m) => ({ ...m, content: ev.reply || m.content, actions: ev.actions ?? m.actions }))
          } else if (ev.type === 'error') {
            finished = true
            fail(ev.message)
          }
        }
      }
      if (!finished) throw new Error('cut off')
    } catch {
      if (!id) return fail('Connection error. Check that the app is running.')
      setLost(true)
      reply = await follow(id, mine)
    } finally {
      clearTimeout(silence)
      setLoading(false)
      setAnnounce([...summaries, reply].filter(Boolean).join('. '))
      loadSessions() // titles and order
    }
  }

  const rows = screen?.rows?.length
  const sees = !screen
    ? 'nothing on this page'
    : screen.title + (rows === undefined ? '' : ` · ${rows > 60 ? `first 60 of ${rows}` : rows} ${rows === 1 ? 'row' : 'rows'}`)

  return (
    <>
      <div aria-live="polite" className="sr-only">{announce}</div>
      {!open && (
        <button ref={opener} onClick={() => show(true)} aria-label="Open chat"
                className="chat-button fixed bottom-4 right-4 z-30 flex h-14 w-14 items-center justify-center rounded-full bg-indigo-600 text-2xl text-white shadow-lg hover:bg-indigo-700">
          <span aria-hidden>💬</span>
        </button>
      )}
      {open && (
        <div ref={panel} role="dialog" aria-label="Chat" tabIndex={-1}
             onKeyDown={(e) => e.key === 'Escape' && !e.nativeEvent.isComposing && show(false)}
             className="chat-panel fixed inset-x-0 bottom-0 z-30 flex h-[85dvh] flex-col gap-2 rounded-t-2xl border border-gray-200 bg-white p-3 shadow-2xl focus:outline-none md:left-auto md:top-0 md:h-dvh md:w-[400px] md:rounded-none xl:sticky xl:ml-auto xl:shrink-0 xl:self-start xl:shadow-none">
          <div className="flex items-center gap-2">
            <h2 className="font-bold">Chat</h2>
            <span className="badge min-w-0 truncate" title={model}>{model}</span>
            <button onClick={() => setHistory((h) => !h)} aria-expanded={history} className="btn btn-secondary ml-auto shrink-0 !px-2">
              History
            </button>
            <button onClick={newChat} disabled={loading} className="btn btn-secondary shrink-0 !px-2">New chat</button>
            <button onClick={() => show(false)} aria-label="Close chat" className="btn-icon shrink-0">✕</button>
          </div>

          {history && (
            <ul aria-label="Earlier chats" className="max-h-48 shrink-0 space-y-1 overflow-y-auto border-y border-gray-100 py-2">
              {sessions.length === 0 && <li className="px-1 text-xs text-gray-500">No past chats yet.</li>}
              {sessions.map((s) => (
                <li key={s.id} className={`flex items-center gap-1 rounded-lg text-sm ${s.id === sessionId ? 'bg-indigo-100 text-indigo-800' : 'hover:bg-gray-100'}`}>
                  <button onClick={() => openSession(s.id)} disabled={loading} aria-current={s.id === sessionId || undefined}
                          className="min-w-0 flex-1 truncate px-2 py-1.5 text-left">
                    {s.title || 'New chat'}
                  </button>
                  <button onClick={() => deleteSession(s.id)} disabled={loading} aria-label={`Delete chat ${s.title || 'New chat'}`}
                          className="px-2 py-1.5 text-xs text-gray-500 hover:text-red-600">
                    ✕
                  </button>
                </li>
              ))}
            </ul>
          )}

          <div ref={list} className="min-h-0 flex-1 space-y-4 overflow-y-auto overscroll-contain">
            {messages.map((m, i) => {
              const live = loading && i === messages.length - 1
              return (
                <div key={i} className={`flex flex-col ${m.role === 'user' ? 'items-end' : 'items-start'}`}>
                  {m.role === 'assistant' && m.thinking ? <ThinkingBlock text={m.thinking} live={live} /> : null}
                  {m.actions && m.actions.length > 0 && (
                    <div className="mb-1 flex w-[90%] flex-col gap-1">
                      {m.actions.map((a, j) => {
                        const key = a.pending_id ?? a.change_id ?? `${i}.${j}`
                        const now = { ...a, ...outcomes[key] }
                        return (
                          <ActionLine key={j} action={now}
                            onUndo={() => change(key, `/changes/${now.change_id}/undo`, () => ({ undone: true }), { change_id: undefined })}
                            onApply={() => change<Action>(key, `/changes/pending/${now.pending_id}/apply`,
                              (applied) => ({ ...applied, pending_id: undefined }), { pending_id: undefined })}
                            onDecline={() => change(key, `/changes/pending/${now.pending_id}/decline`,
                              () => ({ pending_id: undefined, declined: true }), { pending_id: undefined })} />
                        )
                      })}
                    </div>
                  )}
                  {m.content && (
                    <div className={`max-w-[90%] rounded-xl px-4 py-2.5 text-sm leading-relaxed break-words ${
                      m.role === 'user' ? 'bg-indigo-600 text-white whitespace-pre-wrap' : 'bg-gray-100 text-gray-900 min-w-0'
                    }`}>
                      {m.role === 'assistant' ? <Markdown>{m.content}</Markdown> : m.content}
                    </div>
                  )}
                  {live && (lost || (!m.content && !m.thinking)) && (
                    <span className="text-xs text-gray-500">{lost ? 'Connection lost. Connecting again…' : 'thinking…'}</span>
                  )}
                </div>
              )
            })}
          </div>

          <p className="truncate text-xs text-gray-600" title={`Sees: ${sees}`}>Sees: {sees}</p>
          <div className="flex gap-2">
            {/* Not disabled while an answer streams: that would drop the keyboard focus. */}
            <input ref={field} type="text" aria-label="Message" value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && !e.nativeEvent.isComposing && send()}
              placeholder="I spent 200 on coffee" className="form-input min-w-0 flex-1 !text-base md:!text-sm" />
            <button onClick={send} disabled={loading || !input.trim()} className="btn btn-primary">Send</button>
          </div>
        </div>
      )}
    </>
  )
}
