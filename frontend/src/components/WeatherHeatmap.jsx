import { useEffect, useRef } from 'react'
import { useMap } from 'react-leaflet'
import { ForecastHeatLayer } from '../lib/forecastHeatLayer.js'

export const WeatherHeatmap = ({ points }) => {
  const map = useMap()
  const layerRef = useRef(null)

  useEffect(() => {
    const layer = new ForecastHeatLayer().addTo(map)
    layerRef.current = layer
    return () => {
      layer.remove()
      layerRef.current = null
    }
  }, [map])

  useEffect(() => {
    layerRef.current?.setPoints(points)
  }, [points])

  return null
}
