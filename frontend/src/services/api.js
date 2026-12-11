const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'
).replace(/\/+$/, '')

export async function planTrip(payload) {
  let response

  try {
    response = await fetch(`${API_BASE_URL}/api/trips/plan/`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(payload),
    })
  } catch {
    throw new Error('Unable to reach the server. Check your connection and try again.')
  }

  let data
  try {
    data = await response.json()
  } catch {
    throw new Error('The server returned an invalid response. Please try again.')
  }

  if (!response.ok) {
    const message = data?.error?.message || data?.detail
    if (typeof message === 'string' && message.trim()) {
      throw new Error(message)
    }

    // DRF validation errors contain arrays of messages keyed by field name.
    const fieldErrors = data && typeof data === 'object' && !Array.isArray(data)
      ? Object.entries(data)
        .filter(([, messages]) => Array.isArray(messages))
        .map(([field, messages]) => {
          const text = messages.filter((message) => typeof message === 'string').join(' ')
          return text ? `${field}: ${text}` : ''
        })
        .filter(Boolean)
        .join(' ')
      : ''

    throw new Error(fieldErrors || 'Unable to plan the trip. Check your inputs and try again.')
  }

  return data
}
