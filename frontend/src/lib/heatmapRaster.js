import { isRiskScore, RISK_STYLES, UNAVAILABLE_STYLE } from './forecast.js'

const CELL_SIZE = 3
const RADIUS = 36

function rgb(hex) {
  return [1, 3, 5].map((index) => parseInt(hex.slice(index, index + 2), 16))
}

const COLORS = RISK_STYLES.map(({ color }) => rgb(color))
const MISSING_COLOR = rgb(UNAVAILABLE_STYLE.color)

// A nearest-sample surface preserves categorical risk without summing sample density.
// Three-pixel cells and a bounded brush keep redraws inexpensive for 120 locations.
export function createHeatmapRaster(points, width, height) {
  const columns = Math.max(0, Math.ceil(width / CELL_SIZE))
  const rows = Math.max(0, Math.ceil(height / CELL_SIZE))
  const nearestDistances = new Float64Array(columns * rows).fill(Infinity)
  const scores = new Int8Array(columns * rows).fill(-2)
  const radiusSquared = RADIUS * RADIUS

  for (const point of points) {
    if (!Number.isFinite(point.x) || !Number.isFinite(point.y)) continue
    const score = isRiskScore(point.score) ? point.score : -1
    const left = Math.max(0, Math.floor((point.x - RADIUS) / CELL_SIZE))
    const right = Math.min(columns - 1, Math.ceil((point.x + RADIUS) / CELL_SIZE))
    const top = Math.max(0, Math.floor((point.y - RADIUS) / CELL_SIZE))
    const bottom = Math.min(rows - 1, Math.ceil((point.y + RADIUS) / CELL_SIZE))

    for (let y = top; y <= bottom; y += 1) {
      for (let x = left; x <= right; x += 1) {
        const dx = x * CELL_SIZE + CELL_SIZE / 2 - point.x
        const dy = y * CELL_SIZE + CELL_SIZE / 2 - point.y
        const distance = dx * dx + dy * dy
        const index = y * columns + x
        if (distance >= radiusSquared) continue
        // Missing data wins an exact overlap instead of appearing as a valid risk.
        if (distance < nearestDistances[index] || (distance === nearestDistances[index] && score === -1)) {
          nearestDistances[index] = distance
          scores[index] = score
        }
      }
    }
  }

  const pixels = new Uint8ClampedArray(columns * rows * 4)
  for (let index = 0; index < scores.length; index += 1) {
    const score = scores[index]
    if (score === -2) continue
    const color = score === -1 ? MISSING_COLOR : COLORS[score]
    const fade = 1 - Math.sqrt(nearestDistances[index]) / RADIUS
    const stripe = (index % columns + Math.floor(index / columns)) % 6 < 3
    const alpha = score === -1 ? (stripe ? 180 : 70) : 180
    pixels.set([...color, Math.round(alpha * fade)], index * 4)
  }

  return { width: columns, height: rows, pixels }
}
