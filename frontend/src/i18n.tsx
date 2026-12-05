import { createContext, useContext, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { en, zh } from './i18n/messages.ts'

export type Lang = 'zh' | 'en'
export type Copy = typeof zh

const TEXT = { zh, en }

const LangContext = createContext<{ lang: Lang; copy: Copy; toggle: () => void } | null>(null)

export function fill(template: string, values: Record<string, string | number>): string {
  return template.replace(/\{(\w+)\}/g, (_, key: string) => String(values[key] ?? ''))
}

export function celeryLabel(value: string | undefined, copy: Copy): string {
  if (value === '已连接') {
    return copy.workerConnected
  }
  return copy.notConnected
}

export function LanguageProvider({ children }: { children: ReactNode }) {
  const stored = window.localStorage.getItem('smartkb_lang')
  const [lang, setLang] = useState<Lang>(stored === 'en' ? 'en' : 'zh')
  useEffect(() => {
    document.documentElement.lang = lang === 'en' ? 'en' : 'zh-CN'
    document.title = TEXT[lang].productName
  }, [lang])
  const value = useMemo(
    () => ({
      lang,
      copy: TEXT[lang],
      toggle: () => {
        const next: Lang = lang === 'zh' ? 'en' : 'zh'
        window.localStorage.setItem('smartkb_lang', next)
        setLang(next)
      },
    }),
    [lang],
  )
  return <LangContext.Provider value={value}>{children}</LangContext.Provider>
}

export function useLang() {
  const value = useContext(LangContext)
  if (!value) {
    return { lang: 'zh' as Lang, copy: TEXT.zh, toggle: () => undefined }
  }
  return value
}
