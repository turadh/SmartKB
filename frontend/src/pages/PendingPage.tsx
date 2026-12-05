import { Link } from 'react-router-dom'
import { PageHeader } from '../components/PageHeader.tsx'

export function PendingPage({
  title,
  trail,
  note,
  knowledgeLink = false,
}: {
  title: string
  trail: string
  note: string
  knowledgeLink?: boolean
}) {
  return (
    <section>
      <PageHeader title={title} trail={trail} extra={<span className="wait-badge">待开发</span>} />
      <p className="lead">{note}</p>
      {knowledgeLink ? (
        <p>
          <Link to="/admin/knowledge">前往知识库管理</Link>
        </p>
      ) : null}
    </section>
  )
}
