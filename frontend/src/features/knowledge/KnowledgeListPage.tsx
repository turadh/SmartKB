import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { createKnowledgeBase, deleteKnowledgeBase, libraryImpact, setLibraryEnabled } from '../../api.ts'
import { clearToken } from '../../auth.ts'
import { PageHeader } from '../../components/PageHeader.tsx'
import { fill, useLang } from '../../i18n.tsx'
import { loadKnowledgeRows, type KnowledgeRow } from '../../data/libraries.ts'
import { formatDateTime } from './format.ts'
import './knowledge.css'

export function KnowledgeListPage() {
  const navigate = useNavigate()
  const [items, setItems] = useState<KnowledgeRow[]>([])
  const [query, setQuery] = useState('')
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [message, setMessage] = useState('')
  const [pending, setPending] = useState(false)
  const { lang, copy } = useLang()

  async function load() {
    const result = await loadKnowledgeRows()
    if (!result.ok) {
      if (result.status === 401) {
        clearToken()
        navigate('/login', { replace: true })
        return
      }
      setMessage(result.message)
      return
    }
    setItems(result.data)
  }

  useEffect(() => {
    let active = true
    void loadKnowledgeRows().then((result) => {
      if (!active) {
        return
      }
      if (!result.ok) {
        if (result.status === 401) {
          clearToken()
          navigate('/login', { replace: true })
          return
        }
        setMessage(result.message)
        return
      }
      setItems(result.data)
    })
    return () => {
      active = false
    }
  }, [navigate])

  async function onCreate(event: FormEvent) {
    event.preventDefault()
    setPending(true)
    setMessage('')
    const result = await createKnowledgeBase(name, description)
    setPending(false)
    if (!result.ok) {
      setMessage(result.message)
      return
    }
    setName('')
    setDescription('')
    await load()
  }

  async function onToggle(item: KnowledgeRow) {
    const result = await setLibraryEnabled(item.id, !item.enabled)
    setMessage(result.ok ? copy.saved : result.message)
    if (result.ok) {
      await load()
    }
  }

  async function onDelete(item: KnowledgeRow) {
    const impact = await libraryImpact(item.id)
    const detail = impact.ok ? fill(copy.deleteImpact, impact.data) : ''
    if (!window.confirm(`${fill(copy.deleteLibrary, { name: item.name })}\n${detail}`)) {
      return
    }
    const result = await deleteKnowledgeBase(item.id)
    if (!result.ok) {
      setMessage(result.message)
      return
    }
    await load()
  }

  const keyword = query.trim()
  const visible = items.filter((item) => {
    if (!keyword) {
      return true
    }
    return item.name.includes(keyword) || (item.description ?? '').includes(keyword)
  })

  return (
    <section>
      <PageHeader title={copy.knowledge} trail={`${copy.productName} / ${copy.adminHome} / ${copy.knowledge}`} />
      <p className="scope-note">{copy.categoriesNote}</p>
      {message ? <p className="form-message">{message}</p> : null}

      <form className="library-panel" onSubmit={(event) => void onCreate(event)}>
        <h2>{copy.newLibrary}</h2>
        <div className="toolbar">
          <label>
            {copy.name}
            <input value={name} onChange={(event) => setName(event.target.value)} required maxLength={100} />
          </label>
          <label>
            {copy.description}
            <input value={description} onChange={(event) => setDescription(event.target.value)} maxLength={2000} />
          </label>
          <button className="primary" type="submit" disabled={pending}>
            {pending ? copy.creating : copy.createLibrary}
          </button>
        </div>
      </form>

      <div className="toolbar">
        <label>
          {copy.searchLibrary}
          <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder={copy.searchLibraryHint} />
        </label>
      </div>

      <div className="table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th>{copy.name}</th>
              <th>{copy.description}</th>
              <th>{copy.docCountCol}</th>
              <th>{copy.updatedAt}</th>
              <th>{copy.actions}</th>
            </tr>
          </thead>
          <tbody>
            {visible.length === 0 ? (
              <tr>
                <td className="empty-row" colSpan={5}>
                  {items.length === 0 ? copy.noLibraries : copy.noLibraryMatch}
                </td>
              </tr>
            ) : null}
            {visible.map((item) => (
              <tr key={item.id}>
                <td>
                  <Link to={`/admin/knowledge/${item.id}`}>{item.name}</Link>
                  {item.enabled === false ? ` (${copy.libraryOff})` : ''}
                </td>
                <td>{item.description || copy.noDescription}</td>
                <td>
                  {item.documentCount === null ? (
                    '—'
                  ) : (
                    <Link to={`/admin/documents?kb=${item.id}`}>{item.documentCount}</Link>
                  )}
                </td>
                <td>{formatDateTime(item.updated_at, lang)}</td>
                <td>
                  <div className="table-actions">
                    <button type="button" onClick={() => void onToggle(item)}>
                      {item.enabled === false ? copy.enableLibrary : copy.disableLibrary}
                    </button>
                    <button className="danger" type="button" onClick={() => void onDelete(item)}>
                      {copy.delete}
                    </button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}
