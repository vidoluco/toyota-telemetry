import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../../api/client'
import type { ExploreState } from '../../api/types'
import { applyMarks, mergeCounty, mergePoi, type Mark } from '../../lib/explore'

type NewMark = { kind: 'poi'; id: string; seen: boolean | null } | { kind: 'county'; code: string; seen: true | null }

function looksRight(d: ExploreState): boolean {
  return typeof d?.available === 'boolean' && (!d.available || (Array.isArray(d.pois) && Array.isArray(d.counties?.features) && !!d.coverage))
}

/** The Explore state plus the ticks on their way to the server. Ticks are laid over the last known answer, so
 *  one that fails simply drops out and the others stay. */
export function useExplore() {
  const [base, setBase] = useState<ExploreState | null>(null)
  const [pending, setPending] = useState<Mark[]>([])
  const [error, setError] = useState<string | null>(null)
  const [markError, setMarkError] = useState<string | null>(null)
  // Any newer load or tick makes an answer that is still travelling out of date.
  const version = useRef(0)
  const waiting = useRef(0)
  const alive = useRef(true)
  useEffect(() => { alive.current = true; return () => { alive.current = false } }, [])

  const load = useCallback(async (quiet = false) => {
    const mine = ++version.current
    if (!quiet) setError(null)
    try {
      const d = await api.explore()
      if (!alive.current || mine !== version.current) return
      if (!looksRight(d)) throw new Error('The server answered with something this page cannot read. It is probably a different version: update it and restart it.')
      setBase(d)
    } catch (e) {
      // A quiet refresh that fails changes nothing: the page already shows the accepted tick.
      if (alive.current && mine === version.current && !quiet) setError((e as Error).message)
    }
  }, [])
  useEffect(() => { void load() }, [load])

  const mark = useCallback(async (m: NewMark): Promise<void> => {
    const key = ++version.current
    waiting.current++
    setMarkError(null)
    setPending((p) => [...p, { ...m, key }])
    try {
      if (m.kind === 'poi') {
        const poi = await api.markPoi(m.id, m.seen)
        if (alive.current) setBase((b) => b && mergePoi(b, poi))
      } else {
        const c = await api.markCounty(m.code, m.seen)
        if (alive.current) setBase((b) => b && mergeCounty(b, c))
      }
    } catch (e) {
      if (alive.current) setMarkError(`That was not saved, so it is back as it was. ${(e as Error).message}`)
    }
    waiting.current--
    if (!alive.current) return
    setPending((p) => p.filter((x) => x.key !== key))
    // Only the server knows what clearing a mark falls back to, and what a county takes with it.
    if (waiting.current === 0) void load(true)
  }, [load])

  /** Seen, but worth going back to. */
  const markAgain = useCallback(async (id: string, again: boolean): Promise<void> => {
    setMarkError(null)
    try {
      const poi = await api.markAgain(id, again)
      if (alive.current) setBase((b) => b && mergePoi(b, poi))
    } catch (e) {
      if (alive.current) setMarkError(`That was not saved. ${(e as Error).message}`)
    }
  }, [])

  /** The town the driver lives in decides the guide and where trips start, so the whole page comes back with the answer. */
  const setHome = useCallback(async (hubId: string | null): Promise<void> => {
    const mine = ++version.current
    setMarkError(null)
    try {
      const d = await api.setExploreHome(hubId)
      if (alive.current && mine === version.current && looksRight(d)) setBase(d)
    } catch (e) {
      if (alive.current) setMarkError(`Your town was not saved. ${(e as Error).message}`)
    }
  }, [])

  const state = useMemo(() => (base?.available ? applyMarks(base, pending) : base), [base, pending])
  return { state, error, reload: () => load(), mark, markAgain, setHome, markError, clearMarkError: () => setMarkError(null) }
}
