import { useEffect, useState } from 'react'
import { getTasks, type TaskBody } from '../../api.ts'
import { PageHeader } from '../../components/PageHeader.tsx'
import { celeryLabel, fill, useLang, type Copy } from '../../i18n.tsx'
import '../knowledge/knowledge.css'

function taskStatus(status: string, copy: Copy): string {
  if (status === 'uploaded') {
    return copy.statusUploaded
  }
  if (status === 'ready') {
    return copy.statusReady
  }
  if (status === 'failed') {
    return copy.statusFailed
  }
  return status
}

export function TasksPage() {
  const [data, setData] = useState<TaskBody | null>(null)
  const [message, setMessage] = useState('')
  const { lang, copy } = useLang()

  useEffect(() => {
    void getTasks().then((result) => {
      if (!result.ok) {
        setMessage(result.message)
        return
      }
      setData(result.data)
    })
  }, [])

  return (
    <section>
      <PageHeader title={copy.tasks} trail={`${copy.productName} / ${copy.adminHome} / ${copy.tasks}`} extra={<span className="wait-badge">{data ? fillWaiting(data, copy) : copy.queueOff}</span>} />
      <p className="help">{data?.note || copy.taskNote}</p>
      {message ? <p className="form-message">{message}</p> : null}
      {data ? (
        <>
          <div className="stat-grid">
            <article className="stat-card"><p>{copy.pendingIngest}</p><strong>{data.counts.uploaded}</strong></article>
            <article className="stat-card"><p>{copy.readyCount}</p><strong>{data.counts.ready}</strong></article>
            <article className="stat-card"><p>{copy.failedCount}</p><strong>{data.counts.failed}</strong></article>
            <article className="stat-card"><p>Celery</p><strong>{celeryLabel(data.celery, copy)}</strong></article>
          </div>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>{copy.filename}</th>
                  <th>{copy.library}</th>
                  <th>{copy.status}</th>
                  <th>{copy.time}</th>
                </tr>
              </thead>
              <tbody>
                {data.items.length === 0 ? (
                  <tr><td className="empty-row" colSpan={4}>{copy.noDocs}</td></tr>
                ) : null}
                {data.items.map((item) => (
                  <tr key={item.id}>
                    <td>{item.filename}</td>
                    <td>{item.knowledge_base}</td>
                    <td>{taskStatus(item.status, copy)}</td>
                    <td>{formatWhen(item.created_at, lang)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>{copy.filename}</th>
                  <th>{copy.library}</th>
                  <th>{copy.status}</th>
                  <th>{copy.time}</th>
                </tr>
              </thead>
              <tbody>
                {data.jobs.length === 0 ? (
                  <tr><td className="empty-row" colSpan={4}>{copy.noDocs}</td></tr>
                ) : null}
                {data.jobs.map((item) => (
                  <tr key={item.id}>
                    <td>{item.filename}</td>
                    <td>{item.knowledge_base}</td>
                    <td>{item.detail ? `${item.stage}：${item.detail}` : item.stage}</td>
                    <td>{formatWhen(item.created_at, lang)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      ) : null}
    </section>
  )
}

function fillWaiting(data: TaskBody, copy: Copy): string {
  return fill(copy.queueWaiting, { count: data.queue_depth })
}

function formatWhen(value: string, lang: 'zh' | 'en'): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) {
    return value.replace('T', ' ').slice(0, 16)
  }
  return new Intl.DateTimeFormat(lang === 'en' ? 'en-US' : 'zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  }).format(date)
}
