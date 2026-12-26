import type { ExplorePoi, PlanRoute } from '../../api/types'
import { DEPART_MIN, clock, minutes, numberDays, plural, stopsOf, weatherLine, type NumberedDay, type NumberedStop } from '../../lib/explore'
import { fmt } from '../../lib/format'
import { Camps, PlaceStory, SeenSwitch } from './Cards'
import { Glyph } from './ui'

const facts = (r: PlanRoute) => [plural(r.days.length, 'day'), `${fmt.int(r.total_km)} km`, `${minutes(r.total_drive_min)} driving`, plural(stopsOf(r).length, 'stop'), ...(r.fuel ? [`about ${fmt.int(r.fuel.cost)} ${r.fuel.currency} of fuel`] : [])]

function NewCounties({ names }: { names: string[] }) {
  if (!names.length) return null
  return <div className="small mt-1.5" style={{ color: 'var(--color-accel)' }}>New for you: {names.join(', ')}</div>
}

export function Options({ routes, onOpen }: { routes: PlanRoute[]; onOpen: (id: string) => void }) {
  return (
    <ul className="grid gap-2">
      {routes.map((r) => (
        <li key={r.id}>
          <button type="button" className="option" onClick={() => onOpen(r.id)}>
            <span className="title block">{r.title}</span>
            <span className="block mt-1 text-dim">{r.why}</span>
            <span className="block small num mt-2 !text-ink">{facts(r).join(' · ')}</span>
            <NewCounties names={r.new_counties} />
            {r.days.map((d) => d.weather && <span key={d.day} className="small block mt-1">{weatherLine(d.weather)}</span>)}
          </button>
        </li>
      ))}
    </ul>
  )
}

export function Trip({ route, day, onDay, live, onShow, onAvoid, onMark, busy }: {
  route: PlanRoute; day: number | null; onDay: (d: number | null) => void; live: (id: string) => ExplorePoi | undefined
  onShow: (id: string) => void; onAvoid: (p: ExplorePoi) => void; onMark: (p: ExplorePoi, on: boolean) => void; busy: boolean
}) {
  const days = numberDays(route)
  const shown = days.filter((d) => day === null || d.day === day)
  return (
    <div className={`grid gap-4 transition-opacity ${busy ? 'opacity-50' : ''}`} aria-busy={busy}>
      <div>
        <p className="text-dim">{route.why}</p>
        <p className="small num mt-2 !text-ink">{facts(route).join(' · ')}</p>
        <NewCounties names={route.new_counties} />
      </div>
      {route.warnings.map((w) => <p key={w} className="notice">{w}</p>)}
      {days.length > 1 && (
        <div className="flex flex-wrap gap-1.5" role="group" aria-label="Days to show">
          <button type="button" className="btn" aria-pressed={day === null} onClick={() => onDay(null)}>Whole trip</button>
          {days.map((d) => <button key={d.day} type="button" className="btn" aria-pressed={day === d.day} onClick={() => onDay(d.day)}>Day {d.day}</button>)}
        </div>
      )}
      {shown.map((d) => <Day key={d.day} day={d} many={days.length > 1} live={live} onShow={onShow} onAvoid={onAvoid} onMark={onMark} busy={busy} />)}
      <p className="small">Times assume you leave at {clock(0, DEPART_MIN)} each day. Drives are estimates without traffic.
        {route.fuel && ` Fuel is ${fmt.n1(route.fuel.litres)} l at your average of ${fmt.n1(route.fuel.l_per_100km)} l/100km${route.fuel.price_known ? '' : ', with a placeholder price: set yours at the top of the page'}.`}
        {days.some((d) => d.weather) && <> The forecast is for a start next Saturday, by <a className="underline" href="https://open-meteo.com/" target="_blank" rel="noreferrer">Open-Meteo</a>, and changes until the day before. Trips in rain or snow are listed last.</>}
      </p>
    </div>
  )
}

function Day({ day, many, live, onShow, onAvoid, onMark, busy }: {
  day: NumberedDay; many: boolean; live: (id: string) => ExplorePoi | undefined
  onShow: (id: string) => void; onAvoid: (p: ExplorePoi) => void; onMark: (p: ExplorePoi, on: boolean) => void; busy: boolean
}) {
  return (
    <section aria-label={`Day ${day.day}`}>
      <h3 className="font-semibold text-[1.05rem]">{many ? `Day ${day.day}: ` : ''}{day.from.name}{day.to.id === day.from.id ? ' and back' : ` to ${day.to.name}`}</h3>
      <div className="small num">{fmt.int(day.km)} km · {minutes(day.drive_min)} driving · {minutes(day.visit_min)} visiting</div>
      {day.weather && <div className="small mt-1" style={day.weather.wet ? { color: 'var(--color-accel)' } : undefined}>{weatherLine(day.weather)}</div>}
      <a className="btn on mt-2" href={day.gmaps_url} target="_blank" rel="noreferrer" aria-label={`Open in Google Maps, day ${day.day}`}>Open in Google Maps</a>
      <ol className="line mt-4">
        <li className="line-end"><span className="pin hub" aria-hidden="true" /><span>Leave {day.from.name}</span><span className="num small ml-auto">{clock(0)}</span></li>
        {day.stops.map((s) => <Stop key={s.poi.id} stop={s} poi={live(s.poi.id) ?? s.poi} onShow={onShow} onAvoid={onAvoid} onMark={onMark} busy={busy} />)}
        {day.home && <li className="hop">{minutes(day.home.min)} · {fmt.int(day.home.km)} km</li>}
        <li className="line-end"><span className="pin hub" aria-hidden="true" /><span>{day.overnight ? `Sleep in ${day.overnight}` : `Back in ${day.to.name}`}</span></li>
      </ol>
      {!!day.camps?.length && <Camps camps={day.camps} title="Sleeping in a tent" />}
    </section>
  )
}

function Stop({ stop, poi, onShow, onAvoid, onMark, busy }: { stop: NumberedStop; poi: ExplorePoi; onShow: (id: string) => void; onAvoid: (p: ExplorePoi) => void; onMark: (p: ExplorePoi, on: boolean) => void; busy: boolean }) {
  return (
    <>
      {stop.leg && <li className="hop">{minutes(stop.leg.min)} · {fmt.int(stop.leg.km)} km</li>}
      <li className="stop">
        <span className="pin num" aria-hidden="true">{stop.n}</span>
        <div className="flex items-baseline justify-between gap-3">
          <h4 className="font-semibold text-[1.02rem] min-w-0"><button type="button" className="text-left hover:underline tapline" onClick={() => onShow(poi.id)} aria-label={`Stop ${stop.n}: ${poi.name}. Show on the map`}>{poi.name}</button></h4>
          <span className="num small shrink-0">{clock(stop.arrive_after_min)}</span>
        </div>
        <div className="small flex items-center gap-1.5 mb-2"><Glyph category={poi.categories[0]} className="w-3.5 h-3.5" />{poi.town} · stay about {minutes(poi.visit_min)}</div>
        <PlaceStory poi={poi} />
        <div className="flex flex-wrap gap-1.5 mt-3">
          <button type="button" className="btn" disabled={busy} onClick={() => onAvoid(poi)} aria-label={`Not this one: replace ${poi.name}`}>Not this one</button>
          <SeenSwitch poi={poi} onMark={onMark} />
        </div>
      </li>
    </>
  )
}
