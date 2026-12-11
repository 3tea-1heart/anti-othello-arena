import { useEffect, useMemo, useRef, useState } from 'react'
import { BLACK, EMPTY, WHITE, counts, flips, type Position } from '../lib/engine'

interface BoardProps {
  pos: Position
  legal?: number[]
  onPlay?: (idx: number) => void
  lastMove?: number | null
  flipped?: number[]
  showHints?: boolean
  disabled?: boolean
  /** highlight the discs that would flip for this hovered move */
  hoverPreview?: boolean
}

export default function Board({
  pos,
  legal = [],
  onPlay,
  lastMove = null,
  flipped = [],
  showHints = true,
  disabled = false,
  hoverPreview = true,
}: BoardProps) {
  const { size, cells } = pos
  const [hover, setHover] = useState<number | null>(null)
  const [animating, setAnimating] = useState<Set<number>>(new Set())
  const prevCells = useRef<Uint8Array | null>(null)

  const legalSet = useMemo(() => new Set(legal), [legal])
  const flippedSet = useMemo(() => new Set(flipped), [flipped])

  useEffect(() => {
    const prev = prevCells.current
    prevCells.current = new Uint8Array(cells)
    if (!prev) return
    const changed: number[] = []
    for (let i = 0; i < cells.length; i++) if (prev[i] !== cells[i]) changed.push(i)
    if (changed.length > 1) {
      setAnimating(new Set(changed))
      const id = window.setTimeout(() => setAnimating(new Set()), 220)
      return () => window.clearTimeout(id)
    }
    return
  }, [cells])

  const preview = hover !== null && hoverPreview ? new Set(flips(pos, hover)) : new Set<number>()

  const style = {
    gridTemplateColumns: `repeat(${size}, 1fr)`,
    gridTemplateRows: `repeat(${size}, 1fr)`,
  }

  return (
    <div className="board" style={style} role="grid" aria-label="board">
      {Array.from({ length: size * size }, (_, idx) => {
        const v = cells[idx]
        const playable = !disabled && legalSet.has(idx)
        const classes = ['cell']
        if (playable) classes.push('playable')
        if (lastMove === idx) classes.push('last')
        return (
          <div
            key={idx}
            className={classes.join(' ')}
            role="gridcell"
            onMouseEnter={() => setHover(playable ? idx : null)}
            onMouseLeave={() => setHover((h) => (h === idx ? null : h))}
            onClick={() => {
              if (playable && onPlay) onPlay(idx)
            }}
            aria-label={`${String.fromCharCode(97 + (idx % size))}${Math.floor(idx / size) + 1}`}
          >
            {v === BLACK || v === WHITE ? (
              <div
                className={[
                  'disc',
                  v === BLACK ? 'black' : 'white',
                  animating.has(idx) ? 'flipping' : '',
                  flippedSet.has(idx) ? 'fresh' : '',
                ].join(' ')}
              />
            ) : playable && showHints ? (
              <div className={pos.toMove === BLACK ? 'disc hint-black' : 'disc hint-white'} />
            ) : preview.has(idx) && v !== EMPTY ? (
              <div className={`disc ${v === BLACK ? 'black' : 'white'}`} style={{ opacity: 0.35 }} />
            ) : null}
          </div>
        )
      })}
    </div>
  )
}

export function BoardSummary({ pos }: { pos: Position }) {
  const [b, w] = counts(pos)
  return (
    <div className="row" style={{ gap: 18, fontFamily: 'var(--mono)', fontSize: '0.8rem' }}>
      <span>
        <span style={{ display: 'inline-block', width: 10, height: 10, borderRadius: '50%', background: 'var(--black-disc)', marginRight: 6 }} />
        {b}
      </span>
      <span>
        <span style={{ display: 'inline-block', width: 10, height: 10, borderRadius: '50%', background: 'var(--white-disc)', border: '1px solid var(--white-disc-edge)', marginRight: 6 }} />
        {w}
      </span>
    </div>
  )
}
