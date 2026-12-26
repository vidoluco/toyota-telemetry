import type {
  Chain, Commute, ConsumptionReport, DateRange, Digest, EventCollection, ExploreCountyMark, ExplorePlan, ExplorePlanRequest, ExplorePoi, ExploreState,
  Fill, Heatmap, Hotspot, Journey, Monthly, Place, RouteCollection,
  Settings, Street, StreetCollection, Summary, SyncResult, Tank, Trip, TripDetail, Vehicle, Week,
} from './types'

function qs(params: Record<string, string | number | boolean | undefined>): string {
  const p = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== '') p.set(k, String(v))
  const s = p.toString()
  return s ? `?${s}` : ''
}

/** What the server said went wrong, when it said it in plain text. FastAPI puts it in `detail`. */
async function detailOf(res: Response): Promise<string | null> {
  try {
    const body = (await res.json()) as { detail?: unknown }
    if (typeof body.detail === 'string') return body.detail
    if (Array.isArray(body.detail)) return (body.detail as { msg?: string }[]).map((d) => d.msg).filter(Boolean).join('. ') || null
  } catch { /* not JSON: nothing to quote */ }
  return null
}

async function http<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, { headers: { 'content-type': 'application/json' }, ...init })
  if (!res.ok) throw new Error((await detailOf(res)) ?? `${res.status} ${res.statusText} on ${path}`)
  try {
    return (await res.json()) as T
  } catch {
    // A server that does not know the route answers with the dashboard page itself.
    throw new Error(`The server does not know ${path.split('?')[0]}. It is probably an older version: update it and restart it.`)
  }
}

type Api = {
  vehicle(): Promise<Vehicle>
  summary(r: DateRange): Promise<Summary>
  trips(r: DateRange): Promise<Trip[]>
  trip(id: string): Promise<TripDetail>
  routes(r: DateRange, tolerance?: number): Promise<RouteCollection>
  events(r: DateRange, type?: string, good?: boolean): Promise<EventCollection>
  hotspots(r: DateRange, radiusM?: number, minCount?: number): Promise<Hotspot[]>
  heatmap(r: DateRange): Promise<Heatmap>
  monthly(): Promise<Monthly[]>
  settings(): Promise<Settings>
  saveSettings(s: Partial<Settings>): Promise<Settings>
  sync(days?: number): Promise<SyncResult>
  places(r?: DateRange): Promise<Place[]>
  renamePlace(id: number, name: string | null): Promise<Place>
  journeys(minTrips?: number, r?: DateRange): Promise<Journey[]>
  commute(from: number, to: number): Promise<Commute>
  chains(r?: DateRange): Promise<Chain[]>
  isDemo(): Promise<{ demo: boolean }>
  streets(r: DateRange, minTrips?: number): Promise<Street[]>
  streetsGeojson(r: DateRange, minTrips?: number): Promise<StreetCollection>
  tank(): Promise<Tank>
  editFill(ts: string, patch: { litres?: number; price_per_l?: number; note?: string }): Promise<Fill>
  addFill(body: { ts: string; litres: number; price_per_l?: number; odometer_km?: number; note?: string }): Promise<Fill>
  weeks(): Promise<Week[]>
  insights(week?: string): Promise<Digest>
  consumption(): Promise<ConsumptionReport>
  explore(): Promise<ExploreState>
  setExploreHome(hubId: string | null): Promise<ExploreState>
  markPoi(id: string, seen: boolean | null): Promise<ExplorePoi>
  markAgain(id: string, again: boolean): Promise<ExplorePoi>
  markCounty(code: string, seen: true | null): Promise<ExploreCountyMark>
  planTrip(body: ExplorePlanRequest): Promise<ExplorePlan>
}

const live: Api = {
  vehicle: () => http('/vehicle'),
  summary: (r) => http(`/summary${qs(r)}`),
  trips: (r) => http(`/trips${qs(r)}`),
  trip: (id) => http(`/trips/${encodeURIComponent(id)}`),
  routes: (r, tolerance) => http(`/routes.geojson${qs({ ...r, tolerance })}`),
  events: (r, type, good) => http(`/events.geojson${qs({ ...r, type, good })}`),
  hotspots: (r, radius_m, min_count) => http(`/hotspots${qs({ ...r, radius_m, min_count })}`),
  heatmap: (r) => http(`/heatmap${qs(r)}`),
  monthly: () => http('/monthly'),
  settings: () => http('/settings'),
  saveSettings: (s) => http('/settings', { method: 'PUT', body: JSON.stringify(s) }),
  sync: (days = 14) => http(`/sync${qs({ days })}`, { method: 'POST' }),
  places: (r = {}) => http(`/places${qs(r)}`),
  renamePlace: (id, name) => http(`/places/${id}`, { method: 'PUT', body: JSON.stringify({ name }) }),
  journeys: (min_trips = 2, r = {}) => http(`/journeys${qs({ ...r, min_trips })}`),
  commute: (from, to) => http(`/commute/${from}/${to}`),
  chains: (r = {}) => http(`/chains${qs(r)}`),
  isDemo: () => http('/demo'),
  streets: (r, min_trips = 2) => http(`/streets${qs({ ...r, min_trips })}`),
  streetsGeojson: (r, min_trips = 2) => http(`/streets.geojson${qs({ ...r, min_trips })}`),
  tank: () => http('/tank'),
  editFill: (ts, patch) => http(`/tank/fills/${encodeURIComponent(ts)}`, { method: 'PUT', body: JSON.stringify(patch) }),
  addFill: (body) => http('/tank/fills', { method: 'POST', body: JSON.stringify(body) }),
  weeks: () => http('/insights/weeks'),
  insights: (week) => http(`/insights${qs({ week })}`),
  consumption: () => http('/consumption'),
  explore: () => http('/explore'),
  setExploreHome: (hubId) => http('/explore/home', { method: 'PUT', body: JSON.stringify({ hub_id: hubId }) }),
  markPoi: (id, seen) => http(`/explore/pois/${encodeURIComponent(id)}`, { method: 'PUT', body: JSON.stringify({ seen }) }),
  markAgain: (id, again) => http(`/explore/pois/${encodeURIComponent(id)}/again`, { method: 'PUT', body: JSON.stringify({ again }) }),
  markCounty: (code, seen) => http(`/explore/counties/${encodeURIComponent(code)}`, { method: 'PUT', body: JSON.stringify({ seen }) }),
  planTrip: (body) => http('/explore/plan', { method: 'POST', body: JSON.stringify(body) }),
}

export const api: Api = live
