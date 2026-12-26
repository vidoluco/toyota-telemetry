import { AnimatePresence, motion } from 'motion/react'
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import type { CountyStatus, ExplorePlan, ExplorePoi, ExploreState, PoiStatus, Understood } from '../api/types'
import {
  COUNTY_STATUS, EMPTY_FORM, POI_STATUS, boundsOf, cameraPadding, closestRoute, dayBounds, planRequest, plural, poiMarkFor, readingChips, ringsOf,
  type PlanForm,
} from '../lib/explore'
import { fmt } from '../lib/format'
import { getBasemap, palette, setBasemap, type Basemap } from '../map/basemap'
import { markerLook } from '../map/exploreIcons'
import { CountyCard, PoiCard } from './explore/Cards'
import { ExploreMap, type Focus } from './explore/ExploreMap'
import { HomePicker } from './explore/Home'
import { Planner, Reading } from './explore/Planner'
import { Sheet, snapHeight, type Snap } from './explore/Sheet'
import { Options, Trip } from './explore/Trip'
import { CloseButton, Glyph, reduced, spring, usePhone } from './explore/ui'
import { useExplore } from './explore/useExplore'

type Card = { kind: 'poi'; id: string } | { kind: 'county'; code: string }
type Avoided = { id: string; name: string }
/** Everything about the plan being read. Kept for the tab, because opening Google Maps on a phone often reloads this page. */
type Session = { form: PlanForm; reading: Understood | null; dropped: string[]; avoided: Avoided[]; plan: ExplorePlan | null; route: string | null }

const KEY = 'toyota_telemetry.explore'
const FRESH: Session = { form: EMPTY_FORM, reading: null, dropped: [], avoided: [], plan: null, route: null }

function restore(): Session {
  try {
    const s = JSON.parse(sessionStorage.getItem(KEY) ?? 'null') as Session | null
    return s?.form && Array.isArray(s.dropped) && Array.isArray(s.avoided) ? { ...FRESH, ...s, form: { ...EMPTY_FORM, ...s.form } } : FRESH
  } catch { return FRESH }
}

const PANEL = 392, CARD = 344

export function Explore() {
  const { state, error, reload, mark, markAgain, setHome, markError, clearMarkError } = useExplore()
  if (state?.available) return <Ready state={state} mark={mark} markAgain={markAgain} setHome={setHome} markError={markError} clearMarkError={clearMarkError} />
  if (state) {
    return (
      <Message title="No guide for this area yet">
        <p>Explore plans trips from a guide of places worth a detour. There is none for the area this car drives in, so there is nothing to suggest here yet.</p>
        {!!state.home_choices?.length && <p>Do you live somewhere on this list? Choose it and the trips start from there.</p>}
        <HomePicker state={state} onChange={(id) => void setHome(id)} />
        {markError && <p className="notice" role="alert">{markError}</p>}
        <Link to="/map" className="btn on">Open the trip map</Link>
      </Message>
    )
  }
  if (error) {
    return (
      <Message title="Explore could not load" alert>
        <p>{error}</p>
        <button type="button" className="btn on" onClick={reload}>Try again</button>
      </Message>
    )
  }
  return <div className="explore absolute inset-0 grid place-items-center" role="status"><div className="material rounded-xl px-4 py-2 small">Looking at where you have been…</div></div>
}

function Message({ title, alert, children }: { title: string; alert?: boolean; children: ReactNode }) {
  return (
    <div className="explore absolute inset-0 grid place-items-center p-5" role={alert ? 'alert' : undefined}>
      <div className="grid gap-4 justify-items-start max-w-[30rem] text-dim leading-relaxed"><h1 className="display text-ink">{title}</h1>{children}</div>
    </div>
  )
}

function Ready({ state, mark, markAgain, setHome, markError, clearMarkError }: { state: ExploreState } & Pick<ReturnType<typeof useExplore>, 'mark' | 'markAgain' | 'setHome' | 'markError' | 'clearMarkError'>) {
  const phone = usePhone()
  const root = useRef<HTMLDivElement>(null)
  const [room, setRoom] = useState(600)
  const [session, setSession] = useState<Session>(restore)
  const { form, reading, dropped, avoided, plan } = session
  const [day, setDay] = useState<number | null>(null)
  const [listing, setListing] = useState(() => !!plan)
  const [card, setCard] = useState<Card | null>(null)
  const [snap, setSnap] = useState<Snap>('half')
  const [busy, setBusy] = useState(false)
  const [planError, setPlanError] = useState<string | null>(null)
  const [basemap, setBasemapState] = useState<Basemap>(getBasemap)
  const [legend, setLegend] = useState(false)
  const run = useRef(0)
  const names = useRef(state)
  useEffect(() => { names.current = state }, [state])
  const [stamp, setStamp] = useState(0)

  useEffect(() => { try { sessionStorage.setItem(KEY, JSON.stringify(session)) } catch { /* private mode or full: the plan just is not kept */ } }, [session])
  useEffect(() => () => { run.current = -1 }, [])
  useLayoutEffect(() => {
    const el = root.current; if (!el) return
    const measure = () => setRoom(el.clientHeight || 600)
    measure()
    const o = new ResizeObserver(measure); o.observe(el)
    return () => o.disconnect()
  }, [])

  const route = listing ? plan?.routes.find((r) => r.id === session.route) ?? null : null
  const view: 'home' | 'options' | 'trip' = route ? 'trip' : listing && plan ? 'options' : 'home'
  const poi = card?.kind === 'poi' ? state.pois.find((p) => p.id === card.id) : undefined
  const county = card?.kind === 'county' ? state.counties.features.find((f) => f.properties.code === card.code) : undefined

  // ---- camera: the country first, then whatever is being read
  const country = useMemo(() => boundsOf(state.counties.features.flatMap((f) => ringsOf(f.geometry).flat())), [state.counties])
  const countryFocus = useMemo<Focus | null>(() => country && { key: 'country', bounds: country }, [country])
  const focus = useMemo<Focus | null>(() => {
    if (poi) return { key: `poi:${poi.id}`, bounds: [[poi.lon - 0.25, poi.lat - 0.16], [poi.lon + 0.25, poi.lat + 0.16]], maxZoom: 9.6 }
    if (county) { const b = boundsOf(ringsOf(county.geometry).flat()); return b && { key: `county:${county.properties.code}`, bounds: b } }
    if (route) { const b = dayBounds(day === null ? route.days : route.days.filter((d) => d.day === day)); return b && { key: `trip:${stamp}:${route.id}:${day}`, bounds: b } }
    if (view === 'options' && plan?.routes.length) { const b = dayBounds(plan.routes.flatMap((r) => r.days)); return b && { key: `options:${stamp}`, bounds: b } }
    return countryFocus
    // The plan object changes identity with every answer, which is exactly when the camera should move again.
  }, [poi?.id, county?.properties.code, route, day, view, plan, stamp, countryFocus]) // eslint-disable-line react-hooks/exhaustive-deps
  const padding = () => cameraPadding({ width: root.current?.clientWidth ?? 0, height: room, phone, sheet: snapHeight('half', room), panel: PANEL, card: card ? CARD : 0 })

  // ---- planning
  const plannedWith = useCallback(async (next: Session, keep: boolean) => {
    const mine = ++run.current
    setBusy(true); setPlanError(null)
    try {
      const ask = (reading: Understood | null) => planRequest(next.form, reading, next.dropped, next.avoided.map((a) => a.id), names.current)
      const request = ask(next.reading)
      let got = await api.planTrip(request)
      if (mine === run.current && !next.reading) {
        // A sentence can add to the form: "two days" when no time was chosen, or one more interest next to those
        // ticked. The first answer says what was read, and only then can both be asked for together.
        const full = ask(got.understood)
        if (JSON.stringify(full) !== JSON.stringify(request)) got = { ...(await api.planTrip(full)), understood: got.understood }
      }
      if (mine !== run.current) return
      setStamp(mine)
      const before = next.plan?.routes.find((r) => r.id === next.route)
      const stay = keep && before ? closestRoute(before, got.routes)?.id ?? null : null
      setSession((s) => ({ ...next, form: s.form, plan: got, reading: next.reading ?? got.understood, route: stay }))
      setListing(true); setCard(null); setDay((d) => (stay ? d : null)); setSnap('half')
    } catch (e) {
      if (mine === run.current) setPlanError((e as Error).message)
    }
    if (mine === run.current) setBusy(false)
  }, [])

  const search = () => {
    // A new question starts clean: what was dropped or left out belonged to the previous one.
    void plannedWith({ ...session, reading: null, dropped: [], avoided: [], route: null }, false)
  }
  const replan = (patch: Partial<Session>) => void plannedWith({ ...session, ...patch }, true)

  const markPoi = (p: ExplorePoi, on: boolean) => void mark({ kind: 'poi', id: p.id, seen: poiMarkFor(p, on, !!state.counties.features.find((f) => f.properties.code === p.county)?.properties.marked) })
  const markCounty = (code: string, on: boolean) => void mark({ kind: 'county', code, seen: on ? true : null })
  const open = (c: Card | null) => { setCard(c); if (c) setSnap('half') }
  const openRoute = (id: string | null) => { setSession((s) => ({ ...s, route: id })); setDay(null); setCard(null); setSnap('half') }
  const planHere = (code: string) => { setSession((s) => ({ ...s, form: { ...s.form, county: code } })); setCard(null); setListing(false); setSnap('half') }

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setCard(null) }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  // ---- panel content, the same pieces on a desk and on a phone
  const chips = readingChips(reading, dropped, form, state)
  const readingRow = <Reading chips={chips} avoided={avoided} busy={busy} onDrop={(key) => replan({ dropped: [...dropped, key] })} onRestore={(id) => replan({ avoided: avoided.filter((a) => a.id !== id) })} />
  const problem = planError && <p className="notice" role="alert">The trip could not be planned. {planError}</p>
  const title = view === 'trip' ? route!.title : view === 'options' ? (plan!.routes.length ? plural(plan!.routes.length, 'trip') + ' to choose from' : 'No trip fits yet') : ''

  const panel = view === 'home' ? (
    <div className="grid gap-5">
      <Progress state={state} />
      <HomePicker state={state} onChange={(id) => { setSession((s) => ({ ...s, form: { ...s.form, start: null } })); void setHome(id) }} />
      <Planner state={state} form={form} onChange={(f) => setSession((s) => ({ ...s, form: f }))} onPlan={search} busy={busy} onFocusText={() => { if (phone) setSnap('full') }} />
      {problem}
      {plan && <button type="button" className="btn quiet justify-self-start" onClick={() => setListing(true)}>Back to the last plan</button>}
      <CountyLookup state={state} onOpen={(code) => open({ kind: 'county', code })} />
    </div>
  ) : (
    <div className="grid gap-4">
      <PanelHeader title={title} back={view === 'trip' && plan!.routes.length > 1 ? 'All trips' : 'Change the question'} onBack={() => (view === 'trip' && plan!.routes.length > 1 ? openRoute(null) : setListing(false))} />
      {problem}
      {readingRow}
      {plan!.message && <p className="leading-relaxed">{plan!.message}</p>}
      {view === 'options' && <div className={`transition-opacity ${busy ? 'opacity-50' : ''}`} aria-busy={busy}><Options routes={plan!.routes} onOpen={openRoute} /></div>}
      {route && <Trip route={route} day={day} onDay={(d) => { setDay(d); setCard(null) }} live={(id) => state.pois.find((p) => p.id === id)} busy={busy}
        onShow={(id) => open({ kind: 'poi', id })} onAvoid={(p) => replan({ avoided: [...avoided, { id: p.id, name: p.name }] })} onMark={markPoi} />}
    </div>
  )
  const cardTitle = poi?.name ?? county?.properties.name ?? ''
  const cardBody = poi ? <PoiCard poi={poi} state={state} onMark={markPoi} onAgain={(p, on) => void markAgain(p.id, on)} onCounty={(code) => open({ kind: 'county', code })} />
    : county ? <CountyCard county={county.properties} state={state} onMark={markCounty} onPoi={(id) => open({ kind: 'poi', id })} onPlan={planHere} /> : null
  const cardKey = card ? (card.kind === 'poi' ? card.id : card.code) : ''

  return (
    <div ref={root} className="explore absolute inset-0 overflow-hidden" style={phone ? { '--sheet': `${snapHeight(snap === 'peek' ? 'peek' : 'half', room)}px` } as CSSProperties : undefined}>
      <h1 className="sr-only">Explore {state.country?.name}</h1>
      <ExploreMap state={state} basemap={basemap} options={view === 'options' ? plan!.routes : []} trip={route} day={day} interests={view === 'home' ? form.categories : []}
        poi={poi?.id ?? null} county={county?.properties.code ?? null} focus={focus} padding={padding}
        onPoi={(id) => open({ kind: 'poi', id })} onCounty={(code) => open({ kind: 'county', code })} onRoute={openRoute} />
      <p className="sr-only" role="status">{busy ? 'Planning' : view === 'home' ? '' : title}</p>

      <div className="absolute z-10 top-2 left-2 md:top-4 md:left-[424px] flex flex-col items-start gap-2 pointer-events-none max-w-[calc(100%-4rem)]">
        <div className="material rounded-xl p-1.5 flex gap-1.5 pointer-events-auto">
          {(['light', 'dark'] as const).map((b) => <button key={b} type="button" className="btn" aria-pressed={basemap === b} onClick={() => { setBasemap(b); setBasemapState(b) }}>{b === 'light' ? 'Light' : 'Dark'}</button>)}
          <button type="button" className="btn" aria-pressed={legend} aria-expanded={legend} onClick={() => setLegend((v) => !v)}>Legend</button>
        </div>
        {(legend || !phone) && <Legend basemap={basemap} compact={!legend} />}
      </div>

      {phone ? (
        <Sheet snap={snap} onSnap={setSnap} room={room} scrollKey={`${view}:${cardKey}:${route?.id ?? ''}`}>
          {cardBody ? <section aria-label={cardTitle}><CardHeader title={cardTitle} onClose={() => setCard(null)} />{cardBody}</section> : panel}
        </Sheet>
      ) : (
        <>
          <section aria-label="Trip planner" className="material rounded-2xl absolute z-10 left-4 top-4 bottom-4 overflow-y-auto overscroll-contain p-5" style={{ width: PANEL }}>{panel}</section>
          <AnimatePresence mode="popLayout">
            {cardBody && (
              <motion.section key={cardKey} aria-label={cardTitle} className="material rounded-2xl absolute z-10 right-4 bottom-10 max-h-[calc(100%-10.5rem)] overflow-y-auto overscroll-contain p-5" style={{ width: CARD }}
                initial={reduced ? false : { opacity: 0, x: 16 }} animate={{ opacity: 1, x: 0 }} exit={reduced ? undefined : { opacity: 0, x: 16 }} transition={spring}>
                <CardHeader title={cardTitle} onClose={() => setCard(null)} />{cardBody}
              </motion.section>
            )}
          </AnimatePresence>
        </>
      )}

      {markError && (
        <div role="alert" className="material rounded-xl absolute z-30 top-2 inset-x-2 md:inset-x-auto md:left-1/2 md:-translate-x-1/2 md:top-4 md:max-w-[28rem] p-3 flex items-center gap-3">
          <span className="flex-1">{markError}</span><CloseButton label="Dismiss" onClick={clearMarkError} />
        </div>
      )}
    </div>
  )
}

/** Moves the reading position to the new content for keyboard and screen reader users. */
function useHeadingFocus(title: string) {
  const ref = useRef<HTMLHeadingElement>(null)
  useEffect(() => { ref.current?.focus({ preventScroll: true }) }, [title])
  return ref
}

function PanelHeader({ title, back, onBack }: { title: string; back: string; onBack: () => void }) {
  const ref = useHeadingFocus(title)
  return (
    <header className="grid gap-2 justify-items-start">
      <button type="button" className="btn quiet -ml-2" onClick={onBack}><span aria-hidden="true">←</span>{back}</button>
      <h2 ref={ref} tabIndex={-1} className="display !text-[1.7rem] outline-none">{title}</h2>
    </header>
  )
}

function CardHeader({ title, onClose }: { title: string; onClose: () => void }) {
  const ref = useHeadingFocus(title)
  return <header className="flex items-start justify-between gap-3 mb-1"><h2 ref={ref} tabIndex={-1} className="title outline-none pt-1.5">{title}</h2><CloseButton label={`Close ${title}`} onClick={onClose} /></header>
}

/** One segment per county, like the bar of a fuel gauge: it fills up as the country gets visited. */
function Progress({ state }: { state: ExploreState }) {
  const c = state.coverage
  const order: CountyStatus[] = ['stopped', 'crossed', 'new']
  const cells = order.flatMap((s) => state.counties.features.filter((f) => f.properties.status === s).map((f) => f.properties))
  return (
    <section aria-label="Progress">
      <div className="flex items-baseline justify-between gap-3">
        <div><span className="num-lg">{c.counties_stopped}</span> <span className="small">of {c.counties_total} counties visited</span></div>
        <div className="small"><span className="num text-ink">{fmt.int(c.pois_seen)}</span> of {fmt.int(c.pois_total)} places seen</div>
      </div>
      <div className="gauge mt-2.5" aria-hidden="true">{cells.map((x) => <span key={x.code} className={`is-${x.status}`} title={`${x.name}: ${COUNTY_STATUS[x.status]}`} />)}</div>
      <p className="small mt-2">
        {c.counties_crossed > 0 && `${plural(c.counties_crossed, 'more county', 'more counties')} only driven through. `}
        {state.history_since && `Your trips are recorded since ${new Date(`${state.history_since}T12:00:00`).toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' })}. Went somewhere before that? Open the county or the place and tick it as already seen.`}
      </p>
    </section>
  )
}

/** The way into a county without the map, for a keyboard, a screen reader or an impatient thumb. */
function CountyLookup({ state, onOpen }: { state: ExploreState; onOpen: (code: string) => void }) {
  const list = useMemo(() => state.counties.features.map((f) => f.properties).sort((a, b) => a.name.localeCompare(b.name)), [state.counties])
  return (
    <label className="grid gap-1 border-t border-line pt-4"><span className="small">Look up a county and its places</span>
      <select className="field-select" value="" onChange={(e) => { if (e.target.value) onOpen(e.target.value) }}>
        <option value="">Choose a county</option>
        {list.map((c) => <option key={c.code} value={c.code}>{c.name} ({c.pois_seen} of {c.pois} seen)</option>)}
      </select>
    </label>
  )
}

function Legend({ basemap, compact }: { basemap: Basemap; compact: boolean }) {
  const c = palette(basemap), light = basemap === 'light'
  const land: [string, string][] = light
    ? [['#f4f5f4', 'Driven'], ['#c3c8cc', 'Visited or crossed county'], ['#7f8893', 'Not visited yet']]
    : [['#263140', 'Driven'], ['#151c26', 'Visited or crossed county'], ['#090d12', 'Not visited yet']]
  const pins = (['new', 'passed', 'stopped', 'seen'] as PoiStatus[]).map((s) => ({ s, look: markerLook(s, c, light) }))
  return (
    <div className="material rounded-xl px-3 py-2 flex flex-wrap gap-x-4 gap-y-1.5 pointer-events-auto" aria-label="Legend" role="group">
      {pins.map(({ s, look }) => (
        <span key={s} className="small inline-flex items-center gap-1.5">
          <span className="grid place-items-center w-[18px] h-[18px] rounded-full" style={{ background: look.fill, border: `2px solid ${look.edge}`, color: look.glyph }}>{look.badge ? <span className="text-[10px] leading-none font-bold" aria-hidden="true">✓</span> : <Glyph category="castle" className="w-2.5 h-2.5" />}</span>{POI_STATUS[s]}
        </span>
      ))}
      {!compact && land.map(([bg, label], i) => (
        <span key={label} className="small inline-flex items-center gap-1.5"><span className="w-[18px] h-3 rounded-sm" style={{ background: bg, border: `1.5px solid ${i === 0 ? c.ev : 'rgb(255 255 255 / .35)'}` }} />{label}</span>
      ))}
    </div>
  )
}
