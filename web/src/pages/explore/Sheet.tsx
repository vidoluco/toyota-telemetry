import { useEffect, useRef, useState, type PointerEvent, type ReactNode } from 'react'

export type Snap = 'peek' | 'half' | 'full'
const ORDER: Snap[] = ['peek', 'half', 'full']

export function snapHeight(snap: Snap, room: number): number {
  return Math.round(snap === 'peek' ? Math.min(128, room) : snap === 'half' ? room * 0.54 : room - 12)
}

/** Phone panel: the map stays on top, this slides over its lower part. Drag the handle, tap it, or use the arrow keys. */
export function Sheet({ snap, onSnap, room, scrollKey, children }: { snap: Snap; onSnap: (s: Snap) => void; room: number; scrollKey: string; children: ReactNode }) {
  const [drag, setDrag] = useState<number | null>(null)
  const start = useRef<{ y: number; h: number; moved: boolean } | null>(null)
  const body = useRef<HTMLDivElement>(null)
  // New content starts at its top, whatever was scrolled before.
  useEffect(() => { if (body.current) body.current.scrollTop = 0 }, [scrollKey])

  const height = drag ?? snapHeight(snap, room)
  const down = (e: PointerEvent) => { start.current = { y: e.clientY, h: height, moved: false }; e.currentTarget.setPointerCapture?.(e.pointerId) }
  const move = (e: PointerEvent) => {
    const s = start.current; if (!s) return
    const by = s.y - e.clientY
    if (Math.abs(by) > 6) s.moved = true
    if (s.moved) setDrag(Math.max(snapHeight('peek', room), Math.min(snapHeight('full', room), s.h + by)))
  }
  const up = () => {
    const s = start.current; start.current = null
    if (!s?.moved || drag === null) { setDrag(null); return }
    // Follow the direction of the drag: a short pull is enough to reach the next stop.
    const lean = drag + Math.sign(drag - s.h) * room * 0.12
    onSnap(ORDER.reduce((a, b) => (Math.abs(snapHeight(b, room) - lean) < Math.abs(snapHeight(a, room) - lean) ? b : a)))
    setDrag(null)
    suppress.current = true
  }
  const suppress = useRef(false)
  const step = (by: number) => { const next = ORDER[ORDER.indexOf(snap) + by]; if (next) onSnap(next) }

  return (
    <div className="material sheet absolute inset-x-0 bottom-0 z-20 flex flex-col" style={{ height, transition: drag === null ? 'height 320ms cubic-bezier(.2,.8,.2,1)' : 'none' }}>
      <button type="button" className="sheet-handle" aria-label={snap === 'full' ? 'Shrink the panel' : 'Expand the panel'} aria-expanded={snap !== 'peek'}
        onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up}
        onClick={() => { if (suppress.current) { suppress.current = false; return } onSnap(snap === 'half' ? 'full' : 'half') }}
        onKeyDown={(e) => { if (e.key === 'ArrowUp') { e.preventDefault(); step(1) } else if (e.key === 'ArrowDown') { e.preventDefault(); step(-1) } }}>
        <span aria-hidden="true" />
      </button>
      <div ref={body} className="flex-1 min-h-0 overflow-y-auto overscroll-contain px-4 pb-6">{children}</div>
    </div>
  )
}
