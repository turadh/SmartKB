import { useEffect, useState } from 'react'
import { getOverview, type OverviewBody } from '../../api.ts'
import { PageHeader } from '../../components/PageHeader.tsx'
import { celeryLabel, useLang, type Copy } from '../../i18n.tsx'
import { probe, type HealthBody, type ProbeResult, type ReadyBody } from '../../health.ts'
import './OverviewPage.css'

type PillCode = 'loading' | 'network' | 'ok' | 'wait' | 'down'

type Pill = {
  text: string
  tone: 'ok' | 'wait' | 'bad' | 'loading'
}

export function OverviewPage() {
  const [health, setHealth] = useState<PillCode>('loading')
  const [postgres, setPostgres] = useState<PillCode>('loading')
  const [redis, setRedis] = useState<PillCode>('loading')
  const [data, setData] = useState<OverviewBody | null>(null)
  const [message, setMessage] = useState('')
  const { copy } = useLang()

  useEffect(() => {
    void Promise.all([probe<HealthBody>('/api/health'), probe<ReadyBody>('/api/health/ready')]).then(
      ([healthResult, readyResult]) => {
        setHealth(healthCode(healthResult))
        if (readyResult.kind === 'network') {
          setPostgres('network')
          setRedis('network')
          return
        }
        if (readyResult.kind === 'http' || readyResult.kind === 'ok') {
          const body = readyResult.kind === 'ok' ? readyResult.body : asReady(readyResult.body)
          setPostgres(dependencyCode(body?.postgres))
          setRedis(dependencyCode(body?.redis))
        }
      },
    )
    void getOverview().then((result) => {
      if (!result.ok) {
        setMessage(result.message)
        return
      }
      setData(result.data)
    })
  }, [])

  return (
    <section className="overview">
      <PageHeader
        title={copy.overview}
        trail={`${copy.productName} / ${copy.adminHome} / ${copy.overview}`}
        extra={<span className="role-pill">{copy.roleAdmin}</span>}
      />
      <p className="demo-note">{copy.overviewNote}</p>
      {message ? <p className="form-message">{message}</p> : null}

      <h2 className="section-label">{copy.business}</h2>
      <div className="stat-grid">
        <Stat label={copy.kbCount} value={data?.knowledge_bases} />
        <Stat label={copy.docCount} value={data?.documents} />
        <Stat label={copy.answerCount} value={data?.answers} />
        <Stat label={copy.pendingIngest} value={data?.pending_tasks} />
      </div>

      <div className="overview-split">
        <article className="panel">
          <h2>{copy.trend}</h2>
          {data ? <TrendChart points={data.trend} caption={copy.trendLabel} /> : <p>{copy.counting}</p>}
          <div className="trend-labels">
            {data?.trend.map((point) => (
              <span key={point.label}>{point.label}</span>
            ))}
          </div>
        </article>
        <article className="panel">
          <h2>{copy.hot}</h2>
          {data && data.hot_questions.length === 0 ? <p>{copy.noQuestions}</p> : null}
          <ol className="hot-list">
            {data?.hot_questions.map((question, index) => (
              <li key={question}>
                <span>{index + 1}</span>
                {question}
              </li>
            ))}
          </ol>
        </article>
      </div>

      <div className="overview-split">
        <article className="panel">
          <h2>{copy.activity}</h2>
          {data && data.activities.length === 0 ? <p>{copy.noAudit}</p> : null}
          <ul className="activity-list">
            {data?.activities.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
          <h2>{copy.failedTasks}</h2>
          {data && data.failed.length === 0 ? <p>{copy.noFailed}</p> : null}
          <ul className="activity-list">
            {data?.failed.map((item) => (
              <li key={`${item.knowledge_base}-${item.filename}`}>{item.knowledge_base} / {item.filename}</li>
            ))}
          </ul>
        </article>
        <article className="panel">
          <h2>{copy.services}</h2>
          <div className="service-grid">
            <Service name="FastAPI" pill={pillOf(health, copy)} />
            <Service name="PostgreSQL" pill={pillOf(postgres, copy)} />
            <Service name="Redis" pill={pillOf(redis, copy)} />
            <Service name={copy.llmService} pill={{ text: llmText(data?.llm, copy), tone: 'wait' }} />
            <Service name="Celery" pill={celeryPill(data?.celery, copy)} />
          </div>
        </article>
      </div>
    </section>
  )
}

function Stat({ label, value }: { label: string; value: number | undefined }) {
  return (
    <article className="stat-card">
      <p>{label}</p>
      <strong>{value ?? '…'}</strong>
    </article>
  )
}

function Service({ name, pill }: { name: string; pill: Pill }) {
  return (
    <div className="service-row">
      <span>{name}</span>
      <span className={`svc-pill svc-${pill.tone}`}>{pill.text}</span>
    </div>
  )
}

function TrendChart({ points, caption }: { points: { label: string; value: number }[]; caption: string }) {
  const width = 560
  const height = 180
  const pad = 18
  const max = Math.max(...points.map((point) => point.value), 1)
  const coords = points.map((point, index) => {
    const x = pad + (index * (width - pad * 2)) / Math.max(points.length - 1, 1)
    const y = height - pad - (point.value / max) * (height - pad * 2)
    return { ...point, x, y }
  })
  const label = coords.map((point) => `${point.label} ${point.value}`).join('，')

  return (
    <svg className="trend-chart" viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`${caption}：${label}`}>
      <polyline
        fill="none"
        stroke="var(--accent)"
        strokeWidth="2.5"
        points={coords.map((point) => `${point.x},${point.y}`).join(' ')}
      />
      {coords.map((point) => (
        <circle key={point.label} cx={point.x} cy={point.y} r="4" fill="var(--accent)" />
      ))}
    </svg>
  )
}

function celeryPill(value: string | undefined, copy: Copy): Pill {
  if (value === '已连接') {
    return { text: celeryLabel(value, copy), tone: 'ok' }
  }
  return { text: celeryLabel(value, copy), tone: 'wait' }
}

function pillOf(code: PillCode, copy: Copy): Pill {
  if (code === 'loading') {
    return { text: copy.checking, tone: 'loading' }
  }
  if (code === 'network') {
    return { text: copy.requestFailed, tone: 'bad' }
  }
  if (code === 'ok') {
    return { text: copy.healthy, tone: 'ok' }
  }
  if (code === 'down') {
    return { text: copy.notConnected, tone: 'wait' }
  }
  return { text: copy.notReady, tone: 'wait' }
}

function llmText(value: string | undefined, copy: Copy): string {
  if (!value) {
    return copy.checking
  }
  if (value.includes('已配置') || value.toLowerCase().includes('configured')) {
    return copy.llmConfigured
  }
  return copy.notConnected
}

function healthCode(result: ProbeResult<HealthBody>): PillCode {
  if (result.kind === 'network') {
    return 'network'
  }
  if (result.kind === 'ok' && result.body.status === 'ok') {
    return 'ok'
  }
  return 'wait'
}

function dependencyCode(dep: { configured: boolean; connected: boolean } | undefined): PillCode {
  if (!dep) {
    return 'wait'
  }
  if (dep.connected) {
    return 'ok'
  }
  if (!dep.configured) {
    return 'down'
  }
  return 'wait'
}

function asReady(body: unknown): ReadyBody | null {
  if (!body || typeof body !== 'object') {
    return null
  }
  const record = body as Partial<ReadyBody>
  if (!record.postgres || !record.redis) {
    return null
  }
  return record as ReadyBody
}
