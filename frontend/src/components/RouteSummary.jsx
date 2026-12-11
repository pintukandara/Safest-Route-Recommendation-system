import { RISK_STYLES } from '../lib/forecast.js'

const RISK_FIELDS = ['low_miles', 'moderate_miles', 'high_miles', 'severe_miles', 'no_travel_miles']

export const RouteSummary = ({ route, isRecommended, routeNumber }) => {
  const distanceMiles = route.distance_meters / 1609.344
  const durationMinutes = Math.round(route.duration_seconds / 60)
  const hours = Math.floor(durationMinutes / 60)
  const minutes = durationMinutes % 60
  const duration = hours > 0 ? `${hours}h ${minutes}m` : `${minutes} min`
  const risk = route.assessment_status === 'complete' ? route.risk_summary : null
  const isProhibited = Boolean(risk?.has_no_travel)
  const recommended = Boolean(isRecommended && risk && !isProhibited)
  const name = routeNumber ? `Route ${routeNumber}` : 'Route summary'
  const status = !risk ? 'Weather unavailable' : isProhibited ? 'No Travel' : recommended ? 'Recommended' : 'Assessed'
  const badgeClass = !risk ? 'bg-amber-50 text-amber-800'
    : isProhibited ? 'bg-violet-50 text-violet-800'
      : recommended ? 'bg-green-50 text-green-800' : 'bg-slate-100 text-slate-700'

  return (
    <article aria-label={`${name} summary`} className={`min-w-0 rounded-lg border bg-white p-5 ${recommended ? 'border-green-600' : 'border-slate-200'}`}>
      <header className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-lg font-semibold">{name}</h3>
        <span className={`rounded-full px-2.5 py-1 text-xs font-semibold ${badgeClass}`}>{status}</span>
      </header>

      <dl className="mt-4 grid grid-cols-2 gap-4 border-y border-slate-100 py-4">
        <div>
          <dt className="text-xs text-slate-600">Distance</dt>
          <dd className="mt-1 text-xl font-semibold tabular-nums">{distanceMiles.toFixed(1)} <span className="text-sm font-normal">mi</span></dd>
        </div>
        <div>
          <dt className="text-xs text-slate-600">Estimated duration</dt>
          <dd className="mt-1 text-xl font-semibold tabular-nums">{duration}</dd>
        </div>
      </dl>

      {risk ? (
        <>
          {isProhibited && <p className="mt-3 text-sm font-medium text-violet-800">Excluded from recommendation.</p>}
          <dl className="my-4 grid grid-cols-2 gap-4">
            <div>
              <dt className="text-xs text-slate-600">Average risk</dt>
              <dd className="mt-1 font-semibold tabular-nums">{risk.average_risk.toFixed(2)} / 4</dd>
            </div>
            <div>
              <dt className="text-xs text-slate-600">Maximum risk</dt>
              <dd className="mt-1 font-semibold" style={{ color: RISK_STYLES[risk.max_risk]?.color }}>
                {RISK_STYLES[risk.max_risk]?.label ?? 'Unavailable'}
              </dd>
            </div>
          </dl>
          <table className="w-full text-sm">
            <caption className="sr-only">Risk miles for {name}</caption>
            <thead>
              <tr className="border-b border-slate-200 text-xs text-slate-600">
                <th scope="col" className="pb-2 text-left font-medium">Weather risk</th>
                <th scope="col" className="pb-2 text-right font-medium">Miles</th>
              </tr>
            </thead>
            <tbody>
              {RISK_STYLES.map(({ label, color }, index) => (
                <tr key={label} className={`border-b border-slate-100 last:border-0 ${index === 2 || index === 3 ? 'font-semibold' : ''}`}>
                  <th scope="row" className="py-2 text-left font-normal">
                    <span aria-hidden="true" className="mr-2 inline-block size-2 rounded-full" style={{ backgroundColor: color }} />
                    {label}
                  </th>
                  <td className="py-2 text-right tabular-nums">{risk[RISK_FIELDS[index]].toFixed(1)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      ) : (
        <p className="my-4 text-sm leading-6 text-amber-800">
          Weather assessment unavailable. This route could not be included in the comparison.
        </p>
      )}

      <details className="mt-4 border-t border-slate-100 pt-3 text-xs text-slate-600">
        <summary className="w-fit cursor-pointer rounded">Route ID</summary>
        <p className="mt-2 break-all">Route ID: {route.id}</p>
      </details>
    </article>
  )
}
