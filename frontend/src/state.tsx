import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { translate, type Lang } from './i18n'

type Theme = 'light' | 'dark'

interface UiState {
  lang: Lang
  setLang: (l: Lang) => void
  theme: Theme
  setTheme: (t: Theme) => void
  t: (key: string, fallback?: string) => string
}

const Ctx = createContext<UiState | null>(null)

function initialLang(): Lang {
  const saved = localStorage.getItem('aoa.lang')
  if (saved === 'zh' || saved === 'en') return saved
  return navigator.language.toLowerCase().startsWith('zh') ? 'zh' : 'en'
}

function initialTheme(): Theme {
  const saved = localStorage.getItem('aoa.theme')
  if (saved === 'light' || saved === 'dark') return saved
  return window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
}

export function UiProvider({ children }: { children: React.ReactNode }) {
  const [lang, setLangState] = useState<Lang>(initialLang)
  const [theme, setThemeState] = useState<Theme>(initialTheme)

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme)
    localStorage.setItem('aoa.theme', theme)
  }, [theme])

  useEffect(() => {
    document.documentElement.setAttribute('lang', lang === 'zh' ? 'zh-CN' : 'en')
    localStorage.setItem('aoa.lang', lang)
  }, [lang])

  const setLang = useCallback((l: Lang) => setLangState(l), [])
  const setTheme = useCallback((t: Theme) => setThemeState(t), [])
  const t = useCallback((key: string, fallback?: string) => translate(lang, key, fallback), [lang])

  const value = useMemo(() => ({ lang, setLang, theme, setTheme, t }), [lang, theme, setLang, setTheme, t])
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export function useUi(): UiState {
  const ctx = useContext(Ctx)
  if (!ctx) throw new Error('useUi must be used inside UiProvider')
  return ctx
}
