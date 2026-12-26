import type { ExploreState } from '../../api/types'

const GUESS = ''

/** Where the driver lives. Trips start there, and it is enough to use Explore before the first recorded trip. */
export function HomePicker({ state, onChange }: { state: ExploreState; onChange: (hubId: string | null) => void }) {
  const towns = state.home_choices ?? []
  if (!towns.length) return null
  const countries = [...new Set(towns.map((t) => t.country))]
  const chosen = state.start?.chosen ? state.start.hub_id : GUESS
  return (
    <label className="grid gap-1">
      <span className="eyebrow">Where you live</span>
      <select className="field-select" value={chosen} onChange={(e) => onChange(e.target.value || null)}>
        <option value={GUESS}>{state.start && !state.start.chosen ? `${state.start.name} (guessed from your trips)` : state.available ? 'Guess from my trips' : 'Choose your town'}</option>
        {countries.map((c) => (
          <optgroup key={c} label={c}>{towns.filter((t) => t.country === c).map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</optgroup>
        ))}
      </select>
    </label>
  )
}
