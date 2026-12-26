import type * as maplibregl from 'maplibre-gl'
import type { ExploreState, PoiStatus } from '../api/types'
import { outline, ringLines, shortestSide, soften, veil } from '../lib/explore'
import { palette, type Basemap } from './basemap'
import { GLYPHS, drawMarker, markerLook } from './exploreIcons'

export const EMPTY: GeoJSON.FeatureCollection = { type: 'FeatureCollection', features: [] }
const STATUSES: PoiStatus[] = ['new', 'passed', 'stopped', 'seen']
type Expr = maplibregl.ExpressionSpecification

/** Paint per kind of land, plus the thin veil over everything not driven. On the light map the unseen is dimmed;
 *  the dark map has no room left below it, so there the visited counties are lifted instead. */
const LAND = {
  light: { veil: 0.2, abroad: 0.34, fog: '#1f2c3d', new: ['#1f2c3d', 0.4], crossed: ['#1f2c3d', 0.1], stopped: ['#1f2c3d', 0] },
  dark: { veil: 0.42, abroad: 0.4, fog: '#020408', new: ['#020408', 0.3], crossed: ['#86a9c8', 0.2], stopped: ['#86a9c8', 0.32] },
} as const

export const setData = (m: maplibregl.Map, id: string, data: GeoJSON.GeoJSON): void => { (m.getSource(id) as maplibregl.GeoJSONSource | undefined)?.setData(data) }

/** All sources and layers of the Explore map, bottom to top: veil, borders, places, trip. */
export function addExploreLayers(m: maplibregl.Map, basemap: Basemap): void {
  const c = palette(basemap), land = LAND[basemap], light = basemap === 'light'
  const byStatus = (i: 0 | 1): Expr => ['match', ['get', 'status'], 'stopped', land.stopped[i], 'crossed', land.crossed[i], land.new[i]]
  // The veil goes under the place names of the basemap, so an unexplored county can still be read.
  const firstSymbol = m.getStyle().layers?.find((l) => l.type === 'symbol')?.id
  for (const id of ['x-abroad', 'x-veil', 'x-edge', 'x-pois', 'x-trip', 'x-stops', 'x-picked']) m.addSource(id, { type: 'geojson', data: EMPTY })
  m.addSource('x-counties', { type: 'geojson', data: EMPTY, promoteId: 'code' })

  m.addLayer({ id: 'x-county-fill', type: 'fill', source: 'x-counties', paint: { 'fill-antialias': false, 'fill-color': byStatus(0), 'fill-opacity': byStatus(1) } }, firstSymbol)
  m.addLayer({ id: 'x-abroad', type: 'fill', source: 'x-abroad', paint: { 'fill-antialias': false, 'fill-color': land.fog, 'fill-opacity': land.abroad } }, firstSymbol)
  m.addLayer({ id: 'x-veil', type: 'fill', source: 'x-veil', paint: { 'fill-antialias': false, 'fill-color': land.fog, 'fill-opacity': land.veil } }, firstSymbol)
  // The edge of what has been driven glows a little, like headlights reaching into the dark.
  m.addLayer({ id: 'x-edge-glow', type: 'line', source: 'x-edge', layout: { 'line-join': 'round' }, paint: { 'line-color': c.ev, 'line-width': ['interpolate', ['linear'], ['zoom'], 5, 5, 10, 16], 'line-blur': ['interpolate', ['linear'], ['zoom'], 5, 4, 10, 14], 'line-opacity': light ? 0.45 : 0.5 } }, firstSymbol)
  m.addLayer({ id: 'x-edge', type: 'line', source: 'x-edge', layout: { 'line-join': 'round' }, paint: { 'line-color': c.ev, 'line-width': ['interpolate', ['linear'], ['zoom'], 5, 0.8, 10, 1.6], 'line-opacity': 0.8 } }, firstSymbol)
  m.addLayer({ id: 'x-border', type: 'line', source: 'x-counties', layout: { 'line-join': 'round' }, paint: { 'line-color': '#ffffff', 'line-width': ['interpolate', ['linear'], ['zoom'], 5, 0.7, 9, 1.4], 'line-opacity': light ? 0.7 : 0.26 } }, firstSymbol)
  m.addLayer({ id: 'x-border-visited', type: 'line', source: 'x-counties', filter: ['==', ['get', 'status'], 'stopped'], layout: { 'line-join': 'round' }, paint: { 'line-color': c.ev, 'line-width': ['interpolate', ['linear'], ['zoom'], 5, 1.4, 9, 2.6] } }, firstSymbol)
  m.addLayer({ id: 'x-border-hover', type: 'line', source: 'x-counties', layout: { 'line-join': 'round' }, paint: { 'line-color': c.selected, 'line-width': 2, 'line-opacity': ['case', ['boolean', ['feature-state', 'hover'], false], 0.8, 0] } }, firstSymbol)
  m.addLayer({ id: 'x-border-picked', type: 'line', source: 'x-counties', filter: ['==', ['get', 'code'], ''], layout: { 'line-join': 'round' }, paint: { 'line-color': c.selected, 'line-width': 3 } }, firstSymbol)

  // Trip lines sit above the land and below the places.
  const cased = (id: string, width: number, color: string, opacity: Expr) =>
    m.addLayer({ id, type: 'line', source: 'x-trip', layout: { 'line-cap': 'round', 'line-join': 'round' }, paint: { 'line-color': color, 'line-width': ['interpolate', ['linear'], ['zoom'], 5, width * 0.7, 11, width * 1.3], 'line-opacity': opacity } })
  cased('x-trip-case', 8, c.stroke, ['match', ['get', 'tone'], 'quiet', 0.35, 0.95])
  cased('x-trip-line', 4.6, c.constant, ['match', ['get', 'tone'], 'quiet', 0.45, 1])

  // Every place is a dot; the icons are placed most rewarding first and step back where there is no room.
  m.addLayer({ id: 'x-poi-dot', type: 'circle', source: 'x-pois', paint: {
    'circle-radius': ['interpolate', ['linear'], ['zoom'], 4.6, 1.3, 6.5, 2.4, 9, 4],
    'circle-color': ['match', ['get', 'status'], ['new', 'passed'], c.accel, c.ev],
    'circle-stroke-color': c.stroke, 'circle-stroke-width': 0.8, 'circle-opacity': ['get', 'show'], 'circle-stroke-opacity': ['get', 'show'],
  } })
  for (const status of STATUSES) {
    for (const cat of Object.keys(GLYPHS)) {
      const img = drawMarker(cat, markerLook(status, c, light))
      if (img) m.addImage(`x-${cat}-${status}`, img, { pixelRatio: 2 })
    }
  }
  m.addLayer({ id: 'x-poi-icon', type: 'symbol', source: 'x-pois', layout: {
    'icon-image': ['get', 'icon'], 'icon-size': ['interpolate', ['linear'], ['zoom'], 4.6, 0.5, 6, 0.7, 8, 0.9, 11, 1.1],
    'symbol-sort-key': ['get', 'rank'], 'icon-padding': ['interpolate', ['linear'], ['zoom'], 5, 5, 7, 1],
    'text-field': ['step', ['zoom'], '', 8.2, ['get', 'name']], 'text-font': ['Noto Sans Bold'], 'text-size': 11.5, 'text-offset': [0, 1.35], 'text-anchor': 'top', 'text-optional': true, 'text-max-width': 9,
  }, paint: { 'icon-opacity': ['get', 'show'], 'text-opacity': ['get', 'show'], 'text-color': light ? '#111827' : '#eef2f6', 'text-halo-color': light ? '#ffffff' : '#07090d', 'text-halo-width': 1.4 } })
  m.addLayer({ id: 'x-picked', type: 'circle', source: 'x-picked', paint: { 'circle-radius': 19, 'circle-color': 'rgba(0,0,0,0)', 'circle-stroke-color': c.selected, 'circle-stroke-width': 2.5 } })

  m.addLayer({ id: 'x-stop', type: 'circle', source: 'x-stops', paint: { 'circle-radius': ['case', ['get', 'hub'], 6, 12.5], 'circle-color': ['case', ['get', 'hub'], c.stroke, c.constant], 'circle-stroke-color': ['case', ['get', 'hub'], c.constant, c.stroke], 'circle-stroke-width': ['case', ['get', 'hub'], 3.5, 2.2], 'circle-opacity': ['get', 'show'], 'circle-stroke-opacity': ['get', 'show'] } })
  m.addLayer({ id: 'x-stop-n', type: 'symbol', source: 'x-stops', layout: { 'text-field': ['get', 'label'], 'text-font': ['Noto Sans Bold'], 'text-size': 13, 'text-allow-overlap': true, 'text-ignore-placement': true }, paint: { 'text-color': light ? '#ffffff' : '#07131f', 'text-opacity': ['get', 'show'] } })
}

/** The parts that change only when the driven area or the counties change. */
export function landData(state: ExploreState): { abroad: GeoJSON.Feature; veil: GeoJSON.Feature; edge: GeoJSON.Feature } {
  const rings = outline(state.explored.features.map((f) => f.geometry))
  const radius = shortestSide(rings) * 0.6
  const driven = rings.map((r) => soften(r, radius))
  return { abroad: veil(outline(state.counties.features.map((f) => f.geometry))), veil: veil(driven), edge: ringLines(driven) }
}
