import { NavLink, Outlet, Link } from 'react-router-dom'
import { useUi } from '../state'

const NAV = [
  ['/play', 'nav.play'],
  ['/studies', 'nav.studies'],
  ['/watch', 'nav.watch'],
  ['/ladder', 'nav.ladder'],
  ['/bots', 'nav.bots'],
  ['/replay', 'nav.replay'],
  ['/analytics', 'nav.analytics'],
  ['/evolution', 'nav.evolution'],
  ['/submit', 'nav.submit'],
  ['/docs', 'nav.docs'],
] as const

export default function Layout() {
  const { t, lang, setLang, theme, setTheme } = useUi()
  return (
    <div className="shell">
      <header className="topbar">
        <div className="topbar-inner">
          <Link to="/" className="wordmark" aria-label={t('app.name')}>
            <span className="mark" aria-hidden />
            <span>Anti-Othello</span>
          </Link>
          <nav className="main">
            {NAV.map(([to, key]) => (
              <NavLink key={to} to={to} className={({ isActive }) => (isActive ? 'active' : '')}>
                {t(key)}
              </NavLink>
            ))}
          </nav>
          <div className="topbar-actions">
            <button
              className="icon-btn"
              onClick={() => setLang(lang === 'zh' ? 'en' : 'zh')}
              title={t('lang.toggle')}
            >
              {lang === 'zh' ? 'EN' : '中文'}
            </button>
            <button
              className="icon-btn"
              onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}
              title={t('theme.toggle')}
              aria-label={t('theme.toggle')}
            >
              {theme === 'dark' ? '◐' : '◑'}
            </button>
          </div>
        </div>
      </header>

      <main className="content">
        <Outlet />
      </main>

      <footer className="site">
        <div className="inner">
          <span>Anti-Othello Arena · MIT</span>
          <a href="https://github.com/3tea-1heart/anti-othello-arena" target="_blank" rel="noreferrer">
            GitHub
          </a>
          <Link to="/docs">{t('docs.title')}</Link>
          <span className="mono" style={{ marginLeft: 'auto', fontSize: '0.72rem' }}>
            {t('app.tagline')}
          </span>
        </div>
      </footer>
    </div>
  )
}
