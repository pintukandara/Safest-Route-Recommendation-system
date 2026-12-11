import { useState } from 'react'
import { TripForm } from './components/TripForm'
import { RouteSummary } from './components/RouteSummary'
import { RouteMap } from './components/RouteMap'
import { TripNotices } from './components/TripNotices'
function App() {
  const [tripData, setTripData] = useState(null)
  const [forecastHour, setForecastHour] = useState(0)
  const recommendedIndex = tripData
    ? tripData.routes.findIndex((route) => route.id === tripData.recommended_route_id)
    : -1

  function handleTripPlanned(data) {
    setTripData(data)
    setForecastHour(0)
  }
  return (
    <main className="mx-auto max-w-7xl space-y-6 px-4 py-6 sm:px-6 lg:py-8">
      <header className="border-b border-slate-200 pb-5">
        <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">Weather-aware truck routing</h1>
        <p className="mt-2 max-w-2xl text-sm text-slate-600">
          Compare truck routes using cargo load, travel time and forecast weather.
        </p>
      </header>

      <div className="grid items-start gap-6 lg:grid-cols-[19rem_minmax(0,1fr)]">
        <aside className="min-w-0" aria-label="Trip planning">
          <TripForm onTripPlanned={handleTripPlanned} />
        </aside>

        <div className="min-w-0 space-y-4">
          {tripData ? (
            <>
              <TripNotices trip={tripData} />
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 bg-white px-5 py-4">
                <div>
                  <h2 className="font-semibold">Trip results</h2>
                  <p className="mt-1 text-sm text-slate-600">Routes returned: {tripData.routes.length}</p>
                </div>
                <p className={`rounded-full px-3 py-1 text-sm font-semibold ${recommendedIndex >= 0
                  ? 'bg-green-50 text-green-800'
                  : 'bg-slate-100 text-slate-700'}`}>
                  {recommendedIndex >= 0 ? `Route ${recommendedIndex + 1} recommended` : 'No route recommended'}
                </p>
              </div>
              <RouteMap
                routes={tripData.routes}
                recommendedRouteId={tripData.recommended_route_id}
                forecast={tripData.forecast}
                forecastHour={forecastHour}
                onForecastHourChange={setForecastHour}
              />
            </>
          ) : (
            <section aria-label="Route results" className="flex min-h-80 flex-col justify-center rounded-lg border border-dashed border-slate-300 bg-white p-6 sm:p-8 lg:min-h-[32rem]">
              <h2 className="text-xl font-semibold">Route map and forecast</h2>
              <p className="mt-3 max-w-lg text-sm leading-6 text-slate-600">
                Enter your trip details and select Plan trip to see route options, checkpoint weather and the 48-hour corridor forecast.
              </p>
            </section>
          )}
        </div>
      </div>

      {tripData && (
        <section aria-labelledby="route-comparison-heading" className="space-y-4">
          <div>
            <h2 id="route-comparison-heading" className="text-xl font-semibold">Route comparison</h2>
            <p className="mt-1 text-sm text-slate-600">
              Eligible routes are ranked by Severe miles, High miles, average risk, then travel time.
            </p>
          </div>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {tripData.routes.map((route, index) => (
              <RouteSummary
                key={route.id}
                route={route}
                routeNumber={index + 1}
                isRecommended={route.id === tripData.recommended_route_id}
              />
            ))}
          </div>
          <p className="text-xs leading-5 text-slate-600">
            Recommendations are based on modelled forecast conditions and are not a guarantee of road safety.
          </p>
        </section>
      )}
    </main>
  )
}

export default App
