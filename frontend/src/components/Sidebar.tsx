'use client'
import Link from 'next/link'
import { usePathname } from 'next/navigation'
import { BASE } from '@/lib/api'

const NAV = [
  { href: '/', icon: '📊', label: 'Overview' },
  { href: '/statements', icon: '📄', label: 'Statements' },
  { href: '/expenses', icon: '📋', label: 'Expenses' },
  { href: '/budget', icon: '🎯', label: 'Budget' },
  { href: '/subscriptions', icon: '🔁', label: 'Subscriptions' },
  { href: '/insurance', icon: '🛡️', label: 'Insurance' },
  { href: '/categories', icon: '🏷️', label: 'Categories' },
]

export default function Sidebar() {
  const path = usePathname()
  return (
    <nav className="bg-white border-b md:border-b-0 md:border-r border-gray-100 md:w-56 shrink-0 flex md:flex-col md:h-screen sticky top-0 z-20">
      <div className="hidden md:flex items-center gap-2 px-5 py-6 border-b border-gray-100">
        <span className="text-2xl">💸</span>
        <span className="font-bold text-lg text-gray-900">Expense</span>
      </div>
      <ul className="flex-1 min-w-0 flex md:block gap-1 p-2 md:p-3 md:space-y-1 overflow-x-auto md:overflow-y-auto">
        {NAV.map(({ href, icon, label }) => {
          const active = href === '/' ? path === '/' : path.startsWith(href)
          return (
            <li key={href} className="shrink-0">
              <Link
                href={href}
                className={`flex items-center gap-3 px-3 py-2.5 rounded-lg transition-colors text-sm font-medium ${
                  active
                    ? 'bg-indigo-100 text-indigo-700'
                    : 'text-gray-600 hover:bg-gray-50 hover:text-gray-900'
                }`}
              >
                <span>{icon}</span>
                <span>{label}</span>
              </Link>
            </li>
          )
        })}
      </ul>
      <div className="hidden md:flex p-4 border-t border-gray-100 gap-2">
        <a
          href={`${BASE}/export/expenses.csv`}
          target="_blank"
          rel="noreferrer"
          className="flex-1 text-center text-xs text-gray-500 hover:text-gray-800 border border-gray-200 rounded-lg py-1.5 transition-colors"
        >
          ↓ CSV
        </a>
        <a
          href={`${BASE}/export/data.json`}
          target="_blank"
          rel="noreferrer"
          className="flex-1 text-center text-xs text-gray-500 hover:text-gray-800 border border-gray-200 rounded-lg py-1.5 transition-colors"
        >
          ↓ JSON
        </a>
      </div>
    </nav>
  )
}
