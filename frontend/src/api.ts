import { getToken, messageFromBody, requestJson, type AuthResult } from './auth.ts'

export type KnowledgeBase = {
  id: number
  name: string
  description: string | null
  enabled: boolean
  created_by: number
  created_at: string
  updated_at: string
}

export type DocumentItem = {
  id: number
  knowledge_base_id: number
  original_filename: string
  size_bytes: number
  status: string
  category_id: number | null
  version_number: number
  tag_ids?: number[]
  created_by: number
  created_at: string
}

export type Citation = {
  document_id: number
  chunk_id: number
  filename: string
  text: string
  score?: number | null
  page?: number | null
}

export type Conversation = {
  id: number
  knowledge_base_id: number
  title: string
  pinned: boolean
  favorite: boolean
  created_at: string
}

export type ChatMessage = {
  id: number
  role: string
  content: string
  citations: Citation[] | null
  vote: string | null
  created_at: string
}

export type ConversationDetail = Conversation & {
  messages: ChatMessage[]
}

function authed<T>(url: string, init: RequestInit = {}, json = true): Promise<AuthResult<T>> {
  return requestJson<T>(url, init, getToken(), json)
}

export function listKnowledgeBases(): Promise<AuthResult<KnowledgeBase[]>> {
  return authed<KnowledgeBase[]>('/api/knowledge-bases')
}

export function createKnowledgeBase(
  name: string,
  description: string,
): Promise<AuthResult<KnowledgeBase>> {
  return authed<KnowledgeBase>('/api/knowledge-bases', {
    method: 'POST',
    body: JSON.stringify({ name, description }),
  })
}

export function getKnowledgeBase(id: number): Promise<AuthResult<KnowledgeBase>> {
  return authed<KnowledgeBase>(`/api/knowledge-bases/${id}`)
}

export function updateKnowledgeBase(
  id: number,
  name: string,
  description: string,
): Promise<AuthResult<KnowledgeBase>> {
  return authed<KnowledgeBase>(`/api/knowledge-bases/${id}`, {
    method: 'PATCH',
    body: JSON.stringify({ name, description }),
  })
}

export function deleteKnowledgeBase(id: number): Promise<AuthResult<null>> {
  return authed<null>(`/api/knowledge-bases/${id}`, { method: 'DELETE' })
}

export function listDocuments(knowledgeBaseId: number): Promise<AuthResult<DocumentItem[]>> {
  return authed<DocumentItem[]>(`/api/knowledge-bases/${knowledgeBaseId}/documents`)
}

export function uploadDocument(
  knowledgeBaseId: number,
  file: File,
  onDuplicate = 'ask',
  categoryId?: number | null,
  tagIds: number[] = [],
): Promise<AuthResult<DocumentItem>> {
  const body = new FormData()
  body.set('file', file)
  if (categoryId) {
    body.set('category_id', String(categoryId))
  }
  if (tagIds.length > 0) {
    body.set('tag_ids', tagIds.join(','))
  }
  return authed<DocumentItem>(
    `/api/knowledge-bases/${knowledgeBaseId}/documents?on_duplicate=${encodeURIComponent(onDuplicate)}`,
    { method: 'POST', body },
    false,
  )
}

export function getDocument(documentId: number): Promise<AuthResult<DocumentItem>> {
  return authed<DocumentItem>(`/api/documents/${documentId}`)
}

export function libraryImpact(id: number): Promise<AuthResult<{ documents: number; versions: number; chunks: number }>> {
  return authed(`/api/knowledge-bases/${id}/impact`)
}

export function batchDocuments(
  documentIds: number[],
  action: 'delete' | 'ingest' | 'labels',
  categoryId: number | null = null,
  tagIds: number[] = [],
): Promise<AuthResult<{ ok: boolean; count: number }>> {
  return authed('/api/documents/batch', {
    method: 'POST',
    body: JSON.stringify({ document_ids: documentIds, action, category_id: categoryId, tag_ids: tagIds }),
  })
}

export function setLibraryEnabled(id: number, enabled: boolean): Promise<AuthResult<KnowledgeBase>> {
  return authed<KnowledgeBase>(`/api/knowledge-bases/${id}/enabled`, {
    method: 'PATCH',
    body: JSON.stringify({ enabled }),
  })
}

export function listCategories(id: number): Promise<AuthResult<{ id: number; name: string; parent_id: number | null }[]>> {
  return authed(`/api/knowledge-bases/${id}/categories`)
}

export function createCategory(
  id: number,
  name: string,
  parentId?: number | null,
): Promise<AuthResult<{ id: number; name: string }>> {
  return authed(`/api/knowledge-bases/${id}/categories`, {
    method: 'POST',
    body: JSON.stringify({ name, parent_id: parentId ?? null }),
  })
}

export function listTags(id: number): Promise<AuthResult<{ id: number; name: string }[]>> {
  return authed(`/api/knowledge-bases/${id}/tags`)
}

export function createTag(id: number, name: string): Promise<AuthResult<{ id: number; name: string }>> {
  return authed(`/api/knowledge-bases/${id}/tags`, {
    method: 'POST',
    body: JSON.stringify({ name }),
  })
}

export function updateDocumentMeta(
  documentId: number,
  categoryId: number | null,
  tagIds: number[],
): Promise<AuthResult<DocumentItem>> {
  return authed<DocumentItem>(`/api/documents/${documentId}/meta`, {
    method: 'PATCH',
    body: JSON.stringify({ category_id: categoryId, tag_ids: tagIds }),
  })
}

export function previewDocument(documentId: number): Promise<AuthResult<{ text: string; kind?: string }>> {
  return authed<{ text: string; kind?: string }>(`/api/documents/${documentId}/preview`)
}

export function listVersions(
  id: number,
): Promise<AuthResult<{ version_number: number; size_bytes: number; current: boolean }[]>> {
  return authed(`/api/documents/${id}/versions`)
}

export function searchVersion(id: number, version: number): Promise<AuthResult<{ ok: boolean }>> {
  return authed(`/api/documents/${id}/versions/${version}/search`, { method: 'POST' })
}

export function rollbackIndex(id: number): Promise<AuthResult<{ ok: boolean; count: number }>> {
  return authed(`/api/knowledge-bases/${id}/rollback`, { method: 'POST' })
}

export function uploadLogo(file: File): Promise<AuthResult<{ ok: boolean }>> {
  const body = new FormData()
  body.set('file', file)
  return authed('/api/admin/logo', { method: 'POST', body }, false)
}

export type RecycleDocument = {
  id: number
  knowledge_base_id: number
  original_filename: string
  deleted_at: string
}

export function listRecycle(): Promise<AuthResult<{ purged: number; documents: RecycleDocument[]; libraries: { id: number; name: string; deleted_at: string }[] }>> {
  return authed('/api/admin/recycle')
}

export function restoreKnowledge(id: number): Promise<AuthResult<KnowledgeBase>> {
  return authed<KnowledgeBase>(`/api/knowledge-bases/${id}/restore`, { method: 'POST' })
}

export function purgeKnowledge(id: number): Promise<AuthResult<null>> {
  return authed<null>(`/api/knowledge-bases/${id}/permanent`, { method: 'DELETE' })
}

export function restoreDocument(documentId: number): Promise<AuthResult<DocumentItem>> {
  return authed<DocumentItem>(`/api/documents/${documentId}/restore`, { method: 'POST' })
}

export function purgeDocument(documentId: number): Promise<AuthResult<null>> {
  return authed<null>(`/api/documents/${documentId}/permanent`, { method: 'DELETE' })
}

export function ingestDocument(documentId: number): Promise<AuthResult<DocumentItem>> {
  return authed<DocumentItem>(`/api/documents/${documentId}/ingest`, { method: 'POST' })
}

export function deleteDocument(documentId: number): Promise<AuthResult<null>> {
  return authed<null>(`/api/documents/${documentId}`, { method: 'DELETE' })
}

export function listConversations(deleted = false): Promise<AuthResult<Conversation[]>> {
  return authed<Conversation[]>(deleted ? '/api/conversations?deleted=true' : '/api/conversations')
}

export function restoreConversation(id: number): Promise<AuthResult<Conversation>> {
  return authed<Conversation>(`/api/conversations/${id}/restore`, { method: 'POST' })
}

export function createConversation(knowledgeBaseId: number): Promise<AuthResult<Conversation>> {
  return authed<Conversation>('/api/conversations', {
    method: 'POST',
    body: JSON.stringify({ knowledge_base_id: knowledgeBaseId }),
  })
}

export function getConversation(id: number): Promise<AuthResult<ConversationDetail>> {
  return authed<ConversationDetail>(`/api/conversations/${id}`)
}

export type StreamOutcome =
  | { ok: true; citations: Citation[]; messageId: number | null }
  | { ok: false; stopped: true }
  | { ok: false; stopped: false; status: number | null; message: string }

export function streamReply(
  conversationId: number,
  content: string,
  onDelta: (piece: string) => void,
  signal: AbortSignal,
): Promise<StreamOutcome> {
  return readStream(
    `/api/conversations/${conversationId}/messages`,
    { method: 'POST', body: JSON.stringify({ content }) },
    onDelta,
    signal,
  )
}

export function regenerateReply(
  conversationId: number,
  onDelta: (piece: string) => void,
  signal: AbortSignal,
): Promise<StreamOutcome> {
  return readStream(
    `/api/conversations/${conversationId}/regenerate`,
    { method: 'POST' },
    onDelta,
    signal,
  )
}

export function saveFeedback(
  messageId: number,
  vote: 'up' | 'down',
  reason?: string,
): Promise<AuthResult<{ vote: string }>> {
  return authed<{ vote: string }>(`/api/messages/${messageId}/feedback`, {
    method: 'POST',
    body: JSON.stringify({ vote, reason: reason || null }),
  })
}

export function updateConversation(
  id: number,
  body: { title?: string; pinned?: boolean; favorite?: boolean },
): Promise<AuthResult<Conversation>> {
  return authed<Conversation>(`/api/conversations/${id}`, {
    method: 'PATCH',
    body: JSON.stringify(body),
  })
}

export function deleteConversation(id: number): Promise<AuthResult<null>> {
  return authed<null>(`/api/conversations/${id}`, { method: 'DELETE' })
}

export async function exportConversation(id: number, title: string): Promise<AuthResult<null>> {
  const token = getToken()
  try {
    const response = await fetch(`/api/conversations/${id}/export`, {
      headers: { Authorization: `Bearer ${token ?? ''}` },
    })
    if (!response.ok) {
      const body = await response.json().catch(() => null)
      return { ok: false, status: response.status, message: messageFromBody(body, response.status) }
    }
    const blob = await response.blob()
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `${title || 'conversation'}.md`
    link.click()
    URL.revokeObjectURL(url)
    return { ok: true, data: null }
  } catch {
    return { ok: false, status: null, message: '无法连接后端。请确认 127.0.0.1:8000 已启动，并且前端使用 npm run dev。' }
  }
}

export type OverviewBody = {
  knowledge_bases: number
  documents: number
  answers: number
  pending_tasks: number
  trend: { label: string; value: number }[]
  hot_questions: string[]
  activities: string[]
  failed: { filename: string; knowledge_base: string }[]
  llm: string
  celery: string
}

export function getOverview(): Promise<AuthResult<OverviewBody>> {
  return authed<OverviewBody>('/api/admin/overview')
}

export type AdminUser = {
  id: number
  email: string
  role: string
  disabled: boolean
  access_limited: boolean
  last_login_at: string | null
}

export function listUsers(): Promise<AuthResult<AdminUser[]>> {
  return authed<AdminUser[]>('/api/admin/users')
}

export function createUser(body: {
  email: string
  password: string
  role: string
  access_limited: boolean
}): Promise<AuthResult<AdminUser>> {
  return authed<AdminUser>('/api/admin/users', { method: 'POST', body: JSON.stringify(body) })
}

export function patchUser(
  id: number,
  body: { role?: string; disabled?: boolean; access_limited?: boolean },
): Promise<AuthResult<AdminUser>> {
  return authed<AdminUser>(`/api/admin/users/${id}`, { method: 'PATCH', body: JSON.stringify(body) })
}

export function resetUserPassword(id: number, password: string): Promise<AuthResult<{ ok: boolean }>> {
  return authed<{ ok: boolean }>(`/api/admin/users/${id}/password`, {
    method: 'POST',
    body: JSON.stringify({ password }),
  })
}

export function forceLogout(id: number): Promise<AuthResult<{ ok: boolean }>> {
  return authed<{ ok: boolean }>(`/api/admin/users/${id}/logout`, { method: 'POST' })
}

export type Grant = {
  id: number
  knowledge_base_id: number
  can_manage: boolean
  can_download: boolean
}

export function listGrants(userId: number): Promise<AuthResult<Grant[]>> {
  return authed<Grant[]>(`/api/admin/users/${userId}/grants`)
}

export function saveGrant(
  userId: number,
  body: { knowledge_base_id: number; can_manage: boolean; can_download: boolean },
): Promise<AuthResult<Grant>> {
  return authed<Grant>(`/api/admin/users/${userId}/grants`, { method: 'POST', body: JSON.stringify(body) })
}

export function deleteGrant(id: number): Promise<AuthResult<null>> {
  return authed<null>(`/api/admin/grants/${id}`, { method: 'DELETE' })
}

export type NoticeItem = {
  id: number
  title: string
  body: string
  read: boolean
  created_at: string
}

export function listNotices(): Promise<AuthResult<{ unread: number; items: NoticeItem[] }>> {
  return authed<{ unread: number; items: NoticeItem[] }>('/api/notifications')
}

export function readAllNotices(): Promise<AuthResult<{ ok: boolean }>> {
  return authed<{ ok: boolean }>('/api/notifications/read-all', { method: 'POST' })
}

export type QaRow = {
  message_id: number
  question: string
  answer: string
  citations: Citation[]
  retrieval: string
  score: string
  rewrite?: string
  reranker?: string
  vector_count?: number
  keyword_count?: number
  vote: string
  reason: string | null
  status: string
  note: string
  document_hint: string
  knowledge_base_id: number
  created_at: string
}

export function listQa(): Promise<AuthResult<QaRow[]>> {
  return authed<QaRow[]>('/api/admin/qa')
}

export function updateQa(
  messageId: number,
  body: { status: string; note: string; document_hint: string },
): Promise<AuthResult<{ ok: boolean }>> {
  return authed<{ ok: boolean }>(`/api/admin/qa/${messageId}`, { method: 'PATCH', body: JSON.stringify(body) })
}

export type TaskBody = {
  celery: string
  queue_depth: number
  note: string
  counts: { uploaded: number; ready: number; failed: number }
  items: { id: number; filename: string; knowledge_base: string; status: string; created_at: string }[]
  jobs: { id: number; filename: string; knowledge_base: string; stage: string; detail: string | null; created_at: string }[]
}

export function getTasks(): Promise<AuthResult<TaskBody>> {
  return authed<TaskBody>('/api/admin/tasks')
}

export type MonitorBody = {
  process: { since: string; requests: number; errors: number; error_rate: number; average_ms: number; recent_errors: { path: string; status: number; message: string }[] }
  postgres: { configured: boolean; connected: boolean; status: string }
  redis: { configured: boolean; connected: boolean; status: string }
  celery: string
  llm: string
  llm_usage: { calls: number; failures: number; average_ms: number; tokens: number }
  host?: { cpu: number | string; memory: number | string; disk_percent: number | null }
  alerts?: { id: number; metric: string; value: string; threshold: string; status: string }[]
  cost?: string
  documents: { uploaded: number; ready: number; failed: number }
}

export function getMonitor(): Promise<AuthResult<MonitorBody>> {
  return authed<MonitorBody>('/api/admin/monitor')
}

export type SettingsBody = {
  system_name: string
  language: string
  timezone: string
  max_upload_bytes: string
  recycle_days: string
  login_fail_threshold: string
  login_lock_minutes: string
  session_minutes: string
  ingest_concurrency: string
  top_k?: string
  chunk_size?: string
  chunk_overlap?: string
  similarity_min?: string
  context_turns?: string
  cache_ttl?: string
  allowed_suffixes?: string
  rewrite_enabled?: string
  semantic_cache?: string
  rerank_base_url?: string
  rerank_model?: string
  webhook_enabled?: string
  webhook_url?: string
  price_per_1k?: string
  backup_interval_hours?: string
  alert_disk?: string
  maintenance: string
  llm_base_url: string
  llm_model: string
  embedding_model: string
  llm_api_key_set: boolean
  llm_api_key_last4: string
  env_upload_bytes: number
  ingest_note: string
  celery: string
}

export function getSettings(): Promise<AuthResult<SettingsBody>> {
  return authed<SettingsBody>('/api/admin/settings')
}

export function saveSettings(body: Record<string, string | number | boolean>): Promise<AuthResult<SettingsBody>> {
  return authed<SettingsBody>('/api/admin/settings', { method: 'PUT', body: JSON.stringify(body) })
}

export type AuditRow = {
  id: number
  actor_id: number | null
  action: string
  summary: string
  ip: string | null
  created_at: string
}

export function listAudit(): Promise<AuthResult<AuditRow[]>> {
  return authed<AuditRow[]>('/api/admin/audit')
}

export type BackupRow = {
  id: number
  status: string
  size_bytes: number
  detail: string
  created_at: string
}

export function listBackups(): Promise<AuthResult<BackupRow[]>> {
  return authed<BackupRow[]>('/api/admin/backups')
}

export function createBackup(): Promise<AuthResult<BackupRow>> {
  return authed<BackupRow>('/api/admin/backups', { method: 'POST' })
}

export function restoreBackup(id: number, confirm: string): Promise<AuthResult<{ detail: string }>> {
  return authed<{ detail: string }>(`/api/admin/backups/${id}/restore`, {
    method: 'POST',
    body: JSON.stringify({ confirm }),
  })
}

export async function downloadExport(kind: string, fileFormat = 'csv'): Promise<AuthResult<null>> {
  const token = getToken()
  try {
    const response = await fetch(`/api/admin/exports/${kind}?file_format=${fileFormat}`, {
      headers: { Authorization: `Bearer ${token ?? ''}` },
    })
    if (!response.ok) {
      const body = await response.json().catch(() => null)
      return { ok: false, status: response.status, message: messageFromBody(body, response.status) }
    }
    const blob = await response.blob()
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = fileFormat === 'xls' ? `${kind}.xls` : `${kind}.csv`
    link.click()
    URL.revokeObjectURL(url)
    return { ok: true, data: null }
  } catch {
    return { ok: false, status: null, message: '无法连接后端。请确认 127.0.0.1:8000 已启动，并且前端使用 npm run dev。' }
  }
}

async function readStream(
  url: string,
  init: RequestInit,
  onDelta: (piece: string) => void,
  signal: AbortSignal,
): Promise<StreamOutcome> {
  const token = getToken()
  try {
    const response = await fetch(url, {
      ...init,
      signal,
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token ?? ''}`,
      },
    })
    if (!response.ok) {
      const body = await response.json().catch(() => null)
      return { ok: false, stopped: false, status: response.status, message: messageFromBody(body, response.status) }
    }
    const reader = response.body?.getReader()
    if (!reader) {
      return { ok: false, stopped: false, status: response.status, message: '后端没有返回流式内容' }
    }
    const decoder = new TextDecoder()
    let buffer = ''
    let citations: Citation[] = []
    let messageId: number | null = null
    while (true) {
      const step = await reader.read()
      if (step.done) {
        break
      }
      buffer += decoder.decode(step.value, { stream: true })
      const parts = buffer.split('\n\n')
      buffer = parts.pop() ?? ''
      for (const part of parts) {
        const parsed = readEvent(part)
        if (parsed === null) {
          continue
        }
        if (parsed.error) {
          return { ok: false, stopped: false, status: response.status, message: parsed.error }
        }
        if (parsed.delta) {
          onDelta(parsed.delta)
        }
        if (parsed.done) {
          citations = parsed.citations
          messageId = parsed.messageId
        }
      }
    }
    return { ok: true, citations, messageId }
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') {
      return { ok: false, stopped: true }
    }
    return {
      ok: false,
      stopped: false,
      status: null,
      message: '无法连接后端。请确认 127.0.0.1:8000 已启动，并且前端使用 npm run dev。',
    }
  }
}

function readEvent(part: string): {
  delta?: string
  done?: boolean
  citations: Citation[]
  messageId: number | null
  error?: string
} | null {
  const line = part
    .split('\n')
    .find((item) => item.startsWith('data:'))
  if (!line) {
    return null
  }
  try {
    const body = JSON.parse(line.slice('data:'.length).trim()) as {
      delta?: string
      done?: boolean
      citations?: Citation[]
      message_id?: number
      error?: string
    }
    return {
      delta: body.delta,
      done: body.done,
      citations: body.citations ?? [],
      messageId: typeof body.message_id === 'number' ? body.message_id : null,
      error: body.error,
    }
  } catch {
    return null
  }
}
