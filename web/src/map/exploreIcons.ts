import type { PoiStatus } from '../api/types'

/** One line glyph per category, 24 x 24, drawn with a 2 px round stroke. Used by the panel (SVG) and the map (canvas). */
export const GLYPHS: Record<string, string> = {
  castle: 'M4 21V8h3v3h3V8h4v3h3V8h3v13zM10 21v-4a2 2 0 0 1 4 0v4M12 8V2.5l4 1.5-4 1.5',
  fortress: 'M12 3l8 3v6c0 4.5-3.2 7.8-8 9-4.8-1.2-8-4.5-8-9V6z',
  church: 'M12 2v7M9.5 4.5h5M6 21v-8l6-4 6 4v8zM12 21v-4',
  town: 'M4 21V11l5-3v13M9 21V4l6 3v14M15 11h5v10M2.5 21h19',
  village: 'M3 12l9-8 9 8M6 10v11h12V10M10 21v-6h4v6',
  museum: 'M3 9l9-5 9 5zM5 9v11M10 9v11M14 9v11M19 9v11M3 21h18',
  nature: 'M12 22v-6M12 2l5 7h-2.5l4 7h-13l4-7H7z',
  water: 'M12 3c4 5 6 8 6 11a6 6 0 0 1-12 0c0-3 2-6 6-11z',
  cave: 'M3 20c0-9 4-15 9-15s9 6 9 15M8.5 20c0-4 1.5-6.5 3.5-6.5s3.5 2.5 3.5 6.5M2.5 20h19',
  hike: 'M2.5 20l7-13 4.5 8 2-3.5L21.5 20z',
  drive: 'M8 3L4.5 21M16 3l3.5 18M12 4v3M12 11v3M12 18v3',
  beach: 'M12 21V5M3.5 13a8.5 8.5 0 0 1 17 0zM5 21h14',
  mine: 'M5 21L15.5 8.5M8 4c5.5 0 10 3.5 12 9.5M14 7l3-3',
  food: 'M7 3v18M4 3v5a3 3 0 0 0 6 0V3M17 21V3c-3 2-4 5.5-4 10h4',
  spa: 'M3.5 14h17a8.5 7 0 0 1-17 0zM8 10c-2-2 2-3.5 0-6M12 10c-2-2 2-3.5 0-6M16 10c-2-2 2-3.5 0-6',
  history: 'M12 3a9 9 0 1 0 0 18a9 9 0 1 0 0-18M12 7v5l3.5 2',
  quirky: 'M12 3l2.7 5.9 6.4.7-4.8 4.3 1.4 6.3-5.7-3.3-5.7 3.3 1.4-6.3L2.9 9.6l6.4-.7z',
  tent: 'M12 4L2.5 20h19zM12 11l-4 9M12 11l4 9M10.5 2l3 4.5',
  curve: 'M7 21c0-5 10-4 10-9S7 8 7 3M4 21h6M14 12h6M4 3h6',
  view: 'M2 12c3-5 6.5-7 10-7s7 2 10 7c-3 5-6.5 7-10 7s-7-2-10-7zM12 9a3 3 0 1 0 0 6a3 3 0 1 0 0-6',
  story: 'M12 6.5C10 4.8 7 4 3 4v14.5c4 0 7 .8 9 2.5 2-1.7 5-2.5 9-2.5V4c-4 0-7 .8-9 2.5M12 6.5V21',
}
export const glyphOf = (category: string | undefined): string => GLYPHS[category ?? ''] ?? 'M12 8a4 4 0 1 0 0 8a4 4 0 1 0 0-8'

export type MarkerLook = { fill: string; edge: string; glyph: string; badge: boolean }

/** Amber is still to do, teal is been there. Solid is certain, hollow is "near it": driven past, or stopped close by. */
export function markerLook(status: PoiStatus, c: { ev: string; accel: string }, light: boolean): MarkerLook {
  const paper = light ? '#ffffff' : '#0d1117'
  switch (status) {
    case 'new': return { fill: c.accel, edge: paper, glyph: light ? '#ffffff' : '#1d1303', badge: false }
    case 'passed': return { fill: paper, edge: c.accel, glyph: c.accel, badge: false }
    case 'stopped': return { fill: paper, edge: c.ev, glyph: c.ev, badge: false }
    case 'seen': return { fill: c.ev, edge: paper, glyph: light ? '#ffffff' : '#032018', badge: true }
  }
}

const SIZE = 30, SCALE = 2

/** The marker as pixels for MapLibre's addImage. Null where there is no canvas. */
export function drawMarker(category: string, look: MarkerLook): ImageData | null {
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = SIZE * SCALE
  const g = canvas.getContext('2d')
  if (!g) return null
  g.scale(SCALE, SCALE)
  const mid = SIZE / 2
  g.beginPath(); g.arc(mid, mid, 12, 0, Math.PI * 2)
  g.fillStyle = look.fill; g.fill()
  g.lineWidth = 2; g.strokeStyle = look.edge; g.stroke()
  g.save()
  g.translate(mid - 7.5, mid - 7.5); g.scale(15 / 24, 15 / 24)
  g.lineWidth = 2.3; g.lineCap = 'round'; g.lineJoin = 'round'; g.strokeStyle = look.glyph
  g.stroke(new Path2D(glyphOf(category)))
  g.restore()
  if (look.badge) {
    g.beginPath(); g.arc(24, 6, 5.2, 0, Math.PI * 2); g.fillStyle = look.edge; g.fill()
    g.beginPath(); g.moveTo(21.6, 6.2); g.lineTo(23.4, 8); g.lineTo(26.6, 4.4)
    g.lineWidth = 1.8; g.lineCap = 'round'; g.lineJoin = 'round'; g.strokeStyle = look.fill; g.stroke()
  }
  return g.getImageData(0, 0, canvas.width, canvas.height)
}
