import { useState } from 'react'
import { planTrip } from '../services/api'
const CONTROL_CLASS = 'block min-w-0 w-full rounded-md border border-slate-300 bg-white px-3 py-2.5 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100'
export const TripForm = ({ onTripPlanned }) => {
  const [origin,setOrigin] = useState('')
  const [destination,setDestination] = useState('')
  const [loadlbs,setLoadlbs] = useState('')
  const [intervalMiles,setIntervalMiles] = useState('25')
  const [departureMode, setDepartureMode] = useState('now')
  const [departureTime,setDepartureTime] = useState('')
  const [error, setError] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)


  async function handleSubmit(event) {
    event.preventDefault()
    if (isSubmitting) return

    setError('')

    if (!origin.trim() || !destination.trim()) {
      setError('Enter both an origin and a destination.')
      return
    }

    const load = Number(loadlbs)
    if (!Number.isFinite(load) || load <= 0) {
      setError('Enter a cargo load greater than zero pounds.')
      return
    }

    let departure = null
    if (departureMode === 'scheduled') {
      const selectedTime = new Date(departureTime)

      if (!departureTime || Number.isNaN(selectedTime.getTime())) {
        setError('Choose a valid departure date and time.')
        return
      }

      if (selectedTime.getTime() <= Date.now()) {
        setError('Choose a departure time in the future.')
        return
      }

      departure = selectedTime.toISOString()
    }

    const payload = {
      origin: origin.trim(),
      destination: destination.trim(),
      load_lbs: load,
      interval_miles: Number(intervalMiles),
      departure_time: departure,
    }

    setIsSubmitting(true)

    try {
      const data = await planTrip(payload)
      onTripPlanned(data)
    } catch (error) {
      setError(error.message)
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <form onSubmit={handleSubmit} aria-busy={isSubmitting} aria-labelledby="trip-details-heading" className="space-y-5 rounded-lg border border-slate-200 bg-white p-5">
      <div className="border-b border-slate-200 pb-4">
        <h2 id="trip-details-heading" className="text-lg font-semibold">Trip details</h2>
        <p className="mt-1 text-sm leading-5 text-slate-600">Enter locations, cargo load and departure time.</p>
      </div>
      <div>
        <label htmlFor="origin" className="mb-1.5 block text-sm font-medium">Origin</label>
        <input
        type="text"
        id='origin'
        value={origin}
        onChange={(event) => setOrigin(event.target.value)}
        placeholder='Chicago, IL'
        className={CONTROL_CLASS} />
      </div>

      <div>
        <label htmlFor="destination" className="mb-1.5 block text-sm font-medium">Destination</label>
        <input
        type="text"
        id='destination'
        value={destination}
        onChange={(event) => setDestination(event.target.value)}
        placeholder="Milwaukee, WI"
        className={CONTROL_CLASS} />
      </div>

      <div>
        <label htmlFor="load" className="mb-1.5 block text-sm font-medium">Cargo load (lbs)</label>
        <input
        type="number"
        id='load'
        step="any"
        value={loadlbs}
        onChange={(event) => setLoadlbs(event.target.value)}
        placeholder="25000"
        className={CONTROL_CLASS} />
      </div>

      <div>
        <label htmlFor="interval" className="mb-1.5 block text-sm font-medium">Weather checkpoint interval</label>
        <select
        name="intervalMiles"
        id="interval"
        className={CONTROL_CLASS}
        value={intervalMiles}
        onChange={(event)=> setIntervalMiles(event.target.value)
        }>
          <option value="10">10 miles</option>
          <option value="25">25 miles</option>
          <option value="50">50 miles</option>
        </select>
      </div>

      <div>
        <label htmlFor="departure-mode" className="mb-1.5 block text-sm font-medium">Departure</label>
        <select
        name="departure-mode"
        id="departure-mode"
        value={departureMode}
        onChange={(event) => setDepartureMode(event.target.value)}
        className={CONTROL_CLASS}
        >
          <option value="now">Leave now</option>
          <option value="scheduled">Schedule departure</option>
        </select>
      </div>

      {departureMode === 'scheduled' && (
        <div>
          <label
          htmlFor="departure-time"
          className="mb-1.5 block text-sm font-medium"
          >
            Departure date and time (device local time)
          </label>
          <input
          id='departure-time'
          type='datetime-local'
          value={departureTime}
          onChange={(event) => setDepartureTime(event.target.value)}
          className={CONTROL_CLASS} />

        </div>

      )}




      {error && <p role="alert" className="rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-800">{error}</p>}

      <button
        type="submit"
        disabled={isSubmitting}
        className="min-h-11 w-full rounded-md bg-blue-700 px-4 py-3 text-sm font-semibold text-white hover:bg-blue-800 disabled:cursor-wait disabled:opacity-60"
      >
        {isSubmitting ? 'Planning trip…' : 'Plan trip'}
      </button>
    </form>
  )
}
