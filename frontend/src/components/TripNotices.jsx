import { getTripNotices } from '../lib/tripNotices.js'

export const TripNotices = ({ trip }) => {
  const notices = getTripNotices(trip)
  if (!notices.length) return null

  return (
    <section
      aria-label="Trip notices"
      role="status"
      aria-live="polite"
      aria-atomic="true"
      className="space-y-3"
    >
      {notices.map((notice) => (
        <div
          key={notice.id}
          className={`rounded-md border-l-4 p-4 ${notice.tone === 'danger'
            ? 'border-red-700 bg-red-50 text-red-950'
            : 'border-amber-700 bg-amber-50 text-amber-950'}`}
        >
          <h2 className="font-semibold">{notice.title}</h2>
          <p className="mt-1 text-sm">{notice.message}</p>
        </div>
      ))}
    </section>
  )
}
