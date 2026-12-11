export const FORECAST_HOURS = 48

export const RISK_STYLES = [
  { label: 'Low', color: '#15803d' },
  { label: 'Moderate', color: '#a16207' },
  { label: 'High', color: '#c2410c' },
  { label: 'Severe', color: '#dc2626' },
  { label: 'No Travel', color: '#6d28d9' },
]

export const UNAVAILABLE_STYLE = { label: 'Unavailable', color: '#64748b' }

export function isRiskScore(value) {
  return Number.isInteger(value) && value >= 0 && value < RISK_STYLES.length
}

function validLocation(sample) {
  return Number.isFinite(sample.lat) && Math.abs(sample.lat) <= 90
    && Number.isFinite(sample.lng) && Math.abs(sample.lng) <= 180
}

export function forecastTimestamps(forecast) {
  const timestamps = forecast?.timestamps
  if (!Array.isArray(timestamps) || timestamps.length !== FORECAST_HOURS + 1) return []

  const times = timestamps.map((timestamp) => (
    typeof timestamp === 'string' && /(?:Z|[+-]\d{2}:\d{2})$/i.test(timestamp)
      ? Date.parse(timestamp)
      : NaN
  ))
  const valid = times.every((time, index) => (
    Number.isFinite(time) && time % 3600000 === 0
      && (index === 0 || time - times[index - 1] === 3600000)
  ))
  return valid ? timestamps : []
}

export function getForecastFrame(forecast, hour) {
  const timestamps = forecastTimestamps(forecast)
  const validHour = Number.isInteger(hour) && hour >= 0 && hour <= FORECAST_HOURS
  const timestamp = validHour ? timestamps[hour] ?? null : null
  const samples = Array.isArray(forecast?.samples) ? forecast.samples : []
  const counts = Array(RISK_STYLES.length).fill(0)
  const points = []

  for (const sample of samples) {
    if (!sample || !validLocation(sample)) continue
    const value = timestamp && Array.isArray(sample.risk_scores) ? sample.risk_scores[hour] : null
    const score = isRiskScore(value) ? value : null
    if (score !== null) counts[score] += 1
    points.push({ lat: sample.lat, lng: sample.lng, score })
  }

  const availableCount = counts.reduce((total, count) => total + count, 0)
  return {
    timestamp,
    referenceTime: timestamps[0] ?? null,
    hasTimeline: timestamps.length === FORECAST_HOURS + 1,
    points,
    counts,
    availableCount,
    totalCount: samples.length,
    missingCount: samples.length - availableCount,
  }
}

export function formatForecastTime(timestamp) {
  if (!timestamp || !Number.isFinite(Date.parse(timestamp))) return 'Unavailable'
  return `${new Date(timestamp).toLocaleString(undefined, {
    timeZone: 'UTC', dateStyle: 'medium', timeStyle: 'short',
  })} UTC`
}
