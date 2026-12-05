import type { Copy } from '../../i18n.tsx'

export function documentStatus(status: string, copy: Copy): string {
  if (status === 'uploaded') {
    return copy.statusUploaded
  }
  if (status === 'ready') {
    return copy.statusReady
  }
  if (status === 'failed') {
    return copy.statusFailed
  }
  if (status === 'queued') {
    return copy.statusQueued
  }
  if (status === 'parsing') {
    return copy.statusParsing
  }
  if (status === 'embedding') {
    return copy.statusEmbedding
  }
  return status
}

export function formatDateTime(value: string, lang: 'zh' | 'en'): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) {
    return value
  }
  return new Intl.DateTimeFormat(lang === 'en' ? 'en-US' : 'zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  }).format(date)
}

export function formatBytes(bytes: number, byteLabel: string): string {
  if (bytes < 1024) {
    return `${bytes} ${byteLabel}`
  }
  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`
  }
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}
