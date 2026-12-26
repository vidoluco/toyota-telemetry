import { describe, expect, it } from 'vitest'
import {
  EMPTY_FORM, applyMarks, cameraPadding, clock, closestRoute, minutes, monthsLabel, numberDays, outline, planRequest, poiMarkFor, readingChips, soften, sourceHost, veil,
} from '../lib/explore'
import { exploreState, plan, planRoute, poi } from './exploreFixture'

const at = (id: string, s = exploreState()) => s.pois.find((p) => p.id === id)!

describe('wording', () => {
  it('writes durations, clock times and seasons', () => {
    expect([minutes(45), minutes(60), minutes(125)]).toEqual(['45 min', '1h', '2h 05m'])
    expect([clock(0), clock(127), clock(15 * 60 + 30)]).toEqual(['09:00', '11:05', '00:30'])
    expect(monthsLabel([5, 6, 7, 8])).toBe('May to Aug')
    expect(monthsLabel([1, 2, 11, 12])).toBe('Nov to Feb')
    expect(monthsLabel([3, 6, 7])).toBe('Mar, Jun to Jul')
    expect(monthsLabel([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12])).toBe('All year')
  })
  it('only links to web pages', () => {
    expect(sourceHost('https://www.example.org/a')).toBe('example.org')
    expect(sourceHost('javascript:alert(1)')).toBeNull()
  })
})

describe('marks', () => {
  it('ticks a place and moves every count with it', () => {
    const s = applyMarks(exploreState(), [{ key: 1, kind: 'poi', id: 'mill', seen: true }])
    expect(at('mill', s)).toMatchObject({ status: 'seen', marked: true })
    expect(s.coverage.pois_seen).toBe(2)
    expect(s.counties.features[0]!.properties.pois_seen).toBe(1)
  })
  it('ticks a county with its places, except the ones marked as not seen', () => {
    const s = applyMarks(exploreState(), [{ key: 1, kind: 'poi', id: 'tower', seen: false }, { key: 2, kind: 'county', code: 'north', seen: true }])
    expect(s.coverage.counties_stopped).toBe(2)
    expect([at('mill', s).status, at('tower', s).status]).toEqual(['seen', 'new'])
  })
  it('clears its own tick, and says no only when something else would keep the place seen', () => {
    expect(poiMarkFor(poi('x', 'X', 'n', { status: 'seen', marked: true }), false, false)).toBeNull()
    expect(poiMarkFor(poi('x', 'X', 'n', { status: 'seen', marked: true }), false, true)).toBe(false)
    expect(poiMarkFor(poi('x', 'X', 'n', { status: 'stopped' }), false, false)).toBe(false)
  })
})

describe('request', () => {
  const names = exploreState()
  const form = { ...EMPTY_FORM, text: 'Old castles near Northland with a clock' }
  const read = { categories: ['castle'], county: 'north', terms: ['Northland', 'clock'], days: 2 }

  it('shows a county once, not also as the word that named it', () => {
    expect(readingChips(read, [], form, names).map((c) => c.label)).toEqual(['Castles', 'Northland', '“clock”', '2 days'])
  })
  it('takes removed words out of the sentence', () => {
    expect(planRequest(form, read, ['term:clock'], [], names)).toEqual({ days: 2, text: 'Old castles near Northland with a' })
    expect(planRequest(form, read, ['county:north'], [], names).text).toBe('Old castles near with a clock')
  })
  it('sends what is left as explicit interests, and never the sentence that names the removed one alone', () => {
    const two = { ...read, categories: ['castle', 'spa'] }
    expect(planRequest(form, two, ['category:castle'], [], names)).toMatchObject({ categories: ['spa'], text: form.text })
    expect(planRequest(form, read, ['category:castle'], [], names)).toEqual({ days: 2, text: 'near Northland clock' })
    expect(planRequest({ ...form, text: 'castles, no churches' }, { ...read, county: null, terms: [] }, ['category:castle'], [], names).text).toBe('no churches')
  })
  it('lets a chosen length win over the sentence, and adds ticked interests to the read ones', () => {
    expect(planRequest({ ...form, days: 3, daysPicked: true, categories: ['spa'] }, read, [], ['mill'], names)).toMatchObject({ days: 3, categories: ['spa', 'castle'], avoid: ['mill'] })
    expect(planRequest(form, read, ['days'], [], names).days).toBe(1)
  })
})

describe('plan', () => {
  it('numbers the stops through the trip and pairs each with its drive', () => {
    const [d] = numberDays(plan().routes[0]!)
    expect(d!.stops.map((s) => [s.n, s.leg?.min])).toEqual([[1, 50], [2, 51]])
    expect(d!.home?.min).toBe(52)
  })
  it('stays on the alternative closest to the one being read', () => {
    const [mill, tower, baths] = exploreState().pois
    const next = [planRoute('x', 'X', [baths!]), planRoute('y', 'Y', [tower!, baths!])]
    expect(closestRoute(planRoute('a', 'A', [mill!, tower!]), next)?.id).toBe('y')
    expect(closestRoute(undefined, next)?.id).toBe('x')
  })
})

describe('map geometry', () => {
  it('keeps the frame clear of the sheet, and never asks for more padding than there is map', () => {
    expect(cameraPadding({ width: 393, height: 700, phone: true, sheet: 378, panel: 0, card: 0 }).bottom).toBeGreaterThan(378)
    const tiny = cameraPadding({ width: 320, height: 300, phone: true, sheet: 280, panel: 0, card: 0 })
    expect(tiny.top + tiny.bottom).toBeLessThanOrEqual(180)
  })
  it('merges neighbours into one outline and cuts it out of the veil', () => {
    const cell = (x: number, y: number): GeoJSON.Polygon => ({ type: 'Polygon', coordinates: [[[x, y], [x + 1, y], [x + 1, y + 1], [x, y + 1], [x, y]]] })
    expect(outline([cell(0, 0), cell(1, 0)])).toHaveLength(1)
    expect(outline([cell(0, 0), cell(1, 1)])).toHaveLength(1)
    expect(outline([cell(0, 0), cell(5, 5)])).toHaveLength(2)
    const ring = [0, 1, 2].flatMap((x) => [0, 1, 2].map((y) => [x, y] as const)).filter(([x, y]) => x !== 1 || y !== 1).map(([x, y]) => cell(x, y))
    const v = veil(outline(ring)).geometry.coordinates
    expect(v).toHaveLength(2) // the veil with one hole, and the undriven middle as a patch of its own
    expect(v[0]).toHaveLength(2)
  })
  it('rounds corners by a fixed radius, however long the side', () => {
    const xs = soften([[0, 0], [100, 0], [100, 1], [0, 1]], 0.5).map((p) => p[0])
    expect(Math.min(...xs.filter((x) => x > 50))).toBeGreaterThanOrEqual(99.5)
  })
})
