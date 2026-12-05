import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { getSettings, saveSettings, type SettingsBody } from '../../api.ts'
import { PageHeader } from '../../components/PageHeader.tsx'
import { fill, useLang } from '../../i18n.tsx'
import '../knowledge/knowledge.css'
import './admin.css'

export function AiPage() {
  const [data, setData] = useState<SettingsBody | null>(null)
  const [message, setMessage] = useState('')
  const { copy } = useLang()

  useEffect(() => {
    void getSettings().then((result) => {
      if (!result.ok) {
        setMessage(result.message)
        return
      }
      setData(result.data)
    })
  }, [])

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const key = String(form.get('llm_api_key') ?? '').trim()
    const body: Record<string, string | number> = {
      llm_base_url: String(form.get('llm_base_url') ?? ''),
      llm_model: String(form.get('llm_model') ?? ''),
      embedding_model: String(form.get('embedding_model') ?? ''),
      top_k: Number(form.get('top_k') || 4),
    }
    if (key) {
      body.llm_api_key = key
    }
    const result = await saveSettings(body)
    if (!result.ok) {
      setMessage(result.message)
      return
    }
    setData(result.data)
    setMessage(copy.aiSaved)
    event.currentTarget.reset()
  }

  return (
    <section>
      <PageHeader title={copy.ai} trail={`${copy.productName} / ${copy.adminHome} / ${copy.ai}`} />
      <p className="help">{copy.aiNote}</p>
      {data ? (
        <p className="help">
          {data.llm_api_key_set ? fill(copy.keySaved, { last4: data.llm_api_key_last4 }) : copy.keyMissing}
        </p>
      ) : null}
      {message ? <p className="form-message">{message}</p> : null}
      {data ? (
        <form className="library-panel stack-form" onSubmit={(event) => void onSubmit(event)}>
          <label>
            {copy.llmUrl}
            <input name="llm_base_url" defaultValue={data.llm_base_url} placeholder={copy.llmUrlHint} />
          </label>
          <label>
            {copy.llmModel}
            <input name="llm_model" defaultValue={data.llm_model} placeholder={copy.llmModelHint} />
          </label>
          <label>
            {copy.apiKey}
            <input name="llm_api_key" type="password" placeholder={copy.apiKeyHint} autoComplete="off" />
          </label>
          <label>
            {copy.embeddingModel}
            <input name="embedding_model" defaultValue={data.embedding_model} placeholder={copy.embeddingHint} />
          </label>
          <label>
            {copy.topK}
            <input name="top_k" type="number" min={1} max={20} defaultValue={data.top_k || 4} />
          </label>
          <button className="primary" type="submit">{copy.saveAi}</button>
        </form>
      ) : null}
    </section>
  )
}
