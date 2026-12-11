import React from 'react'

export function Panel({
  title,
  hint,
  children,
  style,
}: {
  title?: React.ReactNode
  hint?: React.ReactNode
  children: React.ReactNode
  style?: React.CSSProperties
}) {
  return (
    <section className="panel" style={style}>
      {(title || hint) && (
        <div className="panel-head">
          <h3>{title}</h3>
          {hint && <span className="hint">{hint}</span>}
        </div>
      )}
      {children}
    </section>
  )
}

export function Stat({ k, v, n }: { k: string; v: React.ReactNode; n?: React.ReactNode }) {
  return (
    <div className="stat">
      <div className="k">{k}</div>
      <div className="v">{v}</div>
      {n && <div className="n">{n}</div>}
    </div>
  )
}

export function Stats({ children }: { children: React.ReactNode }) {
  return <div className="stats">{children}</div>
}

export function Pill({
  children,
  tone,
}: {
  children: React.ReactNode
  tone?: 'accent' | 'warn' | 'danger'
}) {
  return <span className={`pill${tone ? ' ' + tone : ''}`}>{children}</span>
}

export function Note({ children, warn }: { children: React.ReactNode; warn?: boolean }) {
  return <div className={`note${warn ? ' warn' : ''}`}>{children}</div>
}

export function Empty({ children }: { children: React.ReactNode }) {
  return <div className="empty">{children}</div>
}

export function Loading() {
  return <div className="empty">Loading…</div>
}

export function ErrorBox({ error }: { error: unknown }) {
  return (
    <div className="panel" style={{ borderColor: 'var(--danger)' }}>
      <strong style={{ color: 'var(--danger)' }}>Failed to load data</strong>
      <p className="mono" style={{ marginTop: 8, fontSize: '0.78rem' }}>
        {String(error)}
      </p>
      <p style={{ marginBottom: 0, color: 'var(--muted)', fontSize: '0.84rem' }}>
        Run <code>arena export</code> to regenerate <code>frontend/public/data</code>.
      </p>
    </div>
  )
}

export function SectionHead({
  eyebrow,
  title,
  lede,
  actions,
}: {
  eyebrow?: string
  title: string
  lede?: string
  actions?: React.ReactNode
}) {
  return (
    <div className="page-head">
      {eyebrow && <div className="eyebrow">{eyebrow}</div>}
      <div className="row" style={{ alignItems: 'flex-end', gap: 16 }}>
        <h1 style={{ flex: 1, minWidth: 240 }}>{title}</h1>
        {actions}
      </div>
      {lede && <p className="lede" style={{ marginTop: 12 }}>{lede}</p>}
    </div>
  )
}
