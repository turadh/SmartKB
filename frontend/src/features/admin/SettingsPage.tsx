import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import {
  createBackup,
  uploadLogo,
  downloadExport,
  getSettings,
  listAudit,
  listBackups,
  restoreBackup,
  saveSettings,
  type AuditRow,
  type BackupRow,
  type SettingsBody,
} from '../../api.ts'
import { PageHeader } from '../../components/PageHeader.tsx'
import { useLang } from '../../i18n.tsx'
import '../knowledge/knowledge.css'
import './admin.css'

export function SettingsPage() {
  const [data, setData] = useState<SettingsBody | null>(null)
  const [audit, setAudit] = useState<AuditRow[]>([])
  const [backups, setBackups] = useState<BackupRow[]>([])
  const [message, setMessage] = useState('')
  const { copy } = useLang()

  async function reload() {
    const [settings, logs, copies] = await Promise.all([getSettings(), listAudit(), listBackups()])
    if (!settings.ok) {
      setMessage(settings.message)
      return
    }
    setData(settings.data)
    if (logs.ok) {
      setAudit(logs.data)
    }
    if (copies.ok) {
      setBackups(copies.data)
    }
  }

  useEffect(() => {
    void reload()
  }, [])

  async function onSave(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const payload: Record<string, string | number | boolean> = {
      system_name: String(form.get('system_name') ?? ''),
      language: String(form.get('language') ?? 'zh'),
      timezone: String(form.get('timezone') ?? ''),
      max_upload_bytes: Number(form.get('max_upload_bytes') || data?.env_upload_bytes || 1000000),
      recycle_days: Number(form.get('recycle_days') || 30),
      login_fail_threshold: Number(form.get('login_fail_threshold') || 5),
      login_lock_minutes: Number(form.get('login_lock_minutes') || 15),
      session_minutes: Number(form.get('session_minutes') || 60),
      ingest_concurrency: Number(form.get('ingest_concurrency') || 1),
      similarity_min: String(form.get('similarity_min') ?? ''),
      context_turns: Number(form.get('context_turns') || 3),
      cache_ttl: Number(form.get('cache_ttl') || 120),
      allowed_suffixes: String(form.get('allowed_suffixes') ?? ''),
      maintenance: form.get('maintenance') === 'on',
      rewrite_enabled: form.get('rewrite_enabled') === 'on',
      semantic_cache: form.get('semantic_cache') === 'on',
      webhook_enabled: form.get('webhook_enabled') === 'on',
      rerank_base_url: String(form.get('rerank_base_url') ?? ''),
      rerank_model: String(form.get('rerank_model') ?? ''),
      webhook_url: String(form.get('webhook_url') ?? ''),
      price_per_1k: String(form.get('price_per_1k') ?? ''),
      backup_interval_hours: Number(form.get('backup_interval_hours') || 0),
      alert_disk: String(form.get('alert_disk') ?? ''),
    }
    const topK = Number(form.get('top_k') || 0)
    const chunkSize = Number(form.get('chunk_size') || 0)
    const overlap = String(form.get('chunk_overlap') ?? '')
    if (topK > 0) {
      payload.top_k = topK
    }
    if (chunkSize > 0) {
      payload.chunk_size = chunkSize
    }
    if (overlap !== '') {
      payload.chunk_overlap = Number(overlap)
    }
    const result = await saveSettings(payload)
    setMessage(result.ok ? copy.settingsSaved : result.message)
    if (result.ok) {
      setData(result.data)
    }
  }

  return (
    <section>
      <PageHeader title={copy.settings} trail={`${copy.productName} / ${copy.adminHome} / ${copy.settings}`} />
      <p className="help">{copy.settingsNote}</p>
      {message ? <p className="form-message">{message}</p> : null}
      {data ? (
        <form className="library-panel stack-form" onSubmit={(event) => void onSave(event)}>
          <label>{copy.systemName}<input name="system_name" defaultValue={data.system_name} /></label>
          <label>
            {copy.defaultLanguage}
            <select name="language" defaultValue={data.language || 'zh'}>
              <option value="zh">{copy.zhOption}</option>
              <option value="en">English</option>
            </select>
          </label>
          <label>{copy.timezone}<input name="timezone" defaultValue={data.timezone} /></label>
          <label>{copy.maxUpload}<input name="max_upload_bytes" type="number" defaultValue={data.max_upload_bytes || data.env_upload_bytes} /></label>
          <label>{copy.recycleDays}<input name="recycle_days" type="number" defaultValue={data.recycle_days || 30} /></label>
          <label>{copy.failThreshold}<input name="login_fail_threshold" type="number" defaultValue={data.login_fail_threshold || 5} /></label>
          <label>{copy.lockMinutes}<input name="login_lock_minutes" type="number" defaultValue={data.login_lock_minutes || 15} /></label>
          <label>{copy.sessionMinutes}<input name="session_minutes" type="number" defaultValue={data.session_minutes || 60} /></label>
          <label>{copy.concurrency}<input name="ingest_concurrency" type="number" defaultValue={data.ingest_concurrency || 1} /></label>
          <label>{copy.chunkSize}<input name="chunk_size" type="number" defaultValue={data.chunk_size || ''} /></label>
          <label>{copy.chunkOverlap}<input name="chunk_overlap" type="number" defaultValue={data.chunk_overlap || ''} /></label>
          <label>{copy.similarity}<input name="similarity_min" defaultValue={data.similarity_min || ''} placeholder="0.2" /></label>
          <label>{copy.contextTurns}<input name="context_turns" type="number" defaultValue={data.context_turns || 3} /></label>
          <label>{copy.cacheTtl}<input name="cache_ttl" type="number" defaultValue={data.cache_ttl || 120} /></label>
          <label>{copy.allowedSuffixes}<input name="allowed_suffixes" defaultValue={data.allowed_suffixes || ''} placeholder=".txt,.md,.pdf" /></label>
          <label className="inline-checks">
            <input name="rewrite_enabled" type="checkbox" defaultChecked={data.rewrite_enabled === '1'} />
            {copy.rewriteEnabled}
          </label>
          <label className="inline-checks">
            <input name="semantic_cache" type="checkbox" defaultChecked={data.semantic_cache === '1'} />
            {copy.semanticCache}
          </label>
          <label className="inline-checks">
            <input name="webhook_enabled" type="checkbox" defaultChecked={data.webhook_enabled === '1'} />
            Webhook
          </label>
          <label>{copy.rerankUrl}<input name="rerank_base_url" defaultValue={data.rerank_base_url || ''} /></label>
          <label>{copy.rerankModel}<input name="rerank_model" defaultValue={data.rerank_model || ''} /></label>
          <label>{copy.webhookUrl}<input name="webhook_url" defaultValue={data.webhook_url || ''} /></label>
          <label>{copy.pricePer1k}<input name="price_per_1k" defaultValue={data.price_per_1k || ''} /></label>
          <label>{copy.backupHours}<input name="backup_interval_hours" type="number" defaultValue={data.backup_interval_hours || 0} /></label>
          <label>{copy.alertDisk}<input name="alert_disk" defaultValue={data.alert_disk || ''} /></label>
          <label className="inline-checks">
            <input name="maintenance" type="checkbox" defaultChecked={data.maintenance === '1'} />
            {copy.maintenance}
          </label>
          <button className="primary" type="submit">{copy.saveSettings}</button>
          <label>
            Logo
            <input
              type="file"
              accept="image/*"
              onChange={(event) => {
                const file = event.target.files?.[0]
                if (!file) {
                  return
                }
                void uploadLogo(file).then((result) => setMessage(result.ok ? copy.saved : result.message))
              }}
            />
          </label>
        </form>
      ) : null}

      <article className="library-panel">
        <h2>{copy.exportTitle}</h2>
        <p className="help">{copy.exportNote}</p>
        <div className="table-actions">
          {['documents', 'users', 'qa', 'feedback', 'audit'].map((kind) => (
            <span key={kind}>
              <button type="button" onClick={() => void downloadExport(kind).then((result) => {
                if (!result.ok) {
                  setMessage(result.message)
                }
              })}>
                {copy.export} {kind}
              </button>
              <button type="button" onClick={() => void downloadExport(kind, 'xls').then((result) => {
                if (!result.ok) {
                  setMessage(result.message)
                }
              })}>
                {copy.excelFormat}
              </button>
            </span>
          ))}
        </div>
      </article>

      <article className="library-panel">
        <h2>{copy.backupTitle}</h2>
        <p className="help">{copy.backupNote}</p>
        <button type="button" onClick={() => void createBackup().then((result) => {
          setMessage(result.ok ? copy.backupCreated : result.message)
          if (result.ok) {
            void reload()
          }
        })}>
          {copy.createBackup}
        </button>
        <ul>
          {backups.map((item) => (
            <li key={item.id}>
              #{item.id} {item.status} {item.size_bytes} {copy.bytes}
              <button
                type="button"
                onClick={() => {
                  const confirmText = window.prompt(copy.restorePrompt)
                  if (!confirmText) {
                    return
                  }
                  void restoreBackup(item.id, confirmText).then((result) => {
                    setMessage(result.ok ? copy.restoreDone : result.message)
                  })
                }}
              >
                {copy.restore}
              </button>
            </li>
          ))}
        </ul>
      </article>

      <article className="library-panel">
        <h2>{copy.auditTitle}</h2>
        <p className="help">{copy.auditNote}</p>
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>{copy.time}</th>
                <th>{copy.action}</th>
                <th>{copy.summary}</th>
              </tr>
            </thead>
            <tbody>
              {audit.length === 0 ? <tr><td colSpan={3}>{copy.noAudit}</td></tr> : null}
              {audit.map((item) => (
                <tr key={item.id}>
                  <td>{item.created_at.replace('T', ' ').slice(0, 16)}</td>
                  <td>{item.action}</td>
                  <td>{item.summary}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </article>
    </section>
  )
}
