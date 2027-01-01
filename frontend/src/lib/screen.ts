'use client'
import { useEffect, useRef, useSyncExternalStore } from 'react'

export interface Screen {
  page: string
  title: string
  filters?: Record<string, string>
  /** Each visible row with its `id`; the server keeps the first 60. */
  rows?: Record<string, string | number | null>[]
  totals?: Record<string, string | number>
}

interface Entry {
  screen: Screen | null
  json: string
  refresh: () => void
}

let current: Entry | null = null
let shown: Screen | null = null
const listeners = new Set<() => void>()

function publish() {
  shown = current?.screen ?? null
  listeners.forEach((l) => l())
}

function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => { listeners.delete(listener) }
}

/** A page tells the chat what it shows, and how to load its data again after the chat changed something. */
export function useScreen(screen: Screen | null, refresh: () => void): void {
  const entry = useRef<Entry>({ screen: null, json: 'null', refresh })
  // Pages build a new object on every render, so only a change in its content counts.
  useEffect(() => {
    const own = entry.current
    own.refresh = refresh
    const json = JSON.stringify(screen)
    if (current === own && json === own.json) return
    own.screen = screen
    own.json = json
    current = own
    publish()
  })
  useEffect(() => {
    const own = entry.current
    return () => {
      if (current !== own) return
      current = null
      publish()
    }
  }, [])
}

export const useCurrentScreen = () => useSyncExternalStore(subscribe, () => shown, () => null)
/** Read at the moment a message is sent. */
export const currentScreen = () => current?.screen ?? null
export const refreshScreen = () => current?.refresh()
