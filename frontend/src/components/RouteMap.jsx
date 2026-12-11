import { Fragment, useEffect, useMemo, useState } from 'react'
import { CircleMarker, MapContainer, Pane, Polyline, Popup, TileLayer, Tooltip, useMap } from 'react-leaflet'
import 'leaflet/dist/leaflet.css'
import { ForecastSlider } from './ForecastSlider'
import { WeatherHeatmap } from './WeatherHeatmap'
import { getForecastFrame, RISK_STYLES, UNAVAILABLE_STYLE } from '../lib/forecast.js'

const ROUTE_COLORS = ['#2563eb', '#7c3aed', '#0f766e', '#be185d']
const RECOMMENDED_COLOR = '#15803d'

function validPosition(point) {
  return Array.isArray(point) && point.length >= 2
    && Number.isFinite(point[0]) && Math.abs(point[0]) <= 90
    && Number.isFinite(point[1]) && Math.abs(point[1]) <= 180
}

function formatNumber(value) {
  return Number.isFinite(value) ? value.toFixed(2) : 'Unavailable'
}

function formatEta(value) {
  const date = new Date(value)
  if (!value || Number.isNaN(date.getTime())) return 'Unavailable'
  return date.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}

function FitRoutes({ routes }) {
  const map = useMap()

  useEffect(() => {
    // MapContainer's initial bounds do not update when a new trip arrives.
    const fit = () => map.fitBounds(routes.flatMap((route) => route.coordinates), {
      padding: [24, 24], maxZoom: 12, animate: false,
    })
    fit()
    map.on('resize', fit)
    return () => map.off('resize', fit)
  }, [map, routes])

  return null
}

export const RouteMap = ({ routes = [], recommendedRouteId = null, forecast = null, forecastHour = 0, onForecastHourChange }) => {
  const [showHeatmap, setShowHeatmap] = useState(true)
  const frame = useMemo(() => getForecastFrame(forecast, forecastHour), [forecast, forecastHour])
  const drawableRoutes = useMemo(() => routes.filter((route) => (
    Array.isArray(route.coordinates)
      && route.coordinates.length >= 2
      && route.coordinates.every(validPosition)
  )), [routes])

  if (!drawableRoutes.length) {
    return <p role="status">No route geometry is available to display.</p>
  }

  return (
    <section aria-label="Trip route map" className="min-w-0 space-y-4 rounded-lg border border-slate-200 bg-white p-4 sm:p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-lg font-semibold">Route map</h2>
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={showHeatmap}
            onChange={(event) => setShowHeatmap(event.target.checked)}
            className="size-4 accent-blue-700"
          />
          Show corridor heatmap
        </label>
      </div>
      <p className="text-xs leading-5 text-slate-600">
        Select a route or checkpoint for details. Checkpoint colors show arrival-time weather; corridor shading follows the forecast slider below.
      </p>

      {drawableRoutes.length < routes.length && (
        <p role="status" className="text-amber-800">
          Some routes have unavailable geometry and cannot be drawn.
        </p>
      )}

      <ul aria-label="Route legend" className="flex flex-wrap gap-x-5 gap-y-2 text-sm">
        {drawableRoutes.map((route) => {
          const index = routes.indexOf(route)
          const assessed = route.assessment_status === 'complete' && route.risk_summary
          const prohibited = Boolean(assessed && route.risk_summary.has_no_travel)
          const recommended = Boolean(assessed && !prohibited && route.id === recommendedRouteId)
          const color = recommended ? RECOMMENDED_COLOR : ROUTE_COLORS[index % ROUTE_COLORS.length]

          return (
            <li key={route.id} className="flex items-center gap-2">
              <span aria-hidden="true" style={{ borderTop: `4px ${assessed ? 'solid' : 'dashed'} ${color}`, width: 24 }} />
              Route {index + 1}
              {recommended ? ' (recommended)' : prohibited ? ' (No Travel)' : !assessed ? ' (weather unavailable)' : ''}
            </li>
          )
        })}
      </ul>

      <MapContainer
        center={drawableRoutes[0].coordinates[0]}
        zoom={8}
        style={{ height: 'min(60vh, 460px)', minHeight: 320, width: '100%' }}
        className="isolate rounded-md border border-slate-200"
      >
        <TileLayer
          url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
          maxZoom={19}
        />
        <FitRoutes routes={drawableRoutes} />
        {showHeatmap && frame.points.length > 0 && <WeatherHeatmap points={frame.points} />}

        {drawableRoutes.map((route) => {
          const index = routes.indexOf(route)
          const assessed = route.assessment_status === 'complete' && route.risk_summary
          const prohibited = Boolean(assessed && route.risk_summary.has_no_travel)
          const recommended = Boolean(assessed && !prohibited && route.id === recommendedRouteId)
          const color = recommended ? RECOMMENDED_COLOR : ROUTE_COLORS[index % ROUTE_COLORS.length]

          return (
            <Fragment key={route.id}>
              <Pane name={`route-${index}`} style={{ zIndex: recommended ? 420 : 410 }}>
                <Polyline
                  positions={route.coordinates}
                  pathOptions={{ color, weight: recommended ? 7 : 4, opacity: 0.85, dashArray: assessed ? undefined : '8 8' }}
                >
                  <Tooltip
                    permanent
                    direction="center"
                    opacity={1}
                    offset={[0, (index - (routes.length - 1) / 2) * 28]}
                    className="route-map-label"
                  >
                    <span className="border-l-4 pl-2 font-semibold" style={{ borderColor: color, color }}>
                      Route {index + 1}
                    </span>
                  </Tooltip>
                  <Popup>
                    <strong>Route {index + 1}{recommended ? ' — recommended' : ''}</strong>
                    <p>Distance: {(route.distance_meters / 1609.344).toFixed(1)} miles</p>
                    <p>Estimated duration: {Math.round(route.duration_seconds / 60)} minutes</p>
                    <p>{!assessed ? 'Weather assessment unavailable' : prohibited ? 'No Travel — excluded from recommendation' : 'Weather assessment complete'}</p>
                    {assessed && (
                      <p>Severe: {formatNumber(route.risk_summary.severe_miles)} miles; High: {formatNumber(route.risk_summary.high_miles)} miles</p>
                    )}
                  </Popup>
                </Polyline>
              </Pane>

              <Pane name={`checkpoints-${index}`} style={{ zIndex: 440 + (recommended ? 1 : 0) }}>
                {(Array.isArray(route.checkpoints) ? route.checkpoints : []).map((checkpoint, checkpointIndex) => {
                  if (!validPosition([checkpoint.lat, checkpoint.lng])) return null
                  const score = checkpoint.risk?.risk_score
                  const style = assessed && Number.isInteger(score)
                    ? RISK_STYLES[score] ?? UNAVAILABLE_STYLE
                    : UNAVAILABLE_STYLE

                  return (
                    <CircleMarker
                      key={checkpointIndex}
                      center={[checkpoint.lat, checkpoint.lng]}
                      radius={recommended ? 7 : 5}
                      pathOptions={{ color: style.color, fillColor: style.color, fillOpacity: 0.9, weight: 2 }}
                    >
                      <Popup>
                        <strong>Route {index + 1}, checkpoint {checkpointIndex + 1}</strong>
                        <p>Distance from origin: {formatNumber(checkpoint.distance_miles)} miles</p>
                        <p>ETA (device local time): {formatEta(checkpoint.eta)}</p>
                        <p>Risk: {style.label}</p>
                        <p>Wind: {formatNumber(checkpoint.weather?.wind_mph)} mph</p>
                        <p>Rain: {formatNumber(checkpoint.weather?.rain_in_hr)} in/hr</p>
                        <p>Snow: {formatNumber(checkpoint.weather?.snow_in_hr)} in/hr</p>
                      </Popup>
                    </CircleMarker>
                  )
                })}
              </Pane>
            </Fragment>
          )
        })}
      </MapContainer>

      <p className="text-xs font-medium text-slate-600">Checkpoint risk at arrival</p>
      <ul aria-label="Checkpoint risk legend" className="flex flex-wrap gap-x-4 gap-y-2 text-xs">
        {[...RISK_STYLES, UNAVAILABLE_STYLE].map(({ label, color }) => (
          <li key={label} className="flex items-center gap-2">
            <span aria-hidden="true" className="inline-block size-3 rounded-full" style={{ backgroundColor: color }} />
            {label}
          </li>
        ))}
      </ul>
      <p className="text-xs leading-5 text-slate-600">
        Checkpoint ETAs use device local time and approximate proportional route progress.
      </p>
      <ForecastSlider
        frame={frame}
        hour={forecastHour}
        onChange={onForecastHourChange}
        sampling={forecast?.sampling}
        loadLbs={forecast?.load_lbs}
      />
    </section>
  )
}
