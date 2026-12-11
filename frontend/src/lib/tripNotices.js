const NO_RECOMMENDATION_NOTICES = {
  all_routes_prohibited: {
    tone: 'danger',
    title: 'No Travel on every route',
    message: 'All returned routes contain No Travel conditions. None are eligible for recommendation.',
  },
  assessment_unavailable: {
    tone: 'warning',
    title: 'Route weather assessments unavailable',
    message: 'No returned route has a complete weather assessment at its checkpoint arrival times. A route cannot be recommended from the available forecasts.',
  },
  no_assessed_eligible_route: {
    tone: 'warning',
    title: 'No assessed route is eligible',
    message: 'The assessed routes contain No Travel conditions, while other routes could not be fully assessed. No eligible, fully assessed route is available to recommend.',
  },
}

export function getTripNotices(trip) {
  if (!trip) return []
  const notices = []

  if (trip.recommended_route_id == null) {
    const reason = Object.hasOwn(NO_RECOMMENDATION_NOTICES, trip.no_recommendation_reason)
      ? NO_RECOMMENDATION_NOTICES[trip.no_recommendation_reason]
      : null
    notices.push({
      id: 'no-recommendation',
      ...(reason ?? {
        tone: 'warning',
        title: 'No route recommended',
        message: 'A route recommendation is unavailable for this trip. Review the route assessment details before planning again.',
      }),
    })
  } else if (trip.assessment_status === 'partial') {
    notices.push({
      id: 'partial-comparison',
      tone: 'warning',
      title: 'Route comparison incomplete',
      message: 'The recommendation compares only fully assessed, eligible routes. Other returned routes could not be fully assessed, so the comparison is incomplete.',
    })
  }

  const routes = Array.isArray(trip.routes) ? trip.routes : []
  const warnings = Array.isArray(trip.warnings) ? trip.warnings : []
  warnings.forEach((warning, index) => {
    if (!warning || typeof warning !== 'object') return
    const notice = { id: `warning-${index}`, tone: 'warning' }

    if (warning.code === 'weather_unavailable') {
      const routeIndex = routes.findIndex((route) => route.id === warning.route_id)
      const label = routeIndex >= 0 ? `Route ${routeIndex + 1}` : 'A returned route'
      notices.push({
        ...notice,
        title: `${label}: weather unavailable`,
        message: 'Weather could not be fully assessed at this route’s checkpoint arrival times. This route was excluded from the recommendation comparison.',
      })
    } else if (warning.code === 'corridor_forecast_incomplete') {
      const unavailable = trip.forecast?.status === 'unavailable'
      notices.push({
        ...notice,
        title: unavailable ? 'Corridor forecast unavailable' : 'Corridor forecast incomplete',
        message: unavailable
          ? 'No corridor forecast samples are available across the forecast window. Route assessments are shown separately using checkpoint arrival-time weather.'
          : 'Some corridor locations or forecast hours are unavailable. Check the slider’s coverage indicator; gray hatching marks sampled locations with missing forecasts. Route assessments use checkpoint arrival-time weather.',
      })
    } else {
      notices.push({
        ...notice,
        title: 'Trip warning',
        message: typeof warning.message === 'string' && warning.message.trim()
          ? warning.message
          : 'Some trip data is unavailable. Review the route assessments and forecast coverage.',
      })
    }
  })

  return notices
}
