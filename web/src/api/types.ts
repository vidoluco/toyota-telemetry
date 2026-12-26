// Types mirror docs/api-contract.md exactly.
import type * as GeoJSON from 'geojson'
export type LatLon = { lat: number; lon: number }

export type Vehicle = {
  vin: string
  model: string
  model_year: string
  manufactured: string
  color: string
  odometer_km: number
  fuel_level_pct: number
  range_km: number
  last_location: { lat: number; lon: number; ts: string }
  services: { date: string; mileage_km: number; provider: string }[]
  history_from: string
  trips_total: number
}

export type Scores = {
  global: number
  acceleration: number
  braking: number
  constant_speed?: number | null
  advice?: number | null
}

export type Summary = {
  avg_speed: number | null
  trips: number
  km: number
  hours: number
  fuel_l: number
  l_per_100km: number
  cost: number
  ev_share_km: number
  ev_share_time: number
  scores: Scores
  events: { harsh_brake: number; harsh_accel: number; smooth_brake: number; smooth_accel: number; other: number }
  harsh_per_100km: number
  night_trips: number
  overspeed_km: number
  highway_km: number
  longest_trip: { id: string; km: number } | null
  best_trip: { id: string; score: number } | null
  worst_trip: { id: string; score: number } | null
  climb_m: number
}

export type Trip = {
  id: string
  start_ts: string
  end_ts: string
  start: LatLon
  end: LatLon
  km: number
  duration_s: number
  avg_speed: number
  fuel_l: number
  l_per_100km: number | null
  cost: number
  ev_km: number
  ev_share: number
  night: boolean
  scores: Scores
  events: { harsh_brake: number; harsh_accel: number; good: number }
  overspeed_km: number
  highway_km: number
  mode_share: { eco: number; normal: number; power: number }
  climb_m: number
  descent_m: number
  bbox: [number, number, number, number]
}

export type RouteProps = {
  trip_id: string
  is_ev: boolean
  mode?: number
  overspeed: boolean
  highway?: boolean
  speed_est: number
  start_ts?: string
}

export type EventType = 'A' | 'B' | 'C'
export type EventProps = {
  id: string
  trip_id: string
  ts: string
  type: EventType
  good: boolean
  code: number
  label: string
  severity: number
  slope: number
}

export type LineFeature = GeoJSON.Feature<GeoJSON.LineString, RouteProps>
export type PointFeature = GeoJSON.Feature<GeoJSON.Point, EventProps>
export type RouteCollection = GeoJSON.FeatureCollection<GeoJSON.LineString, RouteProps>
export type EventCollection = GeoJSON.FeatureCollection<GeoJSON.Point, EventProps>

export type ProfilePoint = { t: number; km: number; speed_est: number; elevation_m: number | null; is_ev: boolean }

export type TripDetail = Trip & {
  route: RouteCollection
  events: EventCollection
  profile: ProfilePoint[]
}

export type Hotspot = {
  lat: number
  lon: number
  count: number
  harsh_brake: number
  harsh_accel: number
  good: number
  trips: string[]
  score: number
  label: string
  elevation_m: number | null
  last_ts: string
  slope_avg: number
}

export type Heatmap = {
  weekday_hour: { weekday: number; hour: number; trips: number; km: number; harsh: number }[]
  daily: {
    date: string
    trips: number
    km: number
    fuel_l: number
    l_per_100km: number
    score: number
    harsh: number
    ev_share: number
  }[]
}

export type Monthly = {
  year: number
  month: number
  km: number
  hours: number
  fuel_l: number
  l_per_100km: number
  avg_speed: number
  scores: Scores
  ev_share_km: number
  ev_share_time: number
}

export type Settings = { fuel_price: number; fuel_price_manual: number; fuel_price_source: 'fills' | 'manual' | 'env' | 'default'; fuel_price_fills: number; currency: string; tank_capacity_l: number }
export type SyncResult = { fetched_trips: number; new_trips: number; updated_trips: number; snapshot_ts: string }

export type DateRange = { from?: string; to?: string }

// ---- places, journeys, commute coach
export type Place = {
  id: number; lat: number; lon: number; name: string | null; auto_name: string | null; label: string
  visits: number; departures: number; arrivals: number; km_to_here: number; fuel_l_to_here: number; cost_to_here: number
  harsh_to_here: number; dwell_median_min: number | null; first_ts: string | null; last_ts: string | null
  arrival_hours: { hour: number; n: number }[]
}
export type Journey = {
  from: number; to: number; from_label: string | null; to_label: string | null; trips: number; is_commute: boolean; loop: boolean
  duration_median_min: number; duration_min_min: number; duration_max_min: number; km_median: number
  l_per_100km_median: number | null; cost_total: number; harsh_per_trip: number; ev_share: number; last_ts: string; trip_ids: string[]
}
export type CommuteRun = {
  id: string; start_ts: string; weekday: number; hour: number; minute: number; slot: string; duration_min: number; km: number
  l_per_100km: number | null; cost: number; score: number | null; harsh: number; harsh_arrival: number; ev_share: number; night: boolean
}
export type CommuteSlot = { slot: string; runs: number; duration_median_min: number; l_per_100km_median: number | null; harsh_per_run: number; score_avg: number }
export type Commute = { from: number; to: number; runs: CommuteRun[]; slots: CommuteSlot[]; typical_duration_min: number; best_run: string; findings: string[]; harsh_arrival_share: number }
export type Chain = { start_ts: string; end_ts: string; legs: number; stops: string[]; km: number; trip_ids: string[]; minutes: number }

// ---- streets where you speed
export type Street = {
  id: string; lat: number; lon: number; trips: number; segments: number; km_over: number; seconds_over: number
  speed_avg: number; speed_max: number; highway: boolean; last_ts: string; line: [number, number][]; score: number
}
export type StreetCollection = GeoJSON.FeatureCollection<GeoJSON.LineString, Omit<Street, 'line'>>

// ---- tank log
export type Fill = {
  ts: string; prev_ts: string | null; odometer_km: number | null; pct_before: number | null; pct_after: number | null
  litres_est: number | null; litres: number | null; price_per_l: number | null; note: string | null
  litres_used: number | null; price_used: number; cost: number | null; km_since_prev: number | null
  l_per_100km_real: number | null; l_per_100km_toyota: number | null; estimated: boolean
}
export type Tank = {
  fills: number; litres_total: number; cost_total: number; l_per_100km_real: number | null; l_per_100km_toyota: number | null
  snapshots: number; first_snapshot: string | null; level_now: number | null; range_now: number | null; odometer_now: number | null
  levels: { ts: string; pct: number | null; odometer_km: number | null; range_km: number | null }[]; tank_capacity_l: number
  fills_list: Fill[]
}

// ---- insights
export type Week = { start: string; end: string }
export type Digest = {
  empty?: boolean; week: Week; summary: Summary; previous: Summary
  delta: Record<'km' | 'fuel_l' | 'l_per_100km' | 'cost' | 'harsh_per_100km' | 'ev_share_km', number | null>
  score_delta: number | null; headlines: string[]; hotspots: Hotspot[]; streets: Street[]
  journeys: (Journey & { trips_this_week: number })[]; fills: Fill[]; worst_trip: Trip | null; best_trip: Trip | null
  days: Heatmap['daily']
}

// ---- seasonal consumption
export type SeasonId = 'summer' | 'autumn' | 'winter' | 'spring'
export type ConsumptionBucket = {
  trips: number
  km: number
  hours: number
  fuel_l: number
  l_per_100km: number | null
  cost: number
  cost_per_100km: number | null
  ev_share_km: number | null
  avg_speed: number | null
  highway_share: number | null
  short_trips_share: number | null
}
export type SeasonConsumption = ConsumptionBucket & {
  id: SeasonId | 'warm' | 'cold'
  label: string
  months_label: string
}
export type MonthConsumption = ConsumptionBucket & {
  ym: string
  year: number
  month: number
  season: SeasonId
}
export type ConsumptionReport = {
  seasons: SeasonConsumption[]
  halves: { warm: SeasonConsumption; cold: SeasonConsumption }
  monthly: MonthConsumption[]
  overall: ConsumptionBucket
}

// ---- explore: what is left to see, and trips to go and see it
export type CountyStatus = 'stopped' | 'crossed' | 'new'
export type PoiStatus = 'seen' | 'stopped' | 'passed' | 'new'
export type ExploreHub = { id: string; name: string; county: string; lat: number; lon: number }
export type Camp = { name: string; lat: number; lon: number; website: string | null; km: number; near: string }
export type ExplorePoi = {
  /** Campsites close by, nearest first. */
  camps?: Camp[]
  id: string; name: string; name_local: string; county: string; town: string; lat: number; lon: number
  categories: string[]; story: string; tip: string; visit_min: number; months: number[]; closure: string | null
  must: 1 | 2 | 3; wikidata: string | null; sources: string[]
  status: PoiStatus; marked: boolean | null
  /** Seen, but still to be suggested. Older servers do not send it. */
  again?: boolean
}
export type CountyProps = { code: string; name: string; status: CountyStatus; explored_pct: number; pois: number; pois_seen: number; marked: boolean }
export type CountyCollection = GeoJSON.FeatureCollection<GeoJSON.Polygon | GeoJSON.MultiPolygon, CountyProps>
export type ExploreCoverage = { counties_total: number; counties_stopped: number; counties_crossed: number; area_pct: number; pois_total: number; pois_seen: number }
export type ExploreState = {
  available: boolean
  country: { code: string; name: string } | null
  history_since: string | null
  start: { hub_id: string; name: string; chosen?: boolean } | null
  /** Towns the driver can say they live in, from every guide. Older servers do not send it. */
  home_choices?: { id: string; name: string; country: string }[]
  hubs: ExploreHub[]
  categories: { id: string; label: string; count: number }[]
  coverage: ExploreCoverage
  counties: CountyCollection
  explored: GeoJSON.FeatureCollection<GeoJSON.Polygon | GeoJSON.MultiPolygon>
  pois: ExplorePoi[]
}
export type ExploreCountyMark = { code: string; status: CountyStatus; marked: boolean }
export type ExplorePlanRequest = {
  days: number; start?: string; text?: string; categories?: string[]; county?: string
  month?: number; include_seen?: boolean; max_drive_h?: number; avoid?: string[]
}
export type Understood = { categories: string[]; county: string | null; terms: string[]; days: number | null }
export type PlanPoint = { id: string; name: string; lat: number; lon: number }
export type PlanLeg = { from_id: string; to_id: string; km: number; min: number; line: [number, number][] }
export type PlanStop = { order: number; poi: ExplorePoi; arrive_after_min: number }
/** The forecast for the worst of the day's stops, if the trip starts next Saturday. */
export type DayWeather = { date: string; text: string; wet: boolean; rain_pct: number | null; t_min: number; t_max: number }
export type PlanDay = {
  weather?: DayWeather | null
  day: number; from: PlanPoint; to: PlanPoint; overnight: string | null
  camps?: Camp[]; drive_min: number; visit_min: number; km: number; legs: PlanLeg[]; stops: PlanStop[]; gmaps_url: string
}
export type PlanRoute = {
  /** Estimate from the driver's own average consumption. Null before the first trip. */
  fuel?: { litres: number; cost: number; currency: string; l_per_100km: number; price_known: boolean } | null
  id: string; title: string; why: string; new_counties: string[]; total_km: number; total_drive_min: number; total_visit_min: number
  days: PlanDay[]; warnings: string[]
}
export type ExplorePlan = { understood: Understood; routes: PlanRoute[]; message: string | null }
