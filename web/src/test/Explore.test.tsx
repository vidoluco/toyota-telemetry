import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import type { ExploreState } from '../api/types'
import { clearApiCache } from '../lib/useApi'
import { exploreState, plan, planRoute } from './exploreFixture'

// The real API client runs here, only the network is replaced: that is where a page of HTML would arrive.
type Reply = Response | Promise<Response>
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })
const html = () => new Response('<!doctype html><html></html>', { status: 200, headers: { 'content-type': 'text/html' } })
let server: ExploreState
let routes: Record<string, (body: unknown) => Reply>
let calls: { key: string; body: any }[]

beforeEach(() => {
  server = exploreState()
  calls = []
  routes = { 'GET /api/explore': () => json(server), 'POST /api/explore/plan': () => json(plan()) }
  vi.stubGlobal('fetch', (url: string, init?: RequestInit) => {
    const key = `${init?.method ?? 'GET'} ${url}`
    const body = init?.body ? JSON.parse(String(init.body)) : undefined
    calls.push({ key, body })
    return Promise.resolve(routes[key]?.(body) ?? html())
  })
})
afterEach(() => { cleanup(); clearApiCache(); sessionStorage.clear(); vi.unstubAllGlobals() })

const show = () => render(<MemoryRouter initialEntries={['/explore']}><App /></MemoryRouter>)
const planned = () => calls.filter((c) => c.key.startsWith('POST')).map((c) => c.body)
const openCounty = async (code: string) => fireEvent.change(await screen.findByLabelText('Look up a county and its places'), { target: { value: code } })
async function openTrip() {
  show()
  fireEvent.change(await screen.findByLabelText('What do you feel like doing?'), { target: { value: 'castles in Northland with a clock' } })
  fireEvent.click(screen.getByRole('button', { name: 'Plan my trip' }))
  fireEvent.click(await screen.findByRole('button', { name: /The clock road/ }))
}

describe('explore: the page', () => {
  it('says where a tent can go for the night', async () => {
    await openTrip()
    const camps = await screen.findByRole('region', { name: 'Sleeping in a tent' })
    expect(within(camps).getByRole('link', { name: 'Pine Camp on Google Maps' })).toHaveAttribute('href', expect.stringContaining('query=45.21,21.4'))
    expect(camps).toHaveTextContent('4 km from Southton')
    expect(camps).toHaveTextContent('never in the tent')
  })
  it('shows the forecast of the day and who made it', async () => {
    await openTrip()
    expect(await screen.findByText('Sat 2 Jan: rain, 1 to 6°, 70% chance')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Open-Meteo' })).toHaveAttribute('href', 'https://open-meteo.com/')
  })
  it('says what the fuel should cost before leaving', async () => {
    await openTrip()
    expect(await screen.findByText(/about 49 RON of fuel/)).toBeInTheDocument()
    expect(screen.getByText(/5\.4 l at your average of 4\.5 l\/100km, with a placeholder price/)).toBeInTheDocument()
  })
  it('asks for a town when there is no guide yet, and starts from the one chosen', async () => {
    const towns = [{ id: 'hub-north', name: 'Northton', country: 'Testland' }]
    const ready = { ...exploreState(), home_choices: towns, start: { hub_id: 'hub-north', name: 'Northton', chosen: true } }
    server = { ...exploreState(), available: false, country: null, start: null, home_choices: towns }
    routes['PUT /api/explore/home'] = () => json(ready)
    show()
    fireEvent.change(await screen.findByLabelText('Where you live'), { target: { value: 'hub-north' } })
    expect(await screen.findByRole('region', { name: 'Progress' })).toBeInTheDocument()
    expect(calls.find((c) => c.key === 'PUT /api/explore/home')?.body).toEqual({ hub_id: 'hub-north' })
    expect(screen.getByLabelText('Where you live')).toHaveValue('hub-north')
  })
  it('has its tab after the map, no date range, and says how much is left', async () => {
    show()
    const progress = await screen.findByRole('region', { name: 'Progress' })
    expect(progress).toHaveTextContent('1 of 3 counties visited')
    expect(progress).toHaveTextContent('1 of 3 places seen')
    expect(progress).toHaveTextContent('recorded since 10 May 2026')
    const tabs = within(screen.getByRole('navigation')).getAllByRole('link').map((a) => a.textContent)
    expect(tabs.slice(1, 3)).toEqual(['Map', 'Explore'])
    expect(screen.queryByRole('button', { name: '30d' })).not.toBeInTheDocument()
  })
  it('says calmly that there is no guide for the area', async () => {
    server = { ...exploreState(), available: false, country: null, hubs: [], pois: [], counties: { type: 'FeatureCollection', features: [] } }
    show()
    expect(await screen.findByText('No guide for this area yet')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Plan my trip' })).not.toBeInTheDocument()
  })
  it('shows an error, not a crash, when an older server answers with HTML, and can try again', async () => {
    routes['GET /api/explore'] = html
    show()
    expect(await screen.findByRole('alert')).toHaveTextContent('does not know /explore')
    routes['GET /api/explore'] = () => json(server)
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('button', { name: 'Plan my trip' })).toBeInTheDocument()
  })
})

describe('explore: planning', () => {
  it('lists the alternatives and opens one with stops, drives, stories and links', async () => {
    await openTrip()
    expect(screen.getByText('The story of Clockmaker Mill.')).toBeInTheDocument()
    expect(screen.getByText('Road closed November to June')).toBeInTheDocument()
    expect(screen.getByText('One road is steep.')).toBeInTheDocument()
    expect(screen.getByText('09:50')).toBeInTheDocument()
    expect(screen.getByText('51 min · 40 km')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Open in Google Maps/ })).toHaveAttribute('href', expect.stringContaining('google.com/maps/dir'))
    const sources = screen.getAllByRole('link', { name: 'example.org' })
    expect(sources[0]).toHaveAttribute('rel', 'noreferrer')
    expect(document.querySelector('a[href^="javascript"]')).toBeNull()
  })
  it('replans without a refused stop, stays on the trip, and can take it back', async () => {
    await openTrip()
    const tower = exploreState().pois[1]!
    routes['POST /api/explore/plan'] = () => json({ ...plan(), routes: [planRoute('c', 'Elsewhere', []), planRoute('d', 'Tower again', [tower])] })
    fireEvent.click(screen.getByRole('button', { name: /Not this one: replace Clockmaker Mill/ }))
    expect(await screen.findByRole('heading', { name: 'Tower again' })).toBeInTheDocument()
    expect(planned().at(-1)).toMatchObject({ avoid: ['mill'] })
    fireEvent.click(screen.getByRole('button', { name: 'Allow Clockmaker Mill again' }))
    await waitFor(() => expect(planned().at(-1)).not.toHaveProperty('avoid'))
  })
  it('asks again without a chip that was removed', async () => {
    await openTrip()
    fireEvent.click(screen.getByRole('button', { name: 'Remove “clock”' }))
    await waitFor(() => expect(planned().at(-1).text).toBe('castles in Northland with a'))
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Remove “clock”' })).not.toBeInTheDocument())
  })
  it('asks a second time when the sentence says how long', async () => {
    routes['POST /api/explore/plan'] = () => json({ ...plan(), understood: { ...plan().understood, days: 2 } })
    await openTrip()
    expect(planned().map((b) => b.days)).toEqual([1, 2])
  })
  it('shows the message of the server when nothing fits, and its reason when it refuses', async () => {
    routes['POST /api/explore/plan'] = () => json({ ...plan(), routes: [], message: 'Try one more day.' })
    show()
    fireEvent.click(await screen.findByRole('button', { name: 'Plan my trip' }))
    expect(await screen.findByText('Try one more day.')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Change the question/ }))
    routes['POST /api/explore/plan'] = () => json({ detail: 'unknown start' }, 404)
    fireEvent.click(screen.getByRole('button', { name: 'Plan my trip' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('unknown start')
  })
})

describe('explore: already seen', () => {
  const seen = (name: string) => screen.getByRole('button', { name: `Already seen: ${name}` })

  it('ticks at once, then keeps what the server says', async () => {
    let answer!: (r: Response) => void
    routes['PUT /api/explore/pois/mill'] = () => new Promise((r) => { answer = r })
    show()
    await openCounty('north')
    fireEvent.click(screen.getByRole('button', { name: /Clockmaker Mill/ }))
    fireEvent.click(seen('Clockmaker Mill'))
    expect(seen('Clockmaker Mill')).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('region', { name: 'Progress' })).toHaveTextContent('2 of 3 places seen')
    server.pois[0] = { ...server.pois[0]!, status: 'seen', marked: true }
    server.coverage.pois_seen = 2
    await act(async () => answer(json(server.pois[0])))
    await waitFor(() => expect(calls.filter((c) => c.key === 'GET /api/explore')).toHaveLength(2))
    expect(seen('Clockmaker Mill')).toHaveAttribute('aria-pressed', 'true')
  })
  it('puts back only the tick that failed when two are on their way', async () => {
    let failMill!: (r: Response) => void
    routes['PUT /api/explore/pois/mill'] = () => new Promise((r) => { failMill = r })
    routes['PUT /api/explore/pois/tower'] = () => { server.pois[1] = { ...server.pois[1]!, status: 'seen', marked: true }; server.coverage.pois_seen = 2; return json(server.pois[1]) }
    await openTrip()
    fireEvent.click(seen('Clockmaker Mill'))
    fireEvent.click(seen('Crooked Tower'))
    await act(async () => failMill(json({ detail: 'disk full' }, 500)))
    expect(await screen.findByRole('alert')).toHaveTextContent('disk full')
    expect(seen('Clockmaker Mill')).toHaveAttribute('aria-pressed', 'false')
    expect(seen('Crooked Tower')).toHaveAttribute('aria-pressed', 'true')
  })
  it('keeps a seen place in the suggestions when asked to go back', async () => {
    routes['PUT /api/explore/pois/baths/again'] = () => json({ ...server.pois[2]!, again: true })
    show()
    await openCounty('south')
    fireEvent.click(screen.getByRole('button', { name: /Salt Baths/ }))
    fireEvent.click(screen.getByRole('button', { name: 'Go back' }))
    expect(await screen.findByText('It stays in the trip suggestions.')).toBeInTheDocument()
    expect(calls.at(-1)).toEqual({ key: 'PUT /api/explore/pois/baths/again', body: { again: true } })
  })
  it('ticks a whole county', async () => {
    routes['PUT /api/explore/counties/north'] = () => new Promise(() => {})
    show()
    await openCounty('north')
    fireEvent.click(screen.getByRole('button', { name: 'Already seen' }))
    expect(screen.getByRole('region', { name: 'Progress' })).toHaveTextContent('2 of 3 counties visited')
    expect(calls.at(-1)).toEqual({ key: 'PUT /api/explore/counties/north', body: { seen: true } })
  })
})
