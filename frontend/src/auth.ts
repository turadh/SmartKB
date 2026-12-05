const TOKEN_KEY = 'smartkb_token'

export type CurrentUser = {
  id: number
  email: string
  role: string
}

export function getToken(): string | null {
  return sessionStorage.getItem(TOKEN_KEY)
}

export function saveToken(token: string): void {
  sessionStorage.setItem(TOKEN_KEY, token)
}

export function clearToken(): void {
  sessionStorage.removeItem(TOKEN_KEY)
}

export function homePath(role: string): string {
  return role === 'admin' || role === 'kb_admin' ? '/admin' : '/chat'
}

export function changePassword(
  oldPassword: string,
  newPassword: string,
): Promise<AuthResult<{ access_token: string }>> {
  return requestJson<{ access_token: string }>(
    '/api/auth/password',
    {
      method: 'POST',
      body: JSON.stringify({ old_password: oldPassword, new_password: newPassword }),
    },
    getToken(),
  )
}

export type AuthResult<T> =
  | { ok: true; data: T }
  | { ok: false; status: number | null; message: string }

export async function registerAccount(email: string, password: string): Promise<AuthResult<CurrentUser>> {
  return requestJson<CurrentUser>('/api/auth/register', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  })
}

export async function loginAccount(
  email: string,
  password: string,
): Promise<AuthResult<{ access_token: string }>> {
  return requestJson<{ access_token: string }>('/api/auth/login', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  })
}

export async function fetchCurrentUser(token: string): Promise<AuthResult<CurrentUser>> {
  return requestJson<CurrentUser>('/api/auth/me', {
    headers: { Authorization: `Bearer ${token}` },
  })
}

export async function requestJson<T>(
  url: string,
  init: RequestInit,
  token?: string | null,
  json = true,
): Promise<AuthResult<T>> {
  const headers = new Headers(init.headers)
  const language = localStorage.getItem('smartkb_lang') === 'en' ? 'en' : 'zh'
  headers.set('Accept-Language', language)
  if (json) {
    headers.set('Content-Type', 'application/json')
  }
  if (token) {
    headers.set('Authorization', `Bearer ${token}`)
  }
  try {
    const response = await fetch(url, {
      ...init,
      headers,
    })
    const body = await readBody(response)
    if (!response.ok) {
      return { ok: false, status: response.status, message: messageFromBody(body, response.status) }
    }
    return { ok: true, data: body as T }
  } catch {
    return {
      ok: false,
      status: null,
      message: '无法连接后端。请确认 127.0.0.1:8000 已启动，并且前端使用 npm run dev。',
    }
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

export function messageFromBody(body: unknown, status: number): string {
  if (body && typeof body === 'object' && 'detail' in body) {
    const detail = (body as { detail: unknown }).detail
    if (typeof detail === 'string') {
      return detail
    }
    if (Array.isArray(detail)) {
      const first = detail[0]
      if (first && typeof first === 'object' && 'msg' in first && typeof first.msg === 'string') {
        return first.msg
      }
    }
  }
  return `请求失败（HTTP ${status}）`
}
