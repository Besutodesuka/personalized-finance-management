'use client'
import { ReactNode, useEffect } from 'react'

interface Props {
  open: boolean
  /** Read out by a screen reader when the window opens. */
  label: string
  onClose: () => void
  children: ReactNode
}

export default function Modal({ open, label, onClose, children }: Props) {
  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])

  if (!open) return null
  return (
    <div
      className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4"
      onClick={(e) => e.target === e.currentTarget && onClose()}
    >
      <div role="dialog" aria-modal="true" aria-label={label} className="bg-white rounded-xl shadow-xl w-full max-w-md max-h-full overflow-y-auto p-6 relative">
        <button
          onClick={onClose}
          aria-label="Close"
          className="absolute top-4 right-4 text-gray-400 hover:text-gray-600 text-xl leading-none"
        >
          ✕
        </button>
        {children}
      </div>
    </div>
  )
}
