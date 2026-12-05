import { useEffect, useState } from 'react'
import { listQa, updateQa, type QaRow } from '../../api.ts'
import { PageHeader } from '../../components/PageHeader.tsx'
import { fill, useLang, type Copy } from '../../i18n.tsx'
import '../knowledge/knowledge.css'

export function QaPage() {
  const [rows, setRows] = useState<QaRow[]>([])
  const [message, setMessage] = useState('')
  const [open, setOpen] = useState<number | null>(null)
  const { copy } = useLang()
  const statusOptions = [
    { value: 'pending', label: copy.pending },
    { value: 'doing', label: copy.doing },
    { value: 'done', label: copy.done },
  ]

  async function reload() {
    const result = await listQa()
    if (!result.ok) {
      setMessage(result.message)
      return
    }
    setRows(result.data)
  }

  useEffect(() => {
    void reload()
  }, [])

  return (
    <section>
      <PageHeader title={copy.qa} trail={`${copy.productName} / ${copy.adminHome} / ${copy.qa}`} />
      <p className="help">{copy.qaNote}</p>
      {message ? <p className="form-message">{message}</p> : null}
      <div className="table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th>{copy.question}</th>
              <th>{copy.feedback}</th>
              <th>{copy.status}</th>
              <th>{copy.operation}</th>
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 ? (
              <tr><td className="empty-row" colSpan={4}>{copy.noAnswers}</td></tr>
            ) : null}
            {rows.map((row) => (
              <tr key={row.message_id}>
                <td>{row.question || copy.missingQuestion}</td>
                <td>{row.vote === 'up' ? copy.voteUp : row.vote === 'down' ? copy.voteDown : copy.voteNone}</td>
                <td>{statusOptions.find((item) => item.value === row.status)?.label ?? copy.notInReview}</td>
                <td>
                  <button type="button" onClick={() => setOpen(open === row.message_id ? null : row.message_id)}>
                    {copy.detail}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows.filter((row) => row.message_id === open).map((row) => (
        <article className="library-panel" key={row.message_id}>
          <h2>{copy.answerDetail}</h2>
          <p>{row.answer}</p>
          <p className="help">
            {fill(copy.retrievalLine, {
              method: retrievalName(row.retrieval, copy),
              score: row.score === '未记录' ? copy.scoreMissing : row.score,
              count: row.citations.length,
            })}
          </p>
          {row.rewrite ? <p className="help">{copy.rewriteEnabled}：{row.rewrite}</p> : null}
          {row.reranker ? <p className="help">Reranker：{row.reranker}</p> : null}
          {row.citations.map((citation) => (
            <p key={citation.chunk_id}>{citation.filename}：{citation.text.slice(0, 180)}</p>
          ))}
          {row.reason ? <p>{copy.feedbackReason}{row.reason}</p> : null}
          <form
            className="toolbar"
            onSubmit={(event) => {
              event.preventDefault()
              const form = new FormData(event.currentTarget)
              void updateQa(row.message_id, {
                status: String(form.get('status') ?? 'pending'),
                note: String(form.get('note') ?? ''),
                document_hint: String(form.get('hint') ?? ''),
              }).then((result) => {
                setMessage(result.ok ? copy.reviewSaved : result.message)
                if (result.ok) {
                  void reload()
                }
              })
            }}
          >
            <label>
              {copy.status}
              <select name="status" defaultValue={row.status || 'pending'}>
                {statusOptions.map((item) => (
                  <option key={item.value} value={item.value}>{item.label}</option>
                ))}
              </select>
            </label>
            <label>
              {copy.note}
              <input name="note" defaultValue={row.note} />
            </label>
            <label>
              {copy.docHint}
              <input name="hint" defaultValue={row.document_hint} />
            </label>
            <button type="submit">{copy.saveReview}</button>
          </form>
        </article>
      ))}
    </section>
  )
}

function retrievalName(value: string, copy: Copy): string {
  if (value === '混合') {
    return copy.hybridSearch
  }
  if (value === '向量' || value === '向量相似度') {
    return copy.vectorSearch
  }
  if (value === '关键词') {
    return copy.keywordSearch
  }
  if (value === '未记录') {
    return copy.scoreMissing
  }
  return value
}
