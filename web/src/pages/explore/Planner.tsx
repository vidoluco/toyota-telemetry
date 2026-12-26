import { useState } from 'react'
import type { ExploreState } from '../../api/types'
import type { PlanForm, ReadingChip } from '../../lib/explore'
import { MONTHS } from '../../lib/format'
import { Glyph, RemovableChip } from './ui'

const DAYS: [number, string][] = [[0.5, 'Half day'], [1, '1 day'], [2, 'Weekend'], [3, '3 days']]
const FIRST_INTERESTS = 9
/** Few places, but what a driver looks for first. */
const ALWAYS_SHOWN = ['view', 'curve', 'tent']

export function Planner({ state, form, onChange, onPlan, busy, onFocusText }: {
  state: ExploreState; form: PlanForm; onChange: (f: PlanForm) => void; onPlan: () => void; busy: boolean; onFocusText: () => void
}) {
  const [allInterests, setAllInterests] = useState(false)
  const [more, setMore] = useState(false)
  const set = (patch: Partial<PlanForm>) => onChange({ ...form, ...patch })
  const toggle = (id: string) => set({ categories: form.categories.includes(id) ? form.categories.filter((c) => c !== id) : [...form.categories, id] })
  const interests = [...state.categories].sort((a, b) => b.count - a.count)
  const shown = allInterests ? interests : interests.filter((c, i) => i < FIRST_INTERESTS || ALWAYS_SHOWN.includes(c.id) || form.categories.includes(c.id))
  const county = state.counties.features.find((f) => f.properties.code === form.county)?.properties
  const longer = form.daysPicked && form.days > 3

  return (
    <form className="grid gap-4" onSubmit={(e) => { e.preventDefault(); onPlan() }}>
      <div>
        <label htmlFor="explore-text" className="title block mb-2">What do you feel like doing?</label>
        <textarea id="explore-text" className="field-area" rows={2} value={form.text} enterKeyHint="go" autoComplete="off"
          placeholder="A castle and a good lunch, somewhere by the water, a bit strange…"
          onFocus={onFocusText} onChange={(e) => set({ text: e.target.value })}
          onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); e.currentTarget.blur(); onPlan() } }} />
      </div>

      {county && (
        <div className="flex items-center gap-2 flex-wrap">
          <span className="small">In</span>
          <RemovableChip label={`Stop limiting the trip to ${county.name}`} onRemove={() => set({ county: null })}>{county.name}</RemovableChip>
        </div>
      )}

      <fieldset>
        <legend className="eyebrow mb-1.5">Time you have</legend>
        <div className="flex flex-wrap gap-1.5">
          {DAYS.map(([d, label]) => <button key={d} type="button" className="btn" aria-pressed={form.days === d} onClick={() => set({ days: d, daysPicked: true })}>{label}</button>)}
          <button type="button" className="btn" aria-pressed={longer} onClick={() => set({ days: longer ? 3 : 4, daysPicked: true })}>More</button>
        </div>
        {longer && (
          <div className="flex flex-wrap gap-1.5 mt-1.5" role="group" aria-label="Number of days">
            {[4, 5, 6, 7].map((d) => <button key={d} type="button" className="btn" aria-pressed={form.days === d} onClick={() => set({ days: d, daysPicked: true })}>{d} days</button>)}
          </div>
        )}
      </fieldset>

      <fieldset>
        <legend className="eyebrow mb-1.5">Interests</legend>
        <div className="flex flex-wrap gap-1.5">
          {shown.map((c) => (
            <button key={c.id} type="button" className="btn" aria-pressed={form.categories.includes(c.id)} onClick={() => toggle(c.id)} title={`${c.count} places`}>
              <Glyph category={c.id} />{c.label}
            </button>
          ))}
          {interests.length > FIRST_INTERESTS && <button type="button" className="btn quiet" aria-expanded={allInterests} onClick={() => setAllInterests((v) => !v)}>{allInterests ? 'Fewer' : 'All interests'}</button>}
        </div>
      </fieldset>

      <div>
        <button type="button" className="btn quiet" aria-expanded={more} aria-controls="explore-more" onClick={() => setMore((v) => !v)}>{more ? 'Fewer options' : 'More options'}</button>
        {more && (
          <div id="explore-more" className="grid gap-3 mt-2">
            <label className="grid gap-1"><span className="small">Start from</span>
              <select className="field-select" value={form.start ?? state.start?.hub_id ?? ''} onChange={(e) => set({ start: e.target.value || null })}>
                {!state.start && !form.start && <option value="">Choose a town</option>}
                {[...state.hubs].sort((a, b) => a.name.localeCompare(b.name)).map((h) => <option key={h.id} value={h.id}>{h.name}{h.id === state.start?.hub_id ? ' (closest to home)' : ''}</option>)}
              </select>
            </label>
            <label className="grid gap-1"><span className="small">Month of the trip</span>
              <select className="field-select" value={form.month ?? new Date().getMonth() + 1} onChange={(e) => set({ month: Number(e.target.value) })}>
                {MONTHS.map((m, i) => <option key={m} value={i + 1}>{new Date(2026, i, 1).toLocaleDateString('en-GB', { month: 'long' })}</option>)}
              </select>
            </label>
            <label className="flex items-center gap-2.5 min-h-[44px] cursor-pointer">
              <input type="checkbox" className="tick" checked={form.includeSeen} onChange={(e) => set({ includeSeen: e.target.checked })} />
              <span>Include places I have already seen</span>
            </label>
          </div>
        )}
      </div>

      <button type="submit" className="btn primary" disabled={busy}>{busy ? 'Planning…' : 'Plan my trip'}</button>
    </form>
  )
}

/** What was read from the sentence, and what was turned down, both one tap away from being undone. */
export function Reading({ chips, avoided, busy, onDrop, onRestore }: {
  chips: ReadingChip[]; avoided: { id: string; name: string }[]; busy: boolean; onDrop: (key: string) => void; onRestore: (id: string) => void
}) {
  if (!chips.length && !avoided.length) return null
  return (
    <div className="grid gap-2">
      {chips.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Understood from your text">
          <span className="small mr-0.5">Understood</span>
          {chips.map((c) => <RemovableChip key={c.key} label={`Remove ${c.label}`} onRemove={() => { if (!busy) onDrop(c.key) }}>{c.kind === 'category' && <Glyph category={c.value} />}{c.label}</RemovableChip>)}
        </div>
      )}
      {avoided.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Left out of the trip">
          <span className="small mr-0.5">Left out</span>
          {avoided.map((p) => <button key={p.id} type="button" className="btn" aria-label={`Allow ${p.name} again`} onClick={() => { if (!busy) onRestore(p.id) }}><s className="opacity-80">{p.name}</s><span className="text-ev">Undo</span></button>)}
        </div>
      )}
    </div>
  )
}
