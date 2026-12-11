import { DomUtil, Layer } from 'leaflet'
import { createHeatmapRaster } from './heatmapRaster.js'

export class ForecastHeatLayer extends Layer {
  constructor() {
    super()
    this.points = []
    this.frame = null
    this.canvas = null
  }

  onAdd(map) {
    const pane = map.getPane('corridor-forecast') || map.createPane('corridor-forecast')
    pane.style.zIndex = '390'
    pane.style.pointerEvents = 'none'
    this.canvas = DomUtil.create('canvas', 'leaflet-layer leaflet-zoom-hide forecast-heatmap')
    this.canvas.setAttribute('aria-hidden', 'true')
    pane.appendChild(this.canvas)
    map.on('moveend zoomend resize', this.redraw, this)
    this.redraw()
  }

  onRemove(map) {
    map.off('moveend zoomend resize', this.redraw, this)
    if (this.frame !== null) cancelAnimationFrame(this.frame)
    this.frame = null
    this.canvas.remove()
    this.canvas = null
  }

  setPoints(points) {
    this.points = points
    this.redraw()
  }

  redraw() {
    if (!this._map || !this.canvas || this.frame !== null) return
    this.frame = requestAnimationFrame(() => {
      this.frame = null
      this.draw()
    })
  }

  draw() {
    if (!this._map || !this.canvas) return
    const size = this._map.getSize()
    if (size.x <= 0 || size.y <= 0) return
    const points = this.points.map((point) => {
      const position = this._map.latLngToContainerPoint([point.lat, point.lng])
      return { x: position.x, y: position.y, score: point.score }
    })
    const raster = createHeatmapRaster(points, size.x, size.y)
    this.canvas.width = raster.width
    this.canvas.height = raster.height
    this.canvas.style.width = `${size.x}px`
    this.canvas.style.height = `${size.y}px`
    DomUtil.setPosition(this.canvas, this._map.containerPointToLayerPoint([0, 0]))
    const context = this.canvas.getContext('2d')
    const image = context.createImageData(raster.width, raster.height)
    image.data.set(raster.pixels)
    context.putImageData(image, 0, 0)
  }
}
