import { useEffect, useState, type ReactNode } from 'react'
import { glyphOf } from '../../map/exploreIcons'

export const reduced = typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
export const spring = { type: 'spring', bounce: 0, duration: 0.35 } as const

const PHONE = '(max-width: 767px)'
/** True below Tailwind's md breakpoint, where the side panels become a bottom sheet. */
export function usePhone(): boolean {
  const [phone, setPhone] = useState(() => window.matchMedia(PHONE).matches)
  useEffect(() => {
    const q = window.matchMedia(PHONE)
    const on = () => setPhone(q.matches)
    q.addEventListener('change', on)
    return () => q.removeEventListener('change', on)
  }, [])
  return phone
}

export function Glyph({ category, className = 'w-4 h-4' }: { category: string | undefined; className?: string }) {
  return <svg viewBox="0 0 24 24" className={`shrink-0 ${className}`} fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={glyphOf(category)} /></svg>
}

export function CloseButton({ label, onClick }: { label: string; onClick: () => void }) {
  return <button type="button" className="btn square" aria-label={label} onClick={onClick}><span aria-hidden="true">✕</span></button>
}

/** A chosen thing that can be taken away again. */
export function RemovableChip({ children, label, onRemove }: { children: ReactNode; label: string; onRemove: () => void }) {
  return <button type="button" className="btn on" aria-label={label} onClick={onRemove}>{children}<span aria-hidden="true" className="opacity-70">✕</span></button>
}
