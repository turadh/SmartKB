export type HealthBody = {
  status: string
}

export type DependencyCheck = {
  configured: boolean
  connected: boolean
  status: string
}

export type ReadyBody = {
  ready: boolean
  postgres: DependencyCheck
  redis: DependencyCheck
}

export type ProbeOk<T> = {
  kind: 'ok'
  status: number
  body: T
}

export type ProbeHttp = {
  kind: 'http'
  status: number
  body: unknown
}

export type ProbeNetwork = {
  kind: 'network'
  message: string
}

export type ProbeResult<T> = ProbeOk<T> | ProbeHttp | ProbeNetwork

export async function probe<T>(url: string): Promise<ProbeResult<T>> {
  try {
    const response = await fetch(url)
    const body = await readBody(response)
    if (response.ok) {
      return { kind: 'ok', status: response.status, body: body as T }
    }
    // 4xx/5xx still reached the server. 503 is "not ready", not a network failure.
    return { kind: 'http', status: response.status, body }
  } catch (error) {
    const message = error instanceof Error ? error.message : '网络请求失败'
    return { kind: 'network', message }
  }
}

async function readBody(response: Response): Promise<unknown> {
  const text = await response.text()
  if (!text) {
    return null
  }
  try {
    return JSON.parse(text) as unknown
  } catch {
    return text
  }
}
