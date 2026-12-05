import { Link } from 'react-router-dom'
import { useLang } from '../i18n.tsx'

export function Forbidden() {
  const { copy } = useLang()
  return (
    <main className="forbidden">
      <p className="brand">{copy.productName}</p>
      <h1>{copy.forbiddenTitle}</h1>
      <p className="lead">{copy.forbiddenLead}</p>
      <Link className="forbidden-link" to="/chat">
        {copy.enterChat}
      </Link>
    </main>
  )
}
