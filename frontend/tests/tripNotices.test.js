import assert from 'node:assert/strict'
import { test } from 'node:test'
import { getTripNotices } from '../src/lib/tripNotices.js'

const completeTrip = {
  routes: [{ id: 'a' }, { id: 'b' }],
  recommended_route_id: 'a',
  assessment_status: 'complete',
  no_recommendation_reason: null,
  warnings: [],
  forecast: { status: 'complete' },
}

test('no trip and a complete recommendation have no notices', () => {
  assert.deepEqual(getTripNotices(null), [])
  assert.deepEqual(getTripNotices(completeTrip), [])
})

test('fully assessed prohibited routes produce a No Travel explanation', () => {
  const [notice] = getTripNotices({ ...completeTrip, recommended_route_id: null, no_recommendation_reason: 'all_routes_prohibited' })
  assert.equal(notice.tone, 'danger')
  assert.equal(notice.title, 'No Travel on every route')
  assert.match(notice.message, /All returned routes contain No Travel/)
})

test('unavailable assessments do not claim that all routes are prohibited', () => {
  const [notice] = getTripNotices({ ...completeTrip, recommended_route_id: null, assessment_status: 'unavailable', no_recommendation_reason: 'assessment_unavailable' })
  assert.equal(notice.title, 'Route weather assessments unavailable')
  assert.match(notice.message, /checkpoint arrival times/)
  assert.doesNotMatch(notice.message, /No Travel/)
})

test('mixed prohibited and unavailable routes explain both constraints', () => {
  const [notice] = getTripNotices({ ...completeTrip, recommended_route_id: null, assessment_status: 'partial', no_recommendation_reason: 'no_assessed_eligible_route' })
  assert.equal(notice.title, 'No assessed route is eligible')
  assert.match(notice.message, /No Travel/)
  assert.match(notice.message, /other routes could not be fully assessed/)
  assert.doesNotMatch(notice.message, /All returned routes/)
})

test('a recommendation from partial data explains the incomplete comparison', () => {
  const [notice] = getTripNotices({ ...completeTrip, assessment_status: 'partial' })
  assert.equal(notice.title, 'Route comparison incomplete')
  assert.match(notice.message, /only fully assessed, eligible routes/)
})

test('route weather warnings use the same route numbering as the map', () => {
  const [notice] = getTripNotices({ ...completeTrip, warnings: [{ code: 'weather_unavailable', route_id: 'b' }] })
  assert.equal(notice.title, 'Route 2: weather unavailable')
  assert.match(notice.message, /excluded from the recommendation comparison/)
  assert.doesNotMatch(notice.title, /Route 1/)
})

test('unmatched warning route IDs are not assigned a fabricated route number', () => {
  const [notice] = getTripNotices({ ...completeTrip, warnings: [{ code: 'weather_unavailable', route_id: 'unknown' }] })
  assert.equal(notice.title, 'A returned route: weather unavailable')
})

test('corridor-only failure preserves a complete route assessment and recommendation', () => {
  const trip = { ...completeTrip, warnings: [{ code: 'corridor_forecast_incomplete' }], forecast: { status: 'partial' } }
  const before = structuredClone(trip)
  const notices = getTripNotices(trip)
  assert.equal(notices.length, 1)
  assert.equal(notices[0].title, 'Corridor forecast incomplete')
  assert.match(notices[0].message, /checkpoint arrival-time weather/)
  assert.deepEqual(trip, before)
})

test('total corridor forecast failure has its own message', () => {
  const [notice] = getTripNotices({ ...completeTrip, warnings: [{ code: 'corridor_forecast_incomplete' }], forecast: { status: 'unavailable' } })
  assert.equal(notice.title, 'Corridor forecast unavailable')
  assert.match(notice.message, /across the forecast window/)
})

test('unknown recommendation reasons use a readable fallback', () => {
  for (const reason of ['future_reason_code', 'constructor', 'toString', '__proto__']) {
    const [notice] = getTripNotices({ ...completeTrip, recommended_route_id: null, no_recommendation_reason: reason })
    assert.equal(notice.title, 'No route recommended')
    assert.equal(typeof notice.message, 'string')
    assert.doesNotMatch(notice.message, /future_reason_code|No Travel/)
  }
})

test('unknown warning messages remain text and malformed warnings have a fallback', () => {
  const notices = getTripNotices({ ...completeTrip, warnings: [
    { code: 'new_code', message: '<b>Provider notice</b>' },
    { code: 'new_code', message: { unexpected: true } },
    null,
  ] })
  assert.equal(notices.length, 2)
  assert.equal(notices[0].message, '<b>Provider notice</b>')
  assert.equal(typeof notices[1].message, 'string')
  assert.notEqual(notices[0].id, notices[1].id)
})

test('absent warning arrays do not create spurious warnings', () => {
  assert.deepEqual(getTripNotices({ ...completeTrip, warnings: undefined }), [])
})
