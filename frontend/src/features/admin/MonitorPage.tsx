import { useEffect, useState } from 'react'
import { getMonitor, type MonitorBody } from '../../api.ts'
import { PageHeader } from '../../components/PageHeader.tsx'
import { celeryLabel, fill, useLang, type Copy } from '../../i18n.tsx'
import '../knowledge/knowledge.css'

function linkText(item: { configured: boolean; connected: boolean }, copy: Copy): string {
  if (item.connected) {
    return copy.healthy
  }
  if (!item.configured) {
    return copy.notConnected
  }
  return copy.notReady
}

function llmText(value: string, copy: Copy): string {
  if (value.includes('已配置') || value.toLowerCase().includes('configured')) {
    return copy.llmConfigured
  }
  return copy.notConnected
}

export function MonitorPage() {
  const [data, setData] = useState<MonitorBody | null>(null)
  const [message, setMessage] = useState('')
  const { copy } = useLang()

  useEffect(() => {
    void getMonitor().then((result) => {
      if (!result.ok) {
        setMessage(result.message)
        return
      }
      setData(result.data)
    })
  }, [])

  return (
    <section>
      <PageHeader title={copy.monitor} trail={`${copy.productName} / ${copy.adminHome} / ${copy.monitor}`} />
      <p className="help">{copy.monitorNote}</p>
      {message ? <p className="form-message">{message}</p> : null}
      {data ? (
        <>
          <div className="stat-grid">
            <article className="stat-card"><p>{copy.requests}</p><strong>{data.process.requests}</strong><span>{copy.sinceStart}</span></article>
            <article className="stat-card"><p>{copy.avgMs}</p><strong>{data.process.average_ms} ms</strong></article>
            <article className="stat-card"><p>{copy.errorRate}</p><strong>{data.process.error_rate}</strong></article>
            <article className="stat-card"><p>Celery</p><strong>{celeryLabel(data.celery, copy)}</strong></article>
          </div>
          <article className="library-panel">
            <h2>{copy.dependencies}</h2>
            <p>PostgreSQL：{linkText(data.postgres, copy)}</p>
            <p>Redis：{linkText(data.redis, copy)}</p>
            <p>LLM：{llmText(data.llm, copy)}</p>
            <p>{fill(copy.llmCalls, data.llm_usage)}</p>
            <p>CPU：{data.host ? String(data.host.cpu) : copy.notConnected}</p>
            <p>内存：{data.host ? String(data.host.memory) : copy.notConnected}</p>
            <p>磁盘：{data.host?.disk_percent ?? copy.notConnected}%</p>
            <p>{copy.pricePer1k}：{data.cost || copy.notConnected}</p>
            {(data.alerts ?? []).map((alert) => (
              <p key={alert.id}>{alert.metric} {alert.value} / {alert.threshold}</p>
            ))}
            <p>{fill(copy.docStats, data.documents)}</p>
          </article>
          <article className="library-panel">
            <h2>{copy.recentErrors}</h2>
            {data.process.recent_errors.length === 0 ? <p>{copy.noErrors}</p> : null}
            <ul>
              {data.process.recent_errors.map((item) => (
                <li key={`${item.path}-${item.status}`}>{item.status} {item.path} {item.message}</li>
              ))}
            </ul>
          </article>
        </>
      ) : null}
    </section>
  )
}
