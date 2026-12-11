import { FORECAST_HOURS, formatForecastTime, RISK_STYLES, UNAVAILABLE_STYLE } from '../lib/forecast.js'

export const ForecastSlider = ({ frame, hour, onChange, sampling, loadLbs }) => {
  const disabled = !frame.hasTimeline || frame.totalCount === 0
  const spacing = Array.isArray(sampling?.spacing_by_route)
    ? sampling.spacing_by_route.map((item) => item.interval_miles).filter(Number.isFinite)
    : []
  const minSpacing = Math.min(...spacing)
  const maxSpacing = Math.max(...spacing)
  const spacingLabel = minSpacing === maxSpacing
    ? minSpacing.toFixed(0)
    : `${minSpacing.toFixed(0)}–${maxSpacing.toFixed(0)}`

  return (
    <section aria-label="Corridor forecast controls" className="space-y-3 border-t border-slate-200 pt-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="font-semibold">Corridor forecast</h3>
        <output htmlFor="forecast-hour" className="rounded bg-blue-50 px-2.5 py-1 text-sm font-semibold text-blue-800">+{hour} hours</output>
      </div>
      <label htmlFor="forecast-hour" className="sr-only">Corridor forecast hour</label>
      <input
        id="forecast-hour"
        type="range"
        min={0}
        max={FORECAST_HOURS}
        step={1}
        value={hour}
        onChange={(event) => onChange(Number(event.target.value))}
        disabled={disabled}
        aria-valuetext={`Plus ${hour} hours, ${formatForecastTime(frame.timestamp)}`}
        aria-describedby="forecast-time forecast-coverage"
        className="block min-h-6 w-full accent-blue-700 disabled:opacity-50"
      />
      <div aria-hidden="true" className="flex justify-between text-xs text-slate-600">
        <span>0h</span><span>12h</span><span>24h</span><span>36h</span><span>48h</span>
      </div>
      <p id="forecast-time" className="text-sm font-medium">
        Selected forecast: {frame.timestamp
          ? <time dateTime={frame.timestamp}>{formatForecastTime(frame.timestamp)}</time>
          : 'Unavailable'}
      </p>
      <p className="text-xs leading-5 text-slate-600">
        Hour 0 is the UTC forecast hour when this trip was planned. Checkpoint colors continue to show weather at arrival time.
      </p>
      <p id="forecast-coverage" role="status" aria-live="polite" className={`rounded-md px-3 py-2 text-sm ${frame.missingCount || !frame.totalCount
        ? 'bg-amber-50 text-amber-800'
        : 'bg-slate-50 text-slate-700'}`}>
        {!frame.hasTimeline || !frame.totalCount
          ? 'Corridor forecast unavailable for this trip.'
          : `${frame.availableCount} of ${frame.totalCount} sampled locations have a forecast at this hour. ${frame.missingCount} unavailable.`}
        {frame.hasTimeline && frame.totalCount > 0 && frame.availableCount === 0 && ' No forecast is available at this hour.'}
      </p>
      <p className="text-xs leading-5 text-slate-600">
        Shading shows combined weather risk{Number.isFinite(loadLbs) ? ` for ${loadLbs.toLocaleString()} lbs cargo` : ''}.
        {' '}Gray hatching marks missing forecasts. Unshaded areas have no displayed sample coverage.
      </p>
      <ul aria-label="Corridor forecast risk legend" className="flex flex-wrap gap-x-4 gap-y-2 text-xs">
        {[...RISK_STYLES, UNAVAILABLE_STYLE].map(({ label, color }, index) => (
          <li key={label} className="flex items-center gap-2">
            <span
              aria-hidden="true"
              className="inline-block size-3 rounded-sm"
              style={{ backgroundColor: color }}
            />
            {label}: {index < RISK_STYLES.length ? frame.counts[index] : frame.missingCount}
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap items-baseline justify-between gap-3 border-t border-slate-100 pt-3 text-xs text-slate-600">
        <p>Forecasts: <a href="https://open-meteo.com/" target="_blank" rel="noreferrer" className="rounded underline">Open-Meteo</a></p>
        <details className="max-w-full">
          <summary className="w-fit cursor-pointer rounded">Forecast reference and sampling</summary>
          <p className="mt-2 max-w-prose leading-5">
            {frame.referenceTime && `Planning forecast hour: ${formatForecastTime(frame.referenceTime)}. `}
            Shading is a coarse view of the nearest sampled forecast.
            {spacing.length > 0 && ` Samples are spaced about ${spacingLabel} miles apart along routes.`}
            {Number.isFinite(sampling?.lateral_offset_miles) && ` Additional samples are ${sampling.lateral_offset_miles} miles to either side.`}
          </p>
        </details>
      </div>
    </section>
  )
}
