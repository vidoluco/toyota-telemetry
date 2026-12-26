import type { Camp, CountyProps, ExplorePoi, ExploreState } from '../../api/types'
import { COUNTY_STATUS, POI_STATUS, isSeen, minutes, monthsLabel, sourceHost } from '../../lib/explore'
import { Glyph } from './ui'

export function SeenSwitch({ poi, onMark }: { poi: ExplorePoi; onMark: (p: ExplorePoi, on: boolean) => void }) {
  const on = isSeen(poi.status)
  return <button type="button" className="btn" aria-pressed={on} aria-label={`Already seen: ${poi.name}`} onClick={() => onMark(poi, !on)}><Tick on={on} />Already seen</button>
}

function Tick({ on }: { on: boolean }) {
  return <span aria-hidden="true" className={`tickbox ${on ? 'is-on' : ''}`}>{on ? '✓' : ''}</span>
}

/** Where to put up a tent. The rules are the same everywhere in the guide, so they are said here once. */
export function Camps({ camps, title }: { camps: Camp[]; title: string }) {
  return (
    <section className="tip grid gap-1.5" aria-label={title}>
      <h4 className="font-semibold flex items-center gap-1.5"><Glyph category="tent" className="w-4 h-4" />{title}</h4>
      <ul className="grid gap-1">
        {camps.map((c) => (
          <li key={`${c.name}${c.lat}`} className="flex flex-wrap items-baseline gap-x-3">
            <a className="underline tapline" href={`https://www.google.com/maps/search/?api=1&query=${c.lat},${c.lon}`} target="_blank" rel="noreferrer" aria-label={`${c.name} on Google Maps`}>{c.name}</a>
            {c.website && sourceHost(c.website) && <a className="small underline tapline" href={c.website} target="_blank" rel="noreferrer" aria-label={`Website of ${c.name}`}>Website</a>}
            <span className="small num">{Math.max(1, Math.round(c.km))} km from {c.near}</span>
          </li>
        ))}
      </ul>
      <p className="small">Call before you go: the list comes from <a className="underline" href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a> and may be out of date. Bear country: keep food and rubbish shut in the car, never in the tent. In protected areas you can only camp where it is marked.</p>
    </section>
  )
}

/** The part of a place worth reading: shared by the card and the stops of a trip. */
export function PlaceStory({ poi }: { poi: ExplorePoi }) {
  const sources = poi.sources.map((url) => ({ url, host: sourceHost(url) })).filter((s) => s.host)
  return (
    <div className="grid gap-2.5">
      <p className="leading-relaxed">{poi.story}</p>
      {poi.tip && <p className="tip"><span className="font-semibold">Local tip.</span> {poi.tip}</p>}
      {poi.closure && <p className="notice">{poi.closure}</p>}
      {sources.length > 0 && (
        <p className="small flex flex-wrap items-center gap-x-3">Sources:
          {sources.map((s) => <a key={s.url} className="underline tapline" href={s.url} target="_blank" rel="noreferrer">{s.host}</a>)}
        </p>
      )}
    </div>
  )
}

export function PoiCard({ poi, state, onMark, onAgain, onCounty }: { poi: ExplorePoi; state: ExploreState; onMark: (p: ExplorePoi, on: boolean) => void; onAgain: (p: ExplorePoi, on: boolean) => void; onCounty: (code: string) => void }) {
  const county = state.counties.features.find((f) => f.properties.code === poi.county)?.properties.name ?? poi.county
  const label = (id: string) => state.categories.find((c) => c.id === id)?.label ?? id
  return (
    <div className="grid gap-3">
      <div>
        {poi.name_local && poi.name_local !== poi.name && <div className="text-dim" lang={state.country?.code.toLowerCase()}>{poi.name_local}</div>}
        <div className="small mt-1">{poi.town}, <button type="button" className="underline tapline" onClick={() => onCounty(poi.county)}>{county}</button> · {POI_STATUS[poi.status]}</div>
      </div>
      <div className="flex flex-wrap gap-1.5">{poi.categories.map((c) => <span key={c} className="chip inline-flex items-center gap-1"><Glyph category={c} className="w-3.5 h-3.5" />{label(c)}</span>)}</div>
      <PlaceStory poi={poi} />
      {!!poi.camps?.length && <Camps camps={poi.camps} title="With a tent, May to September" />}
      <dl className="grid grid-cols-2 gap-2">
        <div className="rounded-lg bg-white/5 px-2.5 py-1.5"><dt className="small">Good months</dt><dd className="font-semibold">{monthsLabel(poi.months)}</dd></div>
        <div className="rounded-lg bg-white/5 px-2.5 py-1.5"><dt className="small">Time to visit</dt><dd className="font-semibold">{minutes(poi.visit_min)}</dd></div>
      </dl>
      <div className="flex flex-wrap gap-1.5">
        <SeenSwitch poi={poi} onMark={onMark} />
        {isSeen(poi.status) && <button type="button" className="btn" aria-pressed={!!poi.again} onClick={() => onAgain(poi, !poi.again)}><Tick on={!!poi.again} />Go back</button>}
      </div>
      {isSeen(poi.status) && <p className="small">{poi.again ? 'It stays in the trip suggestions.' : 'Not suggested any more. Tick “Go back” to keep it in, for example to show it to somebody.'}</p>}
    </div>
  )
}

export function CountyCard({ county, state, onMark, onPoi, onPlan }: {
  county: CountyProps; state: ExploreState; onMark: (code: string, on: boolean) => void; onPoi: (id: string) => void; onPlan: (code: string) => void
}) {
  const places = state.pois.filter((p) => p.county === county.code).sort((a, b) => Number(isSeen(a.status)) - Number(isSeen(b.status)) || b.must - a.must || a.name.localeCompare(b.name))
  const fromTrips = county.status === 'stopped' && !county.marked
  return (
    <div className="grid gap-3">
      <p className="text-dim">{COUNTY_STATUS[county.status]}{county.explored_pct > 0 ? `, about ${Math.max(1, Math.round(county.explored_pct))}% of it driven` : ''}. {county.pois_seen} of {county.pois} places seen.</p>
      <div className="flex flex-wrap gap-1.5">
        <button type="button" className="btn on" onClick={() => onPlan(county.code)}>Plan a trip here</button>
        <button type="button" className="btn" aria-pressed={county.marked} onClick={() => onMark(county.code, !county.marked)}><Tick on={county.marked} />Already seen</button>
      </div>
      {!county.marked && <p className="small">{fromTrips ? 'One of your trips ended here. ' : ''}Tick it as already seen to tick all its places too.</p>}
      {places.length > 0 && (
        <ul className="grid gap-0.5 -mx-2">
          {places.map((p) => (
            <li key={p.id}>
              <button type="button" className="row-button" onClick={() => onPoi(p.id)}>
                <span className="grid place-items-center w-7 h-7 rounded-full shrink-0" style={isSeen(p.status) ? { background: 'var(--color-ev)', color: '#032018' } : { border: '1.5px solid var(--color-accel)', color: 'var(--color-accel)' }}><Glyph category={p.categories[0]} className="w-4 h-4" /></span>
                <span className="min-w-0 flex-1"><span className="block font-medium truncate">{p.name}</span><span className="small block truncate">{p.town} · {POI_STATUS[p.status]}</span></span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
