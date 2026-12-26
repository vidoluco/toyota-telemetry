import type { ExplorePlan, ExplorePoi, ExploreState, PlanRoute } from '../api/types'

/** An invented country of three square counties. Nothing here is a real place. */
const square = (x: number, y: number, s = 1): GeoJSON.Polygon => ({ type: 'Polygon', coordinates: [[[x, y], [x + s, y], [x + s, y + s], [x, y + s], [x, y]]] })

export const poi = (id: string, name: string, county: string, over: Partial<ExplorePoi> = {}): ExplorePoi => ({
  id, name, name_local: `${name} local`, county, town: `${name} town`, lat: 45.5, lon: 20.5, categories: ['castle'],
  story: `The story of ${name}.`, tip: `The tip for ${name}.`, visit_min: 60, months: [5, 6, 7], closure: null, must: 2, wikidata: null,
  sources: ['https://www.example.org/page', 'javascript:alert(1)'], status: 'new', marked: null, ...over,
})

export function exploreState(): ExploreState {
  const pois = [poi('mill', 'Clockmaker Mill', 'north'), poi('tower', 'Crooked Tower', 'north', { closure: 'Road closed November to June' }), poi('baths', 'Salt Baths', 'south', { status: 'stopped', categories: ['spa'] })]
  const county = (code: string, name: string, x: number, status: 'stopped' | 'crossed' | 'new', pct: number) => ({
    type: 'Feature' as const, geometry: square(x, 45),
    properties: { code, name, status, explored_pct: pct, pois: pois.filter((p) => p.county === code).length, pois_seen: code === 'south' ? 1 : 0, marked: false },
  })
  return {
    available: true, country: { code: 'XX', name: 'Testland' }, history_since: '2026-05-10', start: { hub_id: 'hub-south', name: 'Southton' },
    hubs: [{ id: 'hub-south', name: 'Southton', county: 'south', lat: 45.2, lon: 21.5 }, { id: 'hub-north', name: 'Northam', county: 'north', lat: 45.2, lon: 20.5 }],
    categories: [{ id: 'castle', label: 'Castles', count: 2 }, { id: 'spa', label: 'Spas', count: 1 }],
    coverage: { counties_total: 3, counties_stopped: 1, counties_crossed: 1, area_pct: 12, pois_total: 3, pois_seen: 1 },
    counties: { type: 'FeatureCollection', features: [county('north', 'Northland', 20, 'new', 0), county('south', 'Southland', 21, 'stopped', 40), county('east', 'Eastland', 22, 'crossed', 5)] },
    explored: { type: 'FeatureCollection', features: [{ type: 'Feature', properties: {}, geometry: square(21.2, 45.2, 0.1) }] },
    pois,
  }
}

export function planRoute(id: string, title: string, stops: ExplorePoi[]): PlanRoute {
  const hub = { id: 'hub-south', name: 'Southton', lat: 45.2, lon: 21.5 }
  const ids = [hub.id, ...stops.map((s) => s.id), hub.id]
  return {
    id, title, why: `Why ${title}.`, new_counties: ['Northland'], total_km: 120, total_drive_min: 150, total_visit_min: 60 * stops.length, fuel: { litres: 5.4, cost: 49, currency: 'RON', l_per_100km: 4.5, price_known: false }, warnings: ['One road is steep.'],
    days: [{
      day: 1, weather: { date: '2027-01-02', text: 'rain', wet: true, rain_pct: 70, t_min: 1, t_max: 6 }, from: hub, to: hub, overnight: null, camps: [{ name: 'Pine Camp', lat: 45.21, lon: 21.4, website: null, km: 4.2, near: 'Southton' }], drive_min: 150, visit_min: 60 * stops.length, km: 120,
      legs: ids.slice(1).map((to, i) => ({ from_id: ids[i]!, to_id: to, km: 40, min: 50 + i, line: [[21.5, 45.2], [20.5, 45.5]] })),
      stops: stops.map((p, i) => ({ order: i + 1, poi: p, arrive_after_min: 50 + i * 111 })), gmaps_url: 'https://www.google.com/maps/dir/?api=1&destination=45.2,21.5',
    }],
  }
}

export function plan(): ExplorePlan {
  const [mill, tower] = exploreState().pois
  return { understood: { categories: ['castle'], county: 'north', terms: ['Northland', 'clock'], days: null }, message: null, routes: [planRoute('a', 'The clock road', [mill!, tower!]), planRoute('b', 'Tower only', [tower!])] }
}
