import { useCallback, useEffect, useState } from 'react'
import {
  probe,
  type HealthBody,
  type ProbeResult,
  type ReadyBody,
} from './health.ts'

type Overall = 'loading' | 'ok' | 'not_ready' | 'failed'

const OVERALL_LABEL: Record<Exclude<Overall, 'loading'>, string> = {
  ok: '正常',
  not_ready: '未就绪',
  failed: '请求失败',
}

function App() {
  const [health, setHealth] = useState<ProbeResult<HealthBody> | null>(null)
  const [ready, setReady] = useState<ProbeResult<ReadyBody> | null>(null)

  const load = useCallback(async () => {
    setHealth(null)
    setReady(null)
    const [healthResult, readyResult] = await Promise.all([
      probe<HealthBody>('/api/health'),
      probe<ReadyBody>('/api/health/ready'),
    ])
    setHealth(healthResult)
    setReady(readyResult)
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  const overall = summarize(health, ready)

  return (
    <section>
      <h1>系统状态</h1>
      <p className="lead">存活看进程，就绪看 PostgreSQL 和 Redis 是否都能连上。</p>

      <section className={`banner banner-${overall}`} aria-live="polite">
        <h2>当前系统状态</h2>
        <p className="banner-state">
          {overall === 'loading' ? '正在检查…' : OVERALL_LABEL[overall]}
        </p>
        <p className="hint">{hintFor(overall)}</p>
        <button type="button" onClick={() => void load()}>
          重新检查
        </button>
      </section>

      <section className="cards">
        <StatusCard
          title="GET /health"
          path="/api/health"
          meaning="存活：FastAPI 进程能否响应。不检查数据库。"
          result={health}
        />
        <StatusCard
          title="GET /health/ready"
          path="/api/health/ready"
          meaning="就绪：PostgreSQL 与 Redis 是否已配置并可连接。503 表示未就绪，不是断网。"
          result={ready}
        />
      </section>
    </section>
  )
}

function summarize(
  health: ProbeResult<HealthBody> | null,
  ready: ProbeResult<ReadyBody> | null,
): Overall {
  if (!health || !ready) {
    return 'loading'
  }
  if (health.kind === 'network' || ready.kind === 'network') {
    return 'failed'
  }
  const healthOk = health.kind === 'ok' && health.body.status === 'ok'
  const readyOk = ready.kind === 'ok' && ready.body.ready === true
  if (healthOk && readyOk) {
    return 'ok'
  }
  return 'not_ready'
}

function hintFor(overall: Overall): string {
  if (overall === 'loading') {
    return '正在请求 Vite 代理 /api/health 与 /api/health/ready。'
  }
  if (overall === 'failed') {
    return '浏览器没有拿到 HTTP 响应。请确认后端已在 127.0.0.1:8000 运行，并且前端是用 npm run dev 启动的。'
  }
  if (overall === 'not_ready') {
    return '请求已到达后端。PostgreSQL 未连上或 Redis 仍未配置时，/health/ready 会返回 503，这是未就绪，不是登录失败。'
  }
  return '进程存活，依赖也已连接。'
}

function StatusCard({
  title,
  path,
  meaning,
  result,
}: {
  title: string
  path: string
  meaning: string
  result: ProbeResult<unknown> | null
}) {
  const label = cardLabel(result)
  return (
    <article className={`card card-${label.tone}`}>
      <h2>{title}</h2>
      <p className="path">{path}</p>
      <p>{meaning}</p>
      <p className="card-state">{label.text}</p>
      <details>
        <summary>查看原始响应</summary>
        <pre>{result ? JSON.stringify(result, null, 2) : '等待响应…'}</pre>
      </details>
    </article>
  )
}

function cardLabel(result: ProbeResult<unknown> | null): {
  tone: 'loading' | 'ok' | 'not_ready' | 'failed'
  text: string
} {
  if (!result) {
    return { tone: 'loading', text: '检查中' }
  }
  if (result.kind === 'network') {
    return { tone: 'failed', text: '请求失败' }
  }
  if (result.kind === 'http') {
    return { tone: 'not_ready', text: `未就绪 · HTTP ${result.status}` }
  }
  return { tone: 'ok', text: `正常 · HTTP ${result.status}` }
}

export default App
