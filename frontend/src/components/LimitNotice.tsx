import { Dashboard } from '@/lib/types'
import { fmt } from '@/lib/utils'

/** Only informs: going over a limit blocks nothing. */
export default function LimitNotice({ items }: { items?: Dashboard['over_limit'] }) {
  if (!items?.length) return null
  return (
    <p role="status" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800 break-words">
      <b>Over the limit:</b>{' '}
      {items.map((o) => `${o.name} by ฿${fmt(o.over)} (฿${fmt(o.spent)} of ฿${fmt(o.budget)})`).join('; ')}
    </p>
  )
}
