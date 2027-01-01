import type { Metadata } from 'next'
import './globals.css'
import ChatPanel from '@/components/ChatPanel'
import Sidebar from '@/components/Sidebar'

export const metadata: Metadata = {
  title: 'Expense Tracker',
}

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <div className="flex flex-col md:flex-row min-h-screen">
          <Sidebar />
          <main className="flex-1 min-w-0 p-4 pb-24 md:p-6 md:pb-24 max-w-5xl">{children}</main>
          <ChatPanel />
        </div>
      </body>
    </html>
  )
}
