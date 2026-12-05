import { useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { listRecycle, purgeDocument, purgeKnowledge, restoreDocument, restoreKnowledge, type RecycleDocument } from '../../api.ts'
import { clearToken } from '../../auth.ts'
import { PageHeader } from '../../components/PageHeader.tsx'
import { loadAllDocuments, type ListedDocument } from '../../data/libraries.ts'
import { useLang } from '../../i18n.tsx'
import { documentStatus, formatBytes, formatDateTime } from './format.ts'
import './knowledge.css'

export function DocumentListPage() {
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const [rows, setRows] = useState<ListedDocument[]>([])
  const [query, setQuery] = useState('')
  const [message, setMessage] = useState('')
  const [recycle, setRecycle] = useState<RecycleDocument[]>([])
  const [libraries, setLibraries] = useState<{ id: number; name: string }[]>([])
  const selectedBase = params.get('kb') ?? ''
  const { lang, copy } = useLang()

  function loadRecycle() {
    void listRecycle().then((result) => {
      if (result.ok) {
        setRecycle(result.data.documents)
        setLibraries(result.data.libraries ?? [])
      }
    })
  }

  useEffect(() => {
    let active = true
    loadRecycle()
    void loadAllDocuments().then((result) => {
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
      setRows(result.data)
    })
    return () => {
      active = false
    }
  }, [navigate])

  const bases = new Map<number, string>()
  for (const row of rows) {
    bases.set(row.knowledge_base_id, row.knowledgeBaseName)
  }
  const keyword = query.trim()
  const visible = rows.filter((row) => {
    if (selectedBase && String(row.knowledge_base_id) !== selectedBase) {
      return false
    }
    if (!keyword) {
      return true
    }
    return row.original_filename.includes(keyword) || row.knowledgeBaseName.includes(keyword)
  })

  function onBaseChange(value: string) {
    if (value) {
      setParams({ kb: value })
      return
    }
    setParams({})
  }

  return (
    <section>
      <PageHeader title={copy.documents} trail={`${copy.productName} / ${copy.adminHome} / ${copy.documents}`} />
      <p className="scope-note">{copy.docScope}</p>
      {message ? <p className="form-message">{message}</p> : null}
      <div className="toolbar">
        <label>
          {copy.searchDocs}
          <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder={copy.searchDocsHint} />
        </label>
        <label>
          {copy.belongsTo}
          <select value={selectedBase} onChange={(event) => onBaseChange(event.target.value)}>
            <option value="">{copy.allLibraries}</option>
            {[...bases.entries()].map(([id, name]) => (
              <option key={id} value={id}>
                {name}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div className="table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th>{copy.filename}</th>
              <th>{copy.library}</th>
              <th>{copy.status}</th>
              <th>{copy.size}</th>
              <th>{copy.uploadedAt}</th>
            </tr>
          </thead>
          <tbody>
            {visible.length === 0 ? (
              <tr>
                <td className="empty-row" colSpan={5}>
                  {rows.length === 0 ? copy.noDocs : copy.noDocMatch}
                </td>
              </tr>
            ) : null}
            {visible.map((item) => (
              <tr key={item.id}>
                <td>
                  <Link to={`/admin/knowledge/${item.knowledge_base_id}`}>{item.original_filename}</Link>
                </td>
                <td>{item.knowledgeBaseName}</td>
                <td>
                  <span className={`status status-${item.status}`}>
                    {documentStatus(item.status, copy)}
                  </span>
                </td>
                <td>{formatBytes(item.size_bytes, copy.bytes)}</td>
                <td>{formatDateTime(item.created_at, lang)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="library-panel">
        <h2>{copy.recycleTitle}</h2>
        {recycle.length === 0 && libraries.length === 0 ? <p className="scope-note">{copy.noRecycle}</p> : null}
        {libraries.map((item) => (
          <div className="table-actions" key={`kb-${item.id}`}>
            <span>{item.name}</span>
            <button type="button" onClick={() => void restoreKnowledge(item.id).then(() => loadRecycle())}>
              {copy.restoreDoc}
            </button>
            <button className="danger" type="button" onClick={() => void purgeKnowledge(item.id).then(() => loadRecycle())}>
              {copy.purgeDoc}
            </button>
          </div>
        ))}
        {recycle.map((item) => (
          <div className="table-actions" key={item.id}>
            <span>{item.original_filename}</span>
            <button
              type="button"
              onClick={() =>
                void restoreDocument(item.id).then((result) => {
                  setMessage(result.ok ? copy.saved : result.message)
                  loadRecycle()
                })
              }
            >
              {copy.restoreDoc}
            </button>
            <button
              className="danger"
              type="button"
              onClick={() =>
                void purgeDocument(item.id).then((result) => {
                  setMessage(result.ok ? copy.deletedDoc : result.message)
                  loadRecycle()
                })
              }
            >
              {copy.purgeDoc}
            </button>
          </div>
        ))}
      </div>
    </section>
  )
}
