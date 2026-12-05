import { useEffect, useRef, useState } from 'react'
import type { FormEvent, KeyboardEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  createConversation,
  deleteConversation,
  exportConversation,
  getConversation,
  listConversations,
  listKnowledgeBases,
  restoreConversation,
  regenerateReply,
  saveFeedback,
  streamReply,
  updateConversation,
  type Citation,
  type Conversation,
  type KnowledgeBase,
  type StreamOutcome,
} from '../../api.ts'
import { clearToken } from '../../auth.ts'
import { fill, useLang, type Copy } from '../../i18n.tsx'
import { MarkdownView } from './markdown.tsx'
import './chat.css'

type Bubble = {
  id: number | null
  role: string
  content: string
  citations: Citation[] | null
  vote: 'up' | 'down' | null
}

type StreamStatus = 'idle' | 'retrieving' | 'generating' | 'done' | 'failed' | 'stopped'

type OpenSource = {
  citation: Citation
  knowledgeBaseName: string
}

export function ChatPage() {
  const navigate = useNavigate()
  const { copy } = useLang()
  const bottomRef = useRef<HTMLDivElement | null>(null)
  const abortRef = useRef<AbortController | null>(null)
  const [libraries, setLibraries] = useState<KnowledgeBase[]>([])
  const [knowledgeBaseId, setKnowledgeBaseId] = useState<number | null>(null)
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [deletedChats, setDeletedChats] = useState<Conversation[]>([])
  const [showRecycle, setShowRecycle] = useState(false)
  const [conversationId, setConversationId] = useState<number | null>(null)
  const [messages, setMessages] = useState<Bubble[]>([])
  const [draft, setDraft] = useState('')
  const [query, setQuery] = useState('')
  const [message, setMessage] = useState('')
  const [pending, setPending] = useState(false)
  const [status, setStatus] = useState<StreamStatus>('idle')
  const [source, setSource] = useState<OpenSource | null>(null)

  useEffect(() => {
    let active = true
    void listKnowledgeBases().then((result) => {
      if (!active) {
        return
      }
      if (!result.ok) {
        if (result.status === 401) {
          clearToken()
          navigate('/login', { replace: true })
        } else {
          setMessage(result.message)
        }
        return
      }
      setLibraries(result.data)
      setKnowledgeBaseId((current) => current ?? result.data[0]?.id ?? null)
    })
    void listConversations().then((result) => {
      if (active && result.ok) {
        setConversations(result.data)
      }
    })
    void listConversations(true).then((result) => {
      if (active && result.ok) {
        setDeletedChats(result.data)
      }
    })
    return () => {
      active = false
    }
  }, [navigate])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ block: 'end' })
  }, [messages, status])

  async function refreshConversations() {
    const [live, gone] = await Promise.all([listConversations(), listConversations(true)])
    if (live.ok) {
      setConversations(live.data)
    }
    if (gone.ok) {
      setDeletedChats(gone.data)
    }
  }

  function libraryName(id: number | null): string {
    if (id === null) {
      return copy.libraryUnset
    }
    return libraries.find((item) => item.id === id)?.name ?? fill(copy.libraryNumber, { id })
  }

  async function openConversation(id: number) {
    const result = await getConversation(id)
    if (!result.ok) {
      setMessage(result.message)
      return
    }
    setConversationId(result.data.id)
    setKnowledgeBaseId(result.data.knowledge_base_id)
    setMessages(
      result.data.messages.map((item) => ({
        id: item.id,
        role: item.role,
        content: item.content,
        citations: item.citations,
        vote: item.vote === 'up' || item.vote === 'down' ? item.vote : null,
      })),
    )
    setSource(null)
    setStatus('idle')
    setMessage('')
  }

  async function startConversation() {
    if (knowledgeBaseId === null) {
      setMessage(copy.pickLibraryFirst)
      return
    }
    setPending(true)
    const result = await createConversation(knowledgeBaseId)
    setPending(false)
    if (!result.ok) {
      setMessage(result.message)
      return
    }
    setConversationId(result.data.id)
    setMessages([])
    setSource(null)
    setStatus('idle')
    setMessage('')
    await refreshConversations()
  }

  async function onSend(event: FormEvent) {
    event.preventDefault()
    if (conversationId === null) {
      setMessage(copy.startChatFirst)
      return
    }
    const content = draft.trim()
    if (!content) {
      return
    }
    setDraft('')
    setPending(true)
    setStatus('retrieving')
    setSource(null)
    setMessage('')
    setMessages((current) => [
      ...current,
      { id: null, role: 'user', content, citations: null, vote: null },
      { id: null, role: 'assistant', content: '', citations: null, vote: null },
    ])
    const controller = new AbortController()
    abortRef.current = controller
    const result = await streamReply(conversationId, content, appendDelta, controller.signal)
    finishStream(result)
  }

  function appendDelta(piece: string) {
    setStatus('generating')
    setMessages((current) => {
      const next = [...current]
      const last = next[next.length - 1]
      if (last && last.role === 'assistant') {
        next[next.length - 1] = { ...last, content: last.content + piece }
      }
      return next
    })
  }

  function finishStream(result: StreamOutcome) {
    setPending(false)
    abortRef.current = null
    if (!result.ok) {
      if (result.stopped) {
        setStatus('stopped')
        return
      }
      setStatus('failed')
      setMessage(result.message)
      return
    }
    setStatus('done')
    setMessages((current) => {
      const next = [...current]
      const last = next[next.length - 1]
      if (last && last.role === 'assistant') {
        next[next.length - 1] = { ...last, citations: result.citations, id: result.messageId }
      }
      return next
    })
    void refreshConversations()
  }

  function stop() {
    abortRef.current?.abort()
  }

  async function onRegenerate() {
    if (conversationId === null || pending) {
      return
    }
    setPending(true)
    setStatus('retrieving')
    setSource(null)
    setMessage('')
    setMessages((current) => {
      const next = [...current]
      const last = next[next.length - 1]
      if (last && last.role === 'assistant') {
        next[next.length - 1] = { id: null, role: 'assistant', content: '', citations: null, vote: null }
      } else {
        next.push({ id: null, role: 'assistant', content: '', citations: null, vote: null })
      }
      return next
    })
    const controller = new AbortController()
    abortRef.current = controller
    const result = await regenerateReply(conversationId, appendDelta, controller.signal)
    finishStream(result)
  }

  async function onVote(index: number, vote: 'up' | 'down') {
    const bubble = messages[index]
    if (!bubble?.id) {
      return
    }
    let reason: string | undefined
    if (vote === 'down') {
      const entered = window.prompt(copy.reasonPrompt)
      if (entered === null) {
        return
      }
      reason = entered.trim()
    }
    const result = await saveFeedback(bubble.id, vote, reason)
    if (!result.ok) {
      setMessage(result.message)
      return
    }
    setMessages((current) =>
      current.map((item, itemIndex) => (itemIndex === index ? { ...item, vote } : item)),
    )
  }

  function onDraftKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault()
      event.currentTarget.form?.requestSubmit()
    }
  }

  function openSource(citation: Citation) {
    setSource({ citation, knowledgeBaseName: libraryName(knowledgeBaseId) })
  }

  const keyword = query.trim()
  const visibleConversations = conversations.filter((item) => {
    if (item.knowledge_base_id !== knowledgeBaseId) {
      return false
    }
    if (!keyword) {
      return true
    }
    return item.title.includes(keyword)
  })

  return (
    <section className={source ? 'desk desk-open' : 'desk'}>
      <aside className="desk-history">
        <div className="desk-history-head">
          <h1>{copy.chatTitle}</h1>
          <p>{copy.chatLead}</p>
          <label>
            {copy.library}
            <select
              value={knowledgeBaseId ?? ''}
              onChange={(event) => {
                setKnowledgeBaseId(Number(event.target.value))
                setConversationId(null)
                setMessages([])
                setSource(null)
                setStatus('idle')
              }}
            >
              {libraries.length === 0 ? <option value="">{copy.noLibrary}</option> : null}
              {libraries.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </select>
          </label>
          <button
            className="primary"
            type="button"
            disabled={pending || knowledgeBaseId === null}
            onClick={() => void startConversation()}
          >
            {copy.newChat}
          </button>
          <button type="button" onClick={() => setShowRecycle((current) => !current)}>
            {copy.recycleTitle}
          </button>
          <label>
            {copy.searchChat}
            <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder={copy.byTitle} />
          </label>
        </div>
        <div className="desk-list">
          {showRecycle
            ? deletedChats.map((item) => (
                <button
                  className="conversation"
                  type="button"
                  key={item.id}
                  onClick={() =>
                    void restoreConversation(item.id).then((result) => {
                      setMessage(result.ok ? copy.saved : result.message)
                      if (result.ok) {
                        setShowRecycle(false)
                        void refreshConversations()
                      }
                    })
                  }
                >
                  {`${copy.restoreDoc} · ${item.title}`}
                </button>
              ))
            : null}
          {showRecycle && deletedChats.length === 0 ? <p className="desk-empty">{copy.noRecycle}</p> : null}
          {!showRecycle && visibleConversations.length === 0 ? <p className="desk-empty">{copy.noChats}</p> : null}
          {!showRecycle && visibleConversations.map((item) => (
            <button
              className={item.id === conversationId ? 'conversation active' : 'conversation'}
              type="button"
              key={item.id}
              onClick={() => void openConversation(item.id)}
            >
              {(item.pinned ? `${copy.pinned} · ` : '') + (item.favorite ? `${copy.favorite} · ` : '') + item.title}
            </button>
          ))}
        </div>
      </aside>

      <div className="desk-thread">
        <p className="desk-status" aria-live="polite">
          {statusText(status, copy)}
        </p>
        {conversationId !== null ? (
          <div className="answer-actions">
            <button
              type="button"
              onClick={() => {
                const current = conversations.find((item) => item.id === conversationId)
                const title = window.prompt(copy.renamePrompt, current?.title ?? '')
                if (!title || !title.trim()) {
                  return
                }
                void updateConversation(conversationId, { title: title.trim() }).then(() => refreshConversations())
              }}
            >
              {copy.rename}
            </button>
            <button
              type="button"
              onClick={() => {
                const current = conversations.find((item) => item.id === conversationId)
                void updateConversation(conversationId, { pinned: !current?.pinned }).then(() => refreshConversations())
              }}
            >
              {copy.pinned}
            </button>
            <button
              type="button"
              onClick={() => {
                const current = conversations.find((item) => item.id === conversationId)
                void updateConversation(conversationId, { favorite: !current?.favorite }).then(() => refreshConversations())
              }}
            >
              {copy.favorite}
            </button>
            <button
              type="button"
              onClick={() => {
                const current = conversations.find((item) => item.id === conversationId)
                void exportConversation(conversationId, current?.title ?? 'conversation')
              }}
            >
              {copy.exportChat}
            </button>
            <button
              type="button"
              onClick={() => {
                if (!window.confirm(copy.deleteChatAsk)) {
                  return
                }
                void deleteConversation(conversationId).then(() => {
                  setConversationId(null)
                  setMessages([])
                  void refreshConversations()
                })
              }}
            >
              {copy.delete}
            </button>
          </div>
        ) : null}
        {message ? <p className="form-message">{message}</p> : null}
        <div className="desk-log">
          {conversationId === null ? <p className="desk-empty">{copy.pickChat}</p> : null}
          {messages.map((item, index) => (
            <article className={`bubble bubble-${item.role}`} key={`${item.role}-${item.id ?? index}`}>
              {item.role === 'assistant' ? (
                item.content ? (
                  <MarkdownView text={item.content} />
                ) : (
                  <p>{status === 'retrieving' && index === messages.length - 1 ? copy.retrieving : ''}</p>
                )
              ) : (
                <p>{item.content}</p>
              )}
              {item.role === 'assistant' && item.citations && item.citations.length > 0 ? (
                <div className="source-links">
                  {item.citations.map((citation, citationIndex) => (
                    <button type="button" key={`${citation.chunk_id}-${citationIndex}`} onClick={() => openSource(citation)}>
                      {citationIndex + 1} {citation.filename}
                    </button>
                  ))}
                </div>
              ) : null}
              {item.role === 'assistant' && item.citations && item.citations.length === 0 ? (
                <p className="source-missing">{copy.noCitations}</p>
              ) : null}
              {item.role === 'assistant' && item.id && !pending ? (
                <div className="answer-actions">
                  {index === messages.length - 1 ? (
                    <button type="button" onClick={() => void onRegenerate()}>
                      {copy.regenerate}
                    </button>
                  ) : null}
                  <button type="button" aria-pressed={item.vote === 'up'} onClick={() => void onVote(index, 'up')}>
                    {copy.useful}
                  </button>
                  <button type="button" aria-pressed={item.vote === 'down'} onClick={() => void onVote(index, 'down')}>
                    {copy.useless}
                  </button>
                </div>
              ) : null}
            </article>
          ))}
          <div ref={bottomRef} />
        </div>
        <form className="chat-composer" onSubmit={(event) => void onSend(event)}>
          <label className="chat-composer-field">
            <span className="visually-hidden">{copy.questionLabel}</span>
            <textarea
              value={draft}
              placeholder={copy.askPlaceholder}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={onDraftKeyDown}
              rows={2}
              maxLength={2000}
              disabled={conversationId === null || pending}
            />
          </label>
          {pending ? (
            <button type="button" onClick={stop}>
              {copy.stop}
            </button>
          ) : (
            <button className="primary" type="submit" disabled={conversationId === null}>
              {copy.send}
            </button>
          )}
        </form>
      </div>

      {source ? (
        <aside className="desk-source">
          <div className="desk-source-head">
            <h2>{copy.sources}</h2>
            <button type="button" onClick={() => setSource(null)}>
              {copy.close}
            </button>
          </div>
          <p className="source-label">{copy.sourceDoc}</p>
          <p>{source.citation.filename}</p>
          <p className="source-label">{copy.library}</p>
          <p>{source.knowledgeBaseName}</p>
          <p className="source-label">{copy.sourceText}</p>
          <blockquote>{source.citation.text}</blockquote>
          <p className="source-missing">
            {source.citation.page ? `${copy.pageLabel} ${source.citation.page}` : copy.noPage}
          </p>
          <p className="source-missing">
            {source.citation.score == null ? copy.scoreMissing : source.citation.score}
          </p>
        </aside>
      ) : null}
    </section>
  )
}

function statusText(status: StreamStatus, copy: Copy): string {
  if (status === 'retrieving') {
    return copy.statusRetrieving
  }
  if (status === 'generating') {
    return copy.statusGenerating
  }
  if (status === 'done') {
    return copy.statusDone
  }
  if (status === 'failed') {
    return copy.statusFailedStream
  }
  if (status === 'stopped') {
    return copy.statusStopped
  }
  return copy.statusIdle
}
