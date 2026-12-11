import assert from 'node:assert/strict'
import { test } from 'node:test'
import { forecastTimestamps, formatForecastTime, getForecastFrame } from '../src/lib/forecast.js'

const START = Date.parse('2030-01-01T10:00:00Z')
const timestamps = Array.from({ length: 49 }, (_, hour) => new Date(START + hour * 3600000).toISOString())

function forecast(scores = Array(49).fill(0)) {
  return { timestamps, samples: [{ lat: 41, lng: -87, risk_scores: scores }] }
}

test('accepts all 49 hourly frames including the 48-hour endpoint', () => {
  assert.equal(forecastTimestamps(forecast()).length, 49)
  assert.equal(getForecastFrame(forecast(), 48).timestamp, '2030-01-03T10:00:00.000Z')
})

test('accepts offset-aware timestamps representing the same UTC hours', () => {
  const offsetTimes = timestamps.map((time) => new Date(Date.parse(time) + 19800000).toISOString().replace('Z', '+05:30'))
  assert.equal(forecastTimestamps({ timestamps: offsetTimes }).length, 49)
})

test('rejects incomplete, invalid, naive, duplicate and non-hourly timelines', () => {
  for (const invalid of [
    timestamps.slice(0, 48),
    timestamps.map((time, index) => index === 2 ? 'invalid' : time),
    timestamps.map((time) => time.replace('Z', '')),
    timestamps.map((time, index) => index === 2 ? timestamps[1] : time),
    timestamps.map((time) => new Date(Date.parse(time) + 1800000).toISOString()),
  ]) {
    assert.deepEqual(forecastTimestamps({ timestamps: invalid }), [])
  }
})

test('zero risk is available Low data, not a missing value', () => {
  const frame = getForecastFrame(forecast(), 0)
  assert.equal(frame.points[0].score, 0)
  assert.equal(frame.availableCount, 1)
  assert.equal(frame.missingCount, 0)
  assert.deepEqual(frame.counts, [1, 0, 0, 0, 0])
})

test('selects the requested hour without modifying cached frames', () => {
  const scores = Array(49).fill(0)
  scores[24] = 2
  scores[48] = 4
  const data = forecast(scores)
  const before = structuredClone(data)
  assert.equal(getForecastFrame(data, 24).points[0].score, 2)
  assert.equal(getForecastFrame(data, 48).points[0].score, 4)
  assert.deepEqual(data, before)
})

test('null, absent, non-numeric and invalid scores remain unavailable', () => {
  for (const value of [null, undefined, '0', -1, 5, NaN, Infinity, 1.5]) {
    const frame = getForecastFrame(forecast([value]), 0)
    assert.equal(frame.points[0].score, null)
    assert.equal(frame.availableCount, 0)
    assert.equal(frame.missingCount, 1)
  }
})

test('invalid sample locations count as missing and cannot enter the map layer', () => {
  const data = forecast()
  data.samples.push({ lat: 91, lng: 0, risk_scores: Array(49).fill(0) }, null)
  const frame = getForecastFrame(data, 0)
  assert.equal(frame.points.length, 1)
  assert.equal(frame.totalCount, 3)
  assert.equal(frame.missingCount, 2)
})

test('missing timelines and invalid hours cannot receive fabricated forecasts', () => {
  const invalidTimeline = getForecastFrame({ samples: forecast().samples }, 0)
  assert.equal(invalidTimeline.hasTimeline, false)
  assert.equal(invalidTimeline.points[0].score, null)
  for (const hour of [-1, 49, NaN, 1.5]) {
    const frame = getForecastFrame(forecast(), hour)
    assert.equal(frame.timestamp, null)
    assert.equal(frame.points[0].score, null)
  }
})

test('missing forecasts and empty samples return explicit empty coverage', () => {
  const frame = getForecastFrame(null, 0)
  assert.equal(frame.timestamp, null)
  assert.equal(frame.availableCount, 0)
  assert.equal(frame.totalCount, 0)
  assert.deepEqual(frame.points, [])
})

test('coverage counts come from usable samples rather than assumed provider counts', () => {
  const data = forecast()
  data.samples.push({ lat: 42, lng: -87, risk_scores: Array(49).fill(null) })
  data.available_sample_counts = Array(49).fill(999)
  const frame = getForecastFrame(data, 12)
  assert.equal(frame.availableCount, 1)
  assert.equal(frame.missingCount, 1)
})

test('time labels explicitly use UTC and unavailable timestamps remain unavailable', () => {
  assert.match(formatForecastTime(timestamps[0]), /UTC$/)
  assert.equal(formatForecastTime(null), 'Unavailable')
  assert.equal(formatForecastTime('invalid'), 'Unavailable')
})
