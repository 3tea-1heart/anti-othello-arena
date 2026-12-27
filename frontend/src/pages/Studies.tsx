import { useMemo, useState } from 'react'
import { Link, Navigate, useParams } from 'react-router-dom'
import Board, { BoardSummary } from '../components/Board'
import { BLACK, emptyCount, flips, fromKey, legalMoves, opponent, replay, squareName } from '../lib/engine'
import { solveEndgame } from '../lib/endgame'
import { useUi } from '../state'
import studies from '../studies.json'
import './studies.css'

export default function Studies() {
  const { number } = useParams()
  const index = Number(number) - 1
  if (!Number.isInteger(index) || !studies[index]) return <Navigate to="/studies/1" replace />
  return <Study key={index} index={index} />
}

function Study({ index }: { index: number }) {
  const zh = useUi().lang === 'zh'
  const study = studies[index]
  const root = useMemo(() => fromKey(study.key), [study])
  const lines = useMemo(() => solveEndgame(root), [root])
  const legal = useMemo(() => legalMoves(root), [root])
  const [choice, setChoice] = useState<number | null>(null)
  const [branch, setBranch] = useState(0)
  const [step, setStep] = useState(0)
  const active = lines[branch]
  const frames = useMemo(() => replay(root, active.moves), [root, active])
  const picked = lines.find(line => line.moves[0] === choice)
  const best = lines[0]
  const board = frames[step]
  const end = step === active.moves.length
  const skipped = !end && step > 0 && board.toMove === frames[step - 1].toMove
  const coord = (move: number) => squareName(move, root.size).toUpperCase()
  const side = (p: number) => p === BLACK ? (zh ? '黑' : 'Black') : (zh ? '白' : 'White')
  const score = (n: number) => n === 0 ? (zh ? '和棋' : 'Draw')
    : zh ? (n > 0 ? '胜 ' : '负 ') + Math.abs(n) + ' 子' : (n > 0 ? 'Win by ' : 'Lose by ') + Math.abs(n)
  function pick(move: number) {
    setChoice(move)
    setBranch(lines.findIndex(line => line.moves[0] === move))
    setStep(1)
  }

  return (
    <section className="studies">
      <div className="eyebrow">{zh ? '反黑白棋　/　残局手帖' : 'ANTI-OTHELLO　/　ENDGAME STUDIES'}</div>
      <div className="study-head">
        <h1>{String(index + 1).padStart(2, '0')}　{study.title[zh ? 0 : 1]}</h1>
        <nav aria-label={zh ? '选题' : 'Choose a puzzle'}>
          {studies.map((item, i) => (
            <Link key={item.id} to={'/studies/' + (i + 1)} aria-current={i === index ? 'page' : undefined}
              aria-label={item.title[zh ? 0 : 1]}>{i + 1}</Link>
          ))}
        </nav>
      </div>

      <div className="study-grid">
        <div>
          <div className="study-turn">
            <b>{end ? (zh ? '终局' : 'Game over') : zh ? side(board.toMove) + '方走' : side(board.toMove) + ' to play'}</b>
            <BoardSummary pos={board} />
            <span>{emptyCount(board)} {zh ? '空' : 'empty'}</span>
          </div>
          <div className="study-board">
            <div className="study-files" aria-hidden="true">{Array.from('ABCDEFGH', x => <span key={x}>{x}</span>)}</div>
            <div className="study-ranks" aria-hidden="true">{Array.from('12345678', x => <span key={x}>{x}</span>)}</div>
            <Board pos={board} legal={picked ? [] : legal} disabled={!!picked}
              lastMove={step ? active.moves[step - 1] : null} onPlay={pick} hoverPreview={!picked} />
          </div>
          {picked && (
            <div className="study-step">
              <div className="row">
                <button className="btn" disabled={!step} onClick={() => setStep(step - 1)}>{zh ? '上一步' : 'Back'}</button>
                <span className="mono">{step} / {active.moves.length}</span>
                <button className="btn" disabled={end} onClick={() => setStep(step + 1)}>{zh ? '下一步' : 'Step'}</button>
                <button className="btn" disabled={end} onClick={() => setStep(active.moves.length)}>{zh ? '终局' : 'End'}</button>
              </div>
              <div aria-live="polite">
                {step > 0 ? side(frames[step - 1].toMove) + ' · ' + coord(active.moves[step - 1]) : (zh ? '起始局面' : 'Start')}
                {skipped && (zh ? '　' + side(opponent(board.toMove)) + '方无棋可走，停一手' : ' · ' + side(opponent(board.toMove)) + ' passes')}
                {end && '　' + score(active.score)}
              </div>
            </div>
          )}
        </div>

        <aside className="panel study-notes">
          <div className="eyebrow">{zh ? '执' + side(root.toMove) + ' · 子少者胜' : 'Play ' + side(root.toMove) + ' · Fewer discs wins'}</div>
          {!picked ? (
            <>
              <h2>{zh ? '哪一手最有利？' : 'Find the best move'}</h2>
              <p>{zh ? '点棋盘上的空位或下方坐标。双方都争取让自己的棋子比对方少得尽可能多。'
                : 'Pick a marked square or its coordinate. Aim to finish with fewer discs than your opponent by the widest possible margin.'}</p>
              <div className="row">
                {legal.map(move => <button className="btn mono" key={move} onClick={() => pick(move)}>{coord(move)}</button>)}
              </div>
              <details>
                <summary>{zh ? '提示 · 这一手会翻几子？' : 'Hint · How many discs flip?'}</summary>
                <p className="mono">{legal.map(move => coord(move) + ' × ' + flips(root, move).length).join('　')}</p>
              </details>
            </>
          ) : (
            <>
              <h2 role="status">{picked === best ? (zh ? '找到最优手了' : 'Best move') : (zh ? '还有更好的一手' : 'A better move exists')}</h2>
              <p>{zh ? '你的选择 ' : 'You chose '}{coord(picked.moves[0])} · {score(picked.score)}<br />
                {zh ? '实战落子 ' : 'Played in game '}{coord(study.played)}</p>
              <p>{zh ? '以下是从你这一方算的结果。点选一行，再逐步看双方最优应对。'
                : 'Scores are from your side. Pick a row and step through one optimal continuation.'}</p>
              <div className="study-lines">
                {lines.map((line, i) => (
                  <button key={line.moves[0]} aria-pressed={i === branch}
                    onClick={() => { setBranch(i); setStep(1) }}>
                    <b>{coord(line.moves[0])}</b>
                    <span>{i === 0 ? (zh ? '最优' : 'Best') : line === picked ? (zh ? '你' : 'You') : ''}</span>
                    <span>{score(line.score)}</span>
                  </button>
                ))}
              </div>
              <p className="study-tip">{study.tip[zh ? 0 : 1]}</p>
              <div className="row">
                <button className="btn" onClick={() => { setChoice(null); setStep(0); setBranch(0) }}>{zh ? '再试' : 'Retry'}</button>
                <Link className="btn primary" to={'/studies/' + ((index + 1) % studies.length + 1)}>
                  {index + 1 === studies.length ? (zh ? '回到第一题' : 'First puzzle') : (zh ? '下一题' : 'Next puzzle')} →
                </Link>
              </div>
            </>
          )}
          <Link className="study-source" to={'/replay/' + study.id + '?ply=' + study.ply}>
            {zh ? '回到实战 · 第 ' + (study.ply + 1) + ' 手前' : 'Original game · before move ' + (study.ply + 1)} ↗
          </Link>
        </aside>
      </div>
    </section>
  )
}
