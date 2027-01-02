/** Marks a charge of a subscription. */
export default function SubscriptionTag({ name }: { name?: string }) {
  return <>{' '}<span className="type-tag bg-violet-100 text-violet-800">🔁 Subscription{name && `: ${name}`}</span></>
}
