import type {
  DayWeather, ExploreCountyMark, ExplorePlanRequest, ExplorePoi, ExploreState, PlanDay, PlanLeg, PlanRoute, PlanStop, PoiStatus, Understood,
} from '../api/types'
import { MONTHS } from './format'

// ---- wording

export const POI_STATUS: Record<PoiStatus, string> = {
  new: 'New to you', passed: 'Driven past', stopped: 'Stopped nearby', seen: 'Seen',
}
export const COUNTY_STATUS = { new: 'Not visited yet', crossed: 'Only driven through', stopped: 'Visited' } as const

/** A place counts as seen when it was ticked by hand or a trip ended next to it. */
export const isSeen = (s: PoiStatus): boolean => s === 'seen' || s === 'stopped'

export function minutes(min: number): string {
  const total = Math.round(min)
  const h = Math.floor(total / 60), m = total % 60
  if (!h) return `${m} min`
  return m ? `${h}h ${String(m).padStart(2, '0')}m` : `${h}h`
}

/** The plan only knows minutes since setting off, so clock times assume one departure time and the page says so. */
export const DEPART_MIN = 9 * 60
export function clock(afterMin: number, depart = DEPART_MIN): string {
  const t = Math.round((depart + afterMin) / 5) * 5
  return `${String(Math.floor(t / 60) % 24).padStart(2, '0')}:${String(t % 60).padStart(2, '0')}`
}

export function plural(n: number, one: string, many = `${one}s`): string { return `${n} ${n === 1 ? one : many}` }

export function daysLabel(d: number): string { return d === 0.5 ? 'half a day' : plural(d, 'day') }

/** [5,6,7,8] -> "May to Aug", [11,12,1,2] -> "Nov to Feb", all twelve -> "All year". */
export function monthsLabel(months: number[]): string {
  const on = new Set(months.filter((m) => m >= 1 && m <= 12))
  if (on.size === 0 || on.size === 12) return 'All year'
  const runs: string[] = []
  for (let m = 1; m <= 12; m++) {
    const prev = m === 1 ? 12 : m - 1
    if (!on.has(m) || on.has(prev)) continue
    let end = m
    while (on.has((end % 12) + 1)) end = (end % 12) + 1
    runs.push(end === m ? MONTHS[m - 1]! : `${MONTHS[m - 1]} to ${MONTHS[end - 1]}`)
  }
  return runs.join(', ')
}

/** "https://www.example.org/a/b" -> "example.org"; anything that is not a web address is dropped by returning null. */
export function sourceHost(url: string): string | null {
  try {
    const u = new URL(url)
    return u.protocol === 'https:' || u.protocol === 'http:' ? u.hostname.replace(/^www\./, '') : null
  } catch { return null }
}

/** "Sat 2 Jan: rain, 1 to 6°, 70% chance" */
export function weatherLine(w: DayWeather): string {
  const day = new Date(`${w.date}T12:00:00`).toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' }).replace(',', '')
  return `${day}: ${w.text}, ${w.t_min} to ${w.t_max}°${w.wet && w.rain_pct != null ? `, ${w.rain_pct}% chance` : ''}`
}

// ---- marks: the server state plus the ticks still on their way to it

export type Mark =
  | { key: number; kind: 'poi'; id: string; seen: boolean | null }
  | { key: number; kind: 'county'; code: string; seen: true | null }

/** What the switch on a place should send. Clearing the mark is preferred, so a later visit can still count;
 *  an explicit "no" is needed only when something else would keep the place seen. */
export function poiMarkFor(poi: ExplorePoi, on: boolean, countyMarked: boolean): boolean | null {
  if (on) return true
  return poi.marked === true && !countyMarked ? null : false
}

function withPois(state: ExploreState, pois: ExplorePoi[]): ExploreState {
  const seenBy = new Map<string, number>()
  let seen = 0
  for (const p of pois) if (isSeen(p.status)) { seen++; seenBy.set(p.county, (seenBy.get(p.county) ?? 0) + 1) }
  return {
    ...state, pois,
    coverage: { ...state.coverage, pois_seen: seen },
    counties: { ...state.counties, features: state.counties.features.map((f) => {
      const n = seenBy.get(f.properties.code) ?? 0
      return n === f.properties.pois_seen ? f : { ...f, properties: { ...f.properties, pois_seen: n } }
    }) },
  }
}

function withCounty(state: ExploreState, c: ExploreCountyMark): ExploreState {
  const features = state.counties.features.map((f) => (f.properties.code === c.code ? { ...f, properties: { ...f.properties, status: c.status, marked: c.marked } } : f))
  const count = (s: string) => features.filter((f) => f.properties.status === s).length
  return { ...state, counties: { ...state.counties, features }, coverage: { ...state.coverage, counties_stopped: count('stopped'), counties_crossed: count('crossed') } }
}

export function mergePoi(state: ExploreState, poi: ExplorePoi): ExploreState {
  return withPois(state, state.pois.map((p) => (p.id === poi.id ? { ...p, ...poi } : p)))
}

/** Best guess of the state once the server accepts the mark. The page reloads the truth right after. */
export function applyMark(state: ExploreState, mark: Mark): ExploreState {
  if (mark.kind === 'poi') {
    const countyMarked = (code: string) => state.counties.features.some((f) => f.properties.code === code && f.properties.marked)
    return withPois(state, state.pois.map((p) => {
      if (p.id !== mark.id) return p
      const status: PoiStatus = mark.seen === true ? 'seen'
        : mark.seen === null && countyMarked(p.county) ? 'seen'
        : p.status === 'stopped' ? (mark.seen === null ? 'stopped' : 'passed')
        : p.status === 'seen' ? 'new' : p.status
      return { ...p, marked: mark.seen, status }
    }))
  }
  const county = state.counties.features.find((f) => f.properties.code === mark.code)?.properties
  if (!county) return state
  const on = mark.seen === true
  const next = withCounty(state, { code: mark.code, marked: on, status: on ? 'stopped' : county.explored_pct > 0 ? 'crossed' : 'new' })
  return withPois(next, next.pois.map((p) => {
    if (p.county !== mark.code || p.marked !== null) return p
    return on ? { ...p, status: 'seen' } : p.status === 'seen' ? { ...p, status: 'new' } : p
  }))
}

export const applyMarks = (state: ExploreState, marks: Mark[]): ExploreState => marks.reduce(applyMark, state)

export function mergeCounty(state: ExploreState, c: ExploreCountyMark): ExploreState {
  return withCounty(applyMark(state, { key: 0, kind: 'county', code: c.code, seen: c.marked ? true : null }), c)
}

// ---- planner form -> request

export type PlanForm = {
  text: string; days: number; daysPicked: boolean; categories: string[]; county: string | null
  start: string | null; month: number | null; includeSeen: boolean
}
export const EMPTY_FORM: PlanForm = { text: '', days: 1, daysPicked: false, categories: [], county: null, start: null, month: null, includeSeen: false }

export type ReadingChip = { key: string; kind: 'category' | 'county' | 'term' | 'days'; value: string; label: string }
type Names = Pick<ExploreState, 'categories' | 'counties' | 'hubs'>

/** Lower case without diacritics: Brașov, Braşov and brasov are one word. */
export const fold = (s: string): string => s.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase()

/** The server reports a county and, among the terms, the word that named it. Those are one thing to the reader. */
function countyWords(code: string, names: Names): Set<string> {
  const county = names.counties.features.find((f) => f.properties.code === code)?.properties.name ?? code
  return new Set([county, ...names.hubs.filter((h) => h.county === code).map((h) => h.name)].map(fold))
}

/** The chips for what was read from the text, without repeating what the form already shows as chosen. */
export function readingChips(u: Understood | null, dropped: string[], form: PlanForm, names: Names): ReadingChip[] {
  if (!u) return []
  const chips: ReadingChip[] = []
  for (const c of u.categories) if (!form.categories.includes(c)) chips.push({ key: `category:${c}`, kind: 'category', value: c, label: names.categories.find((x) => x.id === c)?.label ?? c })
  // A county chosen in the form wins over the sentence, so the one in the sentence is not shown as understood.
  const place = u.county ? countyWords(u.county, names) : null
  if (u.county && !form.county) chips.push({ key: `county:${u.county}`, kind: 'county', value: u.county, label: names.counties.features.find((f) => f.properties.code === u.county)?.properties.name ?? u.county })
  for (const t of u.terms) if (!place?.has(fold(t))) chips.push({ key: `term:${t}`, kind: 'term', value: t, label: `“${t}”` })
  if (u.days != null && !form.daysPicked) chips.push({ key: 'days', kind: 'days', value: String(u.days), label: daysLabel(u.days) })
  return chips.filter((c) => !dropped.includes(c.key))
}

const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
const without = (text: string, term: string): string => text.replace(new RegExp(`(?<![\\p{L}\\p{N}])${escape(term)}(?![\\p{L}\\p{N}])`, 'giu'), ' ')
/** Parts of a sentence that mean something other than their words: a refusal, a "near", a point of departure. */
const CLAUSES = /(?<!\p{L})(?:(?:no|niente|senza|nessun[ao]?|without|f[aă]r[aă]|avoid|evita|tranne|except)\s+\p{L}+(?:\s+(?:o|or|e|and|sau|si|și)\s+\p{L}+)*|(?:near|around|vicino(?:\s+a)?|l[aâ]ng[aă]|aproape\s+de|from|da|din)\s+\p{Lu}[\p{L}-]+)/gu

/** The request for a form, once what the server read is known: explicit fields win over the text there, so a
 *  removed interest or length is answered with explicit choices, and a removed word is taken out of the text. */
export function planRequest(form: PlanForm, reading: Understood | null, dropped: string[], avoid: string[], names: Names): ExplorePlanRequest {
  const gone = (key: string) => dropped.includes(key)
  const read = reading?.categories.filter((c) => !gone(`category:${c}`)) ?? []
  const chosen = form.categories.length || read.length !== (reading?.categories.length ?? 0) ? [...new Set([...form.categories, ...read])] : []
  const droppedCounty = reading?.county && gone(`county:${reading.county}`) ? countyWords(reading.county, names) : null
  const isGone = (t: string) => gone(`term:${t}`) || !!droppedCounty?.has(fold(t))
  let text = form.text
  if (reading?.categories.length && !read.length && !chosen.length) {
    // No interest left to send: the sentence would bring the removed ones back, so only its other parts go.
    const clauses = text.match(CLAUSES) ?? []
    text = [...clauses, ...reading.terms.filter((t) => !clauses.some((c) => c.includes(t)))].join(' ')
  }
  for (const t of reading?.terms ?? []) if (isGone(t)) text = without(text, t)
  text = text.replace(/\s+/g, ' ').trim()
  const readDays = reading?.days != null && !gone('days') ? reading.days : null
  return {
    days: form.daysPicked ? form.days : readDays ?? form.days,
    ...(text ? { text } : {}),
    ...(chosen.length ? { categories: chosen } : {}),
    ...(form.county ? { county: form.county } : {}),
    ...(form.start ? { start: form.start } : {}),
    ...(form.month ? { month: form.month } : {}),
    ...(form.includeSeen ? { include_seen: true } : {}),
    ...(avoid.length ? { avoid } : {}),
  }
}

// ---- reading a plan

export const stopsOf = (r: PlanRoute): PlanStop[] => r.days.flatMap((d) => d.stops)

/** After "not this one" the server answers with fresh alternatives: stay on the one most like the trip being read. */
export function closestRoute(prev: PlanRoute | undefined, next: PlanRoute[]): PlanRoute | undefined {
  if (!prev) return next[0]
  const had = new Set(stopsOf(prev).map((s) => s.poi.id))
  const score = (r: PlanRoute) => stopsOf(r).filter((s) => had.has(s.poi.id)).length + (r.id === prev.id ? 0.5 : 0)
  return [...next].sort((a, b) => score(b) - score(a))[0]
}

export type NumberedStop = PlanStop & { n: number; leg: PlanLeg | undefined }
export type NumberedDay = Omit<PlanDay, 'stops'> & { stops: NumberedStop[]; home: PlanLeg | undefined }

/** Stops numbered through the whole trip, so a number means the same place in the list and on the map,
 *  each with the drive that leads to it, plus the last drive of the day. */
export function numberDays(route: PlanRoute): NumberedDay[] {
  let n = 0
  return route.days.map((d) => {
    const ordered = [...d.stops].sort((a, b) => a.order - b.order)
    const stops = ordered.map((s) => ({ ...s, n: ++n, leg: d.legs.find((l) => l.to_id === s.poi.id) }))
    const last = ordered[ordered.length - 1]
    return { ...d, stops, home: d.legs.find((l) => l.from_id === (last?.poi.id ?? d.from.id) && l.to_id === d.to.id) }
  })
}

// ---- geometry

export type Bounds = [[number, number], [number, number]]
type Pos = [number, number]

export function boundsOf(points: Iterable<readonly number[]>): Bounds | null {
  let w = Infinity, s = Infinity, e = -Infinity, n = -Infinity
  for (const p of points) {
    const x = p[0], y = p[1]
    if (x === undefined || y === undefined) continue
    w = Math.min(w, x); e = Math.max(e, x); s = Math.min(s, y); n = Math.max(n, y)
  }
  return w <= e ? [[w, s], [e, n]] : null
}

export const ringsOf = (g: GeoJSON.Polygon | GeoJSON.MultiPolygon): GeoJSON.Position[][] => (g.type === 'Polygon' ? g.coordinates : g.coordinates.flat())

export function dayBounds(days: PlanDay[]): Bounds | null {
  return boundsOf(days.flatMap((d) => [[d.from.lon, d.from.lat], [d.to.lon, d.to.lat], ...d.stops.map((s) => [s.poi.lon, s.poi.lat]), ...d.legs.flatMap((l) => l.line)]))
}

export type Padding = { top: number; bottom: number; left: number; right: number }

/** Room to leave around whatever the camera frames, so panels never cover it. MapLibre ignores a fit whose
 *  padding is larger than the canvas, so on a tiny screen the padding shrinks instead. */
export function cameraPadding(o: { width: number; height: number; phone: boolean; sheet: number; panel: number; card: number }): Padding {
  const p: Padding = o.phone
    ? { top: 88, bottom: o.sheet + 24, left: 28, right: 28 }
    : { top: 56, bottom: 56, left: o.panel + 48, right: o.card ? o.card + 48 : 72 }
  const shrink = (a: number, b: number, size: number, keep: number): [number, number] => {
    const room = Math.max(0, size - keep)
    if (a + b <= room) return [a, b]
    const k = room / (a + b)
    return [Math.floor(a * k), Math.floor(b * k)]
  }
  const [left, right] = shrink(p.left, p.right, o.width, 120)
  const [top, bottom] = shrink(p.top, p.bottom, o.height, 120)
  return { top, bottom, left, right }
}

const signedArea = (r: Pos[]): number => r.reduce((a, p, i) => { const q = r[(i + 1) % r.length]!; return a + p[0] * q[1] - q[0] * p[1] }, 0) / 2

/** The outline of many polygons that share edges: an edge walked in both directions is inside and cancels out.
 *  Outer rings come back counter-clockwise, holes clockwise. Works on grid cells and on the county map alike. */
export function outline(geoms: (GeoJSON.Polygon | GeoJSON.MultiPolygon)[]): Pos[][] {
  const id = (p: Pos) => `${p[0].toFixed(5)},${p[1].toFixed(5)}`
  const edges = new Map<string, [Pos, Pos]>()
  for (const g of geoms) {
    for (const poly of g.type === 'Polygon' ? [g.coordinates] : g.coordinates) {
      poly.forEach((ring, i) => {
        const pts = ring.slice(0, -1) as Pos[]
        if ((signedArea(pts) > 0) !== (i === 0)) pts.reverse()
        pts.forEach((a, j) => {
          const b = pts[(j + 1) % pts.length]!
          const back = `${id(b)}|${id(a)}`
          if (edges.has(back)) edges.delete(back)
          else if (id(a) !== id(b)) edges.set(`${id(a)}|${id(b)}`, [a, b])
        })
      })
    }
  }
  const from = new Map<string, [Pos, Pos][]>()
  for (const e of edges.values()) { const k = id(e[0]); const l = from.get(k); if (l) l.push(e); else from.set(k, [e]) }
  const rings: Pos[][] = []
  for (const list of from.values()) {
    while (list.length) {
      const ring: Pos[] = []
      let edge = list.pop()
      while (edge) {
        ring.push(edge[0])
        const next: [Pos, Pos][] = from.get(id(edge[1])) ?? []
        if (next.length > 1) {
          // Two cells touching only at a corner: turn right, which keeps them in one ring, so a road stays one lit strip.
          const dir = Math.atan2(edge[1][1] - edge[0][1], edge[1][0] - edge[0][0])
          const turn = (e: [Pos, Pos]) => { const d = Math.atan2(e[1][1] - e[0][1], e[1][0] - e[0][0]) - dir; return Math.atan2(Math.sin(d), Math.cos(d)) }
          next.sort((a, b) => turn(b) - turn(a))
        }
        edge = next.pop()
      }
      if (ring.length > 2) rings.push(ring)
    }
  }
  return rings
}

/** Round the corners of a closed ring, so the driven grid cells read as light and not as pixels. The radius is
 *  fixed: the server merges cells into long straight sides, and those must not be cut more than short ones. */
export function soften(ring: Pos[], radius: number): Pos[] {
  const toward = (a: Pos, b: Pos): Pos => {
    const len = Math.hypot(b[0] - a[0], b[1] - a[1])
    const t = len > 0 ? Math.min(radius / len, 0.5) : 0
    return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]
  }
  return ring.flatMap((p, i) => {
    const from = toward(p, ring[(i + ring.length - 1) % ring.length]!), to = toward(p, ring[(i + 1) % ring.length]!)
    return [from, [(from[0] + 2 * p[0] + to[0]) / 4, (from[1] + 2 * p[1] + to[1]) / 4] as Pos, to]
  })
}

export function shortestSide(rings: Pos[][]): number {
  let min = Infinity
  for (const r of rings) r.forEach((p, i) => { const q = r[(i + 1) % r.length]!; min = Math.min(min, Math.hypot(q[0] - p[0], q[1] - p[1])) })
  return Number.isFinite(min) ? min : 0
}

const close = (r: Pos[]): Pos[] => [...r, r[0]!]
const WORLD_RING: Pos[] = [[-60, 20], [100, 20], [100, 72], [-60, 72], [-60, 20]]

/** Everything except the given rings: outer rings become holes, holes inside them become patches of their own. */
export function veil(rings: Pos[][]): GeoJSON.Feature<GeoJSON.MultiPolygon> {
  const holes = rings.filter((r) => signedArea(r) > 0), islands = rings.filter((r) => signedArea(r) < 0)
  return { type: 'Feature', properties: {}, geometry: { type: 'MultiPolygon', coordinates: [[WORLD_RING, ...holes.map(close)], ...islands.map((r) => [close(r)])] } }
}

export function ringLines(rings: Pos[][]): GeoJSON.Feature<GeoJSON.MultiLineString> {
  return { type: 'Feature', properties: {}, geometry: { type: 'MultiLineString', coordinates: rings.map(close) } }
}
