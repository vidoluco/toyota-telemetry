import * as maplibregl from 'maplibre-gl'
import { useEffect, useMemo, useRef, useState } from 'react'
import type { ExploreState, PlanRoute } from '../../api/types'
import { COUNTY_STATUS, POI_STATUS, isSeen, numberDays, type Bounds, type Padding } from '../../lib/explore'
import type { Basemap } from '../../map/basemap'
import { EMPTY, addExploreLayers, landData, setData } from '../../map/exploreLayers'
import { WORLD, createTerrainMap } from '../../map/terrain'
import { reduced } from './ui'

/** Where the camera should go. A new key is a new request; the same key is never framed twice. */
export type Focus = { key: string; bounds: Bounds; maxZoom?: number }

type Props = {
  state: ExploreState
  basemap: Basemap
  options: PlanRoute[]
  trip: PlanRoute | null
  day: number | null
  interests: string[]
  poi: string | null
  county: string | null
  focus: Focus | null
  padding: () => Padding
  onPoi: (id: string) => void
  onCounty: (code: string) => void
  onRoute: (id: string) => void
}

export function ExploreMap(props: Props) {
  const { state, basemap, options, trip, day, interests, poi, county, focus } = props
  const host = useRef<HTMLDivElement>(null)
  const map = useRef<maplibregl.Map | null>(null)
  const camera = useRef<maplibregl.CameraOptions>(WORLD)
  const framed = useRef<string | null>(null)
  /** True until the owner moves the map by hand: only then may a resize frame the same thing again. */
  const untouched = useRef(true)
  const [ready, setReady] = useState(false)
  // Map listeners are attached once and must always see the current handlers.
  const live = useRef(props)
  useEffect(() => { live.current = props })

  useEffect(() => {
    if (!host.current) return
    let gone = false
    const box = document.createElement('div')
    box.className = 'h-full w-full'
    host.current.append(box)
    createTerrainMap(box, camera.current, 1.2, basemap).then((m) => {
      if (gone) { m.remove(); return }
      map.current = m
      addExploreLayers(m, basemap)
      wire(m, live)
      m.on('movestart', (e) => { if ((e as { originalEvent?: Event }).originalEvent) untouched.current = false })
      m.on('resize', () => { if (untouched.current && framed.current) frame(m, live.current, 0) })
      setReady(true)
    })
    return () => {
      gone = true
      const m = map.current
      if (m) { camera.current = { center: m.getCenter(), zoom: m.getZoom(), pitch: m.getPitch(), bearing: m.getBearing() }; m.remove() }
      map.current = null
      box.remove()
      setReady(false)
    }
  }, [basemap])

  // Land: the driven area never changes with a tick, so the heavy outlines are built once per answer.
  const land = useMemo(() => landData({ explored: state.explored, counties: state.counties } as ExploreState), [state.explored, state.counties])
  useEffect(() => {
    const m = map.current; if (!ready || !m) return
    setData(m, 'x-counties', state.counties)
    setData(m, 'x-abroad', land.abroad)
    setData(m, 'x-veil', land.veil)
    setData(m, 'x-edge', land.edge)
  }, [ready, land, state.counties])

  const stops = useMemo(() => (trip ? numberDays(trip).flatMap((d) => d.stops.map((s) => ({ ...s, day: d.day }))) : []), [trip])

  const pois = useMemo<GeoJSON.FeatureCollection>(() => {
    const onTrip = new Set(stops.map((s) => s.poi.id))
    return { type: 'FeatureCollection', features: state.pois.filter((p) => !onTrip.has(p.id)).map((p) => {
      const off = interests.length > 0 && !p.categories.some((c) => interests.includes(c))
      const cat = p.categories.find((c) => interests.includes(c)) ?? p.categories[0] ?? ''
      return { type: 'Feature', geometry: { type: 'Point', coordinates: [p.lon, p.lat] }, properties: {
        id: p.id, name: p.name, status: p.status, icon: `x-${cat}-${p.status}`,
        rank: (off ? 100 : 0) + (3 - p.must) * 10 + (isSeen(p.status) ? 5 : 0),
        show: p.id === poi ? 1 : off ? 0.2 : trip ? 0.4 : options.length ? 0.6 : 1,
      } }
    }) }
  }, [state.pois, stops, interests, trip, options.length, poi])
  useEffect(() => { const m = map.current; if (ready && m) setData(m, 'x-pois', pois) }, [ready, pois])

  useEffect(() => {
    const m = map.current; if (!ready || !m) return
    const line = (r: PlanRoute, tone: (d: number) => string) => r.days.flatMap((d) => d.legs.filter((l) => l.line.length > 1).map((l): GeoJSON.Feature => ({ type: 'Feature', geometry: { type: 'LineString', coordinates: l.line }, properties: { route: r.id, day: d.day, tone: tone(d.day) } })))
    const shown = trip ? line(trip, (d) => (day === null || d === day ? 'full' : 'quiet')) : options.flatMap((r) => line(r, () => 'full'))
    setData(m, 'x-trip', { type: 'FeatureCollection', features: shown })
    if (!trip) { setData(m, 'x-stops', EMPTY); return }
    const dot = (lon: number, lat: number, properties: GeoJSON.GeoJsonProperties): GeoJSON.Feature => ({ type: 'Feature', geometry: { type: 'Point', coordinates: [lon, lat] }, properties })
    const hubs = new Map(trip.days.flatMap((d) => [d.from, d.to]).map((h) => [h.id, h]))
    setData(m, 'x-stops', { type: 'FeatureCollection', features: [
      ...[...hubs.values()].map((h) => dot(h.lon, h.lat, { hub: true, label: '', show: 1 })),
      ...stops.map((s) => dot(s.poi.lon, s.poi.lat, { hub: false, id: s.poi.id, label: String(s.n), show: day === null || s.day === day ? 1 : 0.35 })),
    ] })
  }, [ready, trip, options, day, stops])

  useEffect(() => {
    const m = map.current; if (!ready || !m) return
    m.setFilter('x-border-picked', ['==', ['get', 'code'], county ?? ''])
    const p = poi ? state.pois.find((x) => x.id === poi) : undefined
    setData(m, 'x-picked', p ? { type: 'Feature', properties: {}, geometry: { type: 'Point', coordinates: [p.lon, p.lat] } } : EMPTY)
  }, [ready, county, poi, state.pois])

  useEffect(() => {
    const m = map.current; if (!ready || !m || !focus || framed.current === focus.key) return
    const first = framed.current === null
    framed.current = focus.key
    untouched.current = true
    frame(m, live.current, first || reduced ? 0 : 900)
  }, [ready, focus])

  return (
    <>
      <div ref={host} className="absolute inset-0" role="region" aria-label={`Map of ${state.country?.name ?? 'the country'}. Counties and places can also be opened from the panel.`} />
      {!ready && <div className="absolute inset-x-0 top-16 grid place-items-center pointer-events-none"><div className="material rounded-xl px-4 py-2 small">Drawing the map…</div></div>}
    </>
  )
}

function frame(m: maplibregl.Map, { focus, padding }: Props, duration: number): void {
  if (focus) m.fitBounds(focus.bounds, { padding: padding(), maxZoom: focus.maxZoom ?? 11, pitch: 0, bearing: 0, duration })
}

function wire(m: maplibregl.Map, live: { current: Props }): void {
  const popup = new maplibregl.Popup({ closeButton: false, closeOnClick: false, offset: 16 })
  let hovered: string | null = null
  const hover = (code: string | null) => {
    if (code === hovered) return
    if (hovered) m.setFeatureState({ source: 'x-counties', id: hovered }, { hover: false })
    if (code) m.setFeatureState({ source: 'x-counties', id: code }, { hover: true })
    hovered = code
  }
  /** What is under the pointer, most specific first. `slack` widens the target for a finger. */
  const pick = (at: maplibregl.Point, slack: number): { kind: 'poi' | 'route' | 'county'; id: string } | null => {
    const box: [maplibregl.PointLike, maplibregl.PointLike] = [[at.x - slack, at.y - slack], [at.x + slack, at.y + slack]]
    const near = m.queryRenderedFeatures(box, { layers: ['x-stop', 'x-poi-icon', 'x-poi-dot'] })
      .filter((f) => f.properties.id && f.geometry.type === 'Point')
      .map((f) => { const p = m.project((f.geometry as GeoJSON.Point).coordinates as [number, number]); return { id: String(f.properties.id), d: Math.hypot(p.x - at.x, p.y - at.y) } })
      .sort((a, b) => a.d - b.d)[0]
    if (near) return { kind: 'poi', id: near.id }
    const route = live.current.trip ? undefined : m.queryRenderedFeatures(box, { layers: ['x-trip-case'] })[0]
    if (route) return { kind: 'route', id: String(route.properties.route) }
    const land = m.queryRenderedFeatures(at, { layers: ['x-county-fill'] })[0]
    return land ? { kind: 'county', id: String(land.properties.code) } : null
  }
  m.on('click', (e) => {
    const finger = window.matchMedia('(pointer: coarse)').matches
    const hit = pick(e.point, finger ? 16 : 5)
    popup.remove()
    if (hit?.kind === 'poi') live.current.onPoi(hit.id)
    else if (hit?.kind === 'route') live.current.onRoute(hit.id)
    else if (hit) live.current.onCounty(hit.id)
  })
  m.on('mousemove', (e) => {
    if (!window.matchMedia('(hover: hover)').matches) return
    const hit = pick(e.point, 3)
    m.getCanvas().style.cursor = hit ? 'pointer' : ''
    hover(hit?.kind === 'county' ? hit.id : null)
    const { state, options } = live.current
    const poi = hit?.kind === 'poi' ? state.pois.find((p) => p.id === hit.id) : undefined
    const land = hit?.kind === 'county' ? state.counties.features.find((f) => f.properties.code === hit.id)?.properties : undefined
    const route = hit?.kind === 'route' ? options.find((r) => r.id === hit.id) : undefined
    const text = poi ? [poi.name, POI_STATUS[poi.status]] : land ? [land.name, `${COUNTY_STATUS[land.status]}, ${land.pois_seen} of ${land.pois} places seen`] : route ? [route.title, 'Open this trip'] : null
    if (!text) { popup.remove(); return }
    const node = document.createElement('div')
    const strong = document.createElement('div'); strong.style.fontWeight = '600'; strong.textContent = text[0]!
    const line = document.createElement('div'); line.textContent = text[1]!
    node.append(strong, line)
    popup.setLngLat(e.lngLat).setDOMContent(node).addTo(m)
  })
  m.on('mouseout', () => { hover(null); popup.remove() })
}
