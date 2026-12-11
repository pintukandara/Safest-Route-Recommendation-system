import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createHeatmapRaster } from '../src/lib/heatmapRaster.js'

const point = { x: 31.5, y: 31.5, score: 0 }
function centerPixel(raster) {
  const index = (10 * raster.width + 10) * 4
  return Array.from(raster.pixels.slice(index, index + 4))
}

test('Low score zero produces a visible green surface', () => {
  assert.deepEqual(centerPixel(createHeatmapRaster([point], 63, 63)), [21, 128, 61, 180])
})

test('each risk score keeps its fixed palette color across frames', () => {
  const expected = [[21, 128, 61], [161, 98, 7], [194, 65, 12], [220, 38, 38], [109, 40, 217]]
  for (let score = 0; score <= 4; score += 1) {
    const pixel = centerPixel(createHeatmapRaster([{ ...point, score }], 63, 63))
    assert.deepEqual(pixel.slice(0, 3), expected[score])
    assert.equal(pixel[3], 180)
  }
})

test('missing data is gray and visibly hatched, not Low or transparent coverage', () => {
  const raster = createHeatmapRaster([{ ...point, score: null }], 63, 63)
  assert.deepEqual(centerPixel(raster), [100, 116, 139, 180])
  const nextStripe = (10 * raster.width + 11) * 4
  assert.deepEqual(Array.from(raster.pixels.slice(nextStripe, nextStripe + 3)), [100, 116, 139])
  assert.ok(raster.pixels[nextStripe + 3] > 0 && raster.pixels[nextStripe + 3] < 100)
})

test('overlapping samples do not increase risk or opacity through density', () => {
  const single = createHeatmapRaster([point], 63, 63)
  const duplicates = createHeatmapRaster(Array(120).fill(point), 63, 63)
  assert.deepEqual(duplicates, single)
})

test('missing data wins exact overlaps regardless of input order', () => {
  const missing = { ...point, score: null }
  const first = createHeatmapRaster([point, missing], 63, 63)
  const second = createHeatmapRaster([missing, point], 63, 63)
  assert.deepEqual(first, second)
  assert.deepEqual(centerPixel(first).slice(0, 3), [100, 116, 139])
})

test('a missing location masks its nearest region even beside valid forecasts', () => {
  const raster = createHeatmapRaster([point, { x: 52.5, y: 31.5, score: null }], 90, 63)
  const index = (10 * raster.width + 17) * 4
  assert.deepEqual(Array.from(raster.pixels.slice(index, index + 3)), [100, 116, 139])
  assert.deepEqual(centerPixel(raster).slice(0, 3), [21, 128, 61])
})

test('empty, offscreen and invalid points do not fabricate colored coverage', () => {
  for (const points of [[], [{ ...point, x: -1000 }], [{ ...point, x: NaN }]]) {
    const raster = createHeatmapRaster(points, 63, 63)
    assert.ok(raster.pixels.every((value) => value === 0))
  }
})

test('areas beyond the finite sample brush remain transparent', () => {
  const raster = createHeatmapRaster([point], 150, 150)
  assert.equal(raster.pixels.at(-1), 0)
})

test('120 distinct corridor samples preserve all risk colors and missing coverage', () => {
  const points = Array.from({ length: 120 }, (_, index) => ({
    x: 20 + (index % 20) * 60,
    y: 20 + Math.floor(index / 20) * 85,
    score: index === 119 ? null : index % 5,
  }))
  const raster = createHeatmapRaster(points, 1280, 560)
  const colors = new Set()
  for (let index = 0; index < raster.pixels.length; index += 4) {
    if (raster.pixels[index + 3] > 30) colors.add(Array.from(raster.pixels.slice(index, index + 3)).join(','))
  }
  for (const color of ['21,128,61', '161,98,7', '194,65,12', '220,38,38', '109,40,217', '100,116,139']) {
    assert.ok(colors.has(color), `Missing color ${color}`)
  }
})
