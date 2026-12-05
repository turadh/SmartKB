import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import {
  batchDocuments,
  createCategory,
  createTag,
  deleteDocument,
  getDocument,
  getKnowledgeBase,
  ingestDocument,
  listCategories,
  listVersions,
  searchVersion,
  listDocuments,
  listTags,
  previewDocument,
  updateDocumentMeta,
  updateKnowledgeBase,
  uploadDocument,
  rollbackIndex,
  type DocumentItem,
  type KnowledgeBase,
} from '../../api.ts'
import { clearToken } from '../../auth.ts'
import { PageHeader } from '../../components/PageHeader.tsx'
import { useLang } from '../../i18n.tsx'
import { MarkdownView } from '../chat/markdown.tsx'
import { documentStatus, formatBytes, formatDateTime } from './format.ts'
import './knowledge.css'

export function KnowledgeDetailPage() {
  const navigate = useNavigate()
  const params = useParams()
  const knowledgeBaseId = Number(params.id)
  const idValid = Number.isInteger(knowledgeBaseId)
  const [library, setLibrary] = useState<KnowledgeBase | null>(null)
  const [documents, setDocuments] = useState<DocumentItem[]>([])
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [message, setMessage] = useState('')
  const [pending, setPending] = useState(false)
  const [onDuplicate, setOnDuplicate] = useState('ask')
  const [categories, setCategories] = useState<{ id: number; name: string }[]>([])
  const [tags, setTags] = useState<{ id: number; name: string }[]>([])
  const [categoryName, setCategoryName] = useState('')
  const [parentId, setParentId] = useState('')
  const [tagName, setTagName] = useState('')
  const [preview, setPreview] = useState('')
  const [previewKind, setPreviewKind] = useState('')
  const [picked, setPicked] = useState<number[]>([])
  const [versions, setVersions] = useState<{ documentId: number; version_number: number; current: boolean }[]>([])
  const { lang, copy } = useLang()

  useEffect(() => {
    let active = true
    if (!idValid) {
      return
    }
    void (async () => {
      const [libraryResult, documentResult, categoryResult, tagResult] = await Promise.all([
        getKnowledgeBase(knowledgeBaseId),
        listDocuments(knowledgeBaseId),
        listCategories(knowledgeBaseId),
        listTags(knowledgeBaseId),
      ])
      if (!active) {
        return
      }
      if (!libraryResult.ok) {
        if (libraryResult.status === 401) {
          clearToken()
          navigate('/login', { replace: true })
          return
        }
        setMessage(libraryResult.message)
        return
      }
      setLibrary(libraryResult.data)
      setName(libraryResult.data.name)
      setDescription(libraryResult.data.description ?? '')
      if (documentResult.ok) {
        setDocuments(documentResult.data)
      } else {
        setMessage(documentResult.message)
      }
      if (categoryResult.ok) {
        setCategories(categoryResult.data)
      }
      if (tagResult.ok) {
        setTags(tagResult.data)
      }
    })()
    return () => {
      active = false
    }
  }, [idValid, knowledgeBaseId, navigate])

  async function reload() {
    const [libraryResult, documentResult, categoryResult, tagResult] = await Promise.all([
      getKnowledgeBase(knowledgeBaseId),
      listDocuments(knowledgeBaseId),
      listCategories(knowledgeBaseId),
      listTags(knowledgeBaseId),
    ])
    if (libraryResult.ok) {
      setLibrary(libraryResult.data)
      setName(libraryResult.data.name)
      setDescription(libraryResult.data.description ?? '')
    } else if (libraryResult.status === 401) {
      clearToken()
      navigate('/login', { replace: true })
      return
    } else {
      setMessage(libraryResult.message)
    }
    if (documentResult.ok) {
      setDocuments(documentResult.data)
    }
    if (categoryResult.ok) {
      setCategories(categoryResult.data)
    }
    if (tagResult.ok) {
      setTags(tagResult.data)
    }
  }

  async function onSave(event: FormEvent) {
    event.preventDefault()
    setPending(true)
    const result = await updateKnowledgeBase(knowledgeBaseId, name, description)
    setPending(false)
    setMessage(result.ok ? copy.saved : result.message)
    if (result.ok) {
      await reload()
    }
  }

  async function onUpload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    const input = form.elements.namedItem('file')
    if (!(input instanceof HTMLInputElement) || !input.files?.length) {
      setMessage(copy.pickFile)
      return
    }
    setPending(true)
    let note = copy.uploadedHint
    for (const file of Array.from(input.files)) {
      const result = await uploadDocument(knowledgeBaseId, file, onDuplicate)
      if (!result.ok) {
        note = result.message
        break
      }
    }
    setPending(false)
    setMessage(note)
    form.reset()
    await reload()
  }

  async function uploadFiles(files: File[]) {
    setPending(true)
    for (const file of files) {
      const result = await uploadDocument(knowledgeBaseId, file, onDuplicate)
      if (!result.ok) {
        setMessage(result.message)
        setPending(false)
        return
      }
    }
    setPending(false)
    setMessage(copy.uploadedHint)
    await reload()
  }

  async function onIngest(documentId: number) {
    setPending(true)
    const result = await ingestDocument(documentId)
    if (!result.ok) {
      setPending(false)
      setMessage(result.message)
      await reload()
      return
    }
    let status = result.data.status
    for (let attempt = 0; attempt < 30 && !['ready', 'failed', 'uploaded'].includes(status); attempt += 1) {
      await new Promise((resolve) => setTimeout(resolve, 400))
      const again = await getDocument(documentId)
      if (again.ok) {
        status = again.data.status
      }
    }
    setPending(false)
    setMessage(status === 'ready' ? copy.ingestDone : status)
    await reload()
  }

  async function toggleTag(item: DocumentItem, tagId: number) {
    const current = item.tag_ids ?? []
    const next = current.includes(tagId) ? current.filter((id) => id !== tagId) : [...current, tagId]
    const result = await updateDocumentMeta(item.id, item.category_id, next)
    setMessage(result.ok ? copy.saved : result.message)
    if (result.ok) {
      await reload()
    }
  }

  async function onBatch(action: 'delete' | 'ingest') {
    if (picked.length === 0) {
      return
    }
    const result = await batchDocuments(picked, action)
    setMessage(result.ok ? copy.saved : result.message)
    setPicked([])
    await reload()
  }

  async function onPreview(documentId: number) {
    const result = await previewDocument(documentId)
    setPreview(result.ok ? result.data.text : result.message)
    setPreviewKind(result.ok ? result.data.kind ?? '' : '')
  }

  async function onCategory(event: FormEvent) {
    event.preventDefault()
    const result = await createCategory(knowledgeBaseId, categoryName, parentId ? Number(parentId) : null)
    setMessage(result.ok ? copy.saved : result.message)
    if (result.ok) {
      setCategoryName('')
      await reload()
    }
  }

  async function onTag(event: FormEvent) {
    event.preventDefault()
    const result = await createTag(knowledgeBaseId, tagName)
    setMessage(result.ok ? copy.saved : result.message)
    if (result.ok) {
      setTagName('')
      await reload()
    }
  }

  async function onMeta(documentId: number, categoryId: string) {
    const result = await updateDocumentMeta(documentId, categoryId ? Number(categoryId) : null, [])
    setMessage(result.ok ? copy.saved : result.message)
    if (result.ok) {
      await reload()
    }
  }

  async function onDelete(documentId: number) {
    if (!window.confirm(copy.deleteDocAsk)) {
      return
    }
    const result = await deleteDocument(documentId)
    setMessage(result.ok ? copy.deletedDoc : result.message)
    if (result.ok) {
      await reload()
    }
  }

  return (
    <section>
      <PageHeader
        title={library?.name ?? copy.libraryFallback}
        trail={`${copy.productName} / ${copy.adminHome} / ${copy.knowledge} / ${copy.detail}`}
        extra={<Link to="/admin/knowledge">{copy.backLibraries}</Link>}
      />
      {!idValid ? <p className="form-message">{copy.badLibraryId}</p> : null}
      {message ? <p className="form-message">{message}</p> : null}

      {library ? (
        <form className="library-panel" onSubmit={(event) => void onSave(event)}>
          <h2>{copy.basic}</h2>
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
              {copy.saveChanges}
            </button>
          </div>
        </form>
      ) : null}

      <form
        className="library-panel"
        onSubmit={(event) => void onUpload(event)}
        onDragOver={(event) => event.preventDefault()}
        onDrop={(event) => {
          event.preventDefault()
          const files = Array.from(event.dataTransfer.files)
          if (files.length > 0) {
            void uploadFiles(files)
          }
        }}
      >
        <h2>{copy.uploadDocs}</h2>
        <p className="scope-note">{copy.uploadScope}</p>
        <div className="toolbar">
          <label>
            {copy.uploadLabel}
            <input
              name="file"
              type="file"
              multiple
              accept=".txt,.md,.csv,.pdf,.docx,.xlsx,.pptx,text/plain,text/markdown,text/csv"
            />
          </label>
          <label>
            {copy.duplicateMode}
            <select value={onDuplicate} onChange={(event) => setOnDuplicate(event.target.value)}>
              <option value="ask">{copy.duplicateAsk}</option>
              <option value="skip">{copy.duplicateSkip}</option>
              <option value="overwrite">{copy.duplicateOverwrite}</option>
              <option value="version">{copy.duplicateVersion}</option>
            </select>
          </label>
          <button className="primary" type="submit" disabled={pending}>
            {copy.upload}
          </button>
        </div>
      </form>

      <form className="library-panel" onSubmit={(event) => void onCategory(event)}>
        <h2>{copy.categoryName}</h2>
        <div className="toolbar">
          <label>
            {copy.categoryName}
            <input value={categoryName} onChange={(event) => setCategoryName(event.target.value)} maxLength={80} />
          </label>
          <label>
            {copy.parentCategory}
            <select value={parentId} onChange={(event) => setParentId(event.target.value)}>
              <option value="">{copy.noDescription}</option>
              {categories.map((category) => (
                <option key={category.id} value={category.id}>
                  {category.name}
                </option>
              ))}
            </select>
          </label>
          <button type="submit">{copy.addCategory}</button>
        </div>
        <p className="scope-note">{categories.map((item) => item.name).join('、') || '—'}</p>
      </form>

      <form className="library-panel" onSubmit={(event) => void onTag(event)}>
        <h2>{copy.tagName}</h2>
        <div className="toolbar">
          <label>
            {copy.tagName}
            <input value={tagName} onChange={(event) => setTagName(event.target.value)} maxLength={40} />
          </label>
          <button type="submit">{copy.addTag}</button>
        </div>
        <p className="scope-note">{tags.map((item) => item.name).join('、') || '—'}</p>
      </form>

      {preview ? (
        previewKind === '.md' ? (
          <div className="library-panel">
            <MarkdownView text={preview} />
          </div>
        ) : (
          <pre className="library-panel">{preview}</pre>
        )
      ) : null}
      {versions.length > 0 ? (
        <div className="table-actions">
          {versions.map((version) => (
            <button
              key={`${version.documentId}-${version.version_number}`}
              type="button"
              onClick={() =>
                void searchVersion(version.documentId, version.version_number).then((result) => {
                  setMessage(result.ok ? copy.saved : result.message)
                })
              }
            >
              {`${copy.useVersion} ${version.version_number}`}
            </button>
          ))}
        </div>
      ) : null}
      <div className="table-actions">
        <button type="button" onClick={() => void onBatch('ingest')}>{copy.batchIngest}</button>
        <button
          type="button"
          onClick={() =>
            void (library
              ? rollbackIndex(library.id).then((result) => {
                  setMessage(result.ok ? copy.saved : result.message)
                })
              : undefined)
          }
        >
          {copy.rollbackIndex}
        </button>
        <button type="button" onClick={() => void onBatch('delete')}>{copy.batchDelete}</button>
      </div>

      <div className="table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th>{copy.filename}</th>
              <th>{copy.versionShort}</th>
              <th>{copy.categoryName}</th>
              <th>{copy.status}</th>
              <th>{copy.size}</th>
              <th>{copy.uploadedAt}</th>
              <th>{copy.actions}</th>
            </tr>
          </thead>
          <tbody>
            {documents.length === 0 ? (
              <tr>
                <td className="empty-row" colSpan={7}>
                  {copy.noDocsHere}
                </td>
              </tr>
            ) : null}
            {documents.map((item) => (
              <tr key={item.id}>
                <td>
                  <label>
                    <input
                      type="checkbox"
                      checked={picked.includes(item.id)}
                      onChange={(event) => {
                        setPicked((current) =>
                          event.target.checked ? [...current, item.id] : current.filter((id) => id !== item.id),
                        )
                      }}
                    />
                    {item.original_filename}
                  </label>
                </td>
                <td>{item.version_number ?? 1}</td>
                <td>
                  <select
                    value={item.category_id ?? ''}
                    onChange={(event) => void onMeta(item.id, event.target.value)}
                  >
                    <option value="">{copy.noDescription}</option>
                    {categories.map((category) => (
                      <option key={category.id} value={category.id}>
                        {category.name}
                      </option>
                    ))}
                  </select>
                  {tags.map((tag) => (
                    <label key={tag.id}>
                      <input
                        type="checkbox"
                        checked={(item.tag_ids ?? []).includes(tag.id)}
                        onChange={() => void toggleTag(item, tag.id)}
                      />
                      {tag.name}
                    </label>
                  ))}
                </td>
                <td>
                  <span className={`status status-${item.status}`}>
                    {documentStatus(item.status, copy)}
                  </span>
                </td>
                <td>{formatBytes(item.size_bytes, copy.bytes)}</td>
                <td>{formatDateTime(item.created_at, lang)}</td>
                <td>
                  <div className="table-actions">
                    <button type="button" onClick={() => void onPreview(item.id)}>
                      {copy.preview}
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        void listVersions(item.id).then((result) => {
                          if (result.ok) {
                            setVersions(result.data.map((version) => ({ ...version, documentId: item.id })))
                          } else {
                            setMessage(result.message)
                          }
                        })
                      }
                    >
                      {copy.versionShort}
                    </button>
                    <button className="primary" type="button" disabled={pending} onClick={() => void onIngest(item.id)}>
                      {item.status === 'ready' ? copy.reingest : copy.ingest}
                    </button>
                    <button className="danger" type="button" onClick={() => void onDelete(item.id)}>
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
