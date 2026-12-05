import { Link, Outlet, useNavigate, useOutletContext } from 'react-router-dom'
import { clearToken, type CurrentUser } from '../auth.ts'
import { useLang } from '../i18n.tsx'
import './ChatLayout.css'

export function ChatLayout() {
  const navigate = useNavigate()
  const user = useOutletContext<CurrentUser>()
  const { copy, toggle } = useLang()

  function logout() {
    clearToken()
    navigate('/login', { replace: true })
  }

  return (
    <div className="chat-shell">
      <header className="chat-top">
        <div className="chat-brand">
          <span className="admin-logo" aria-hidden="true">{copy.productMark}</span>
          <span>
            <strong>{copy.productName}</strong>
            <small>{copy.chatBrand}</small>
          </span>
        </div>
        <div className="chat-top-actions">
          {user.role === 'admin' || user.role === 'kb_admin' ? <Link to="/admin">{copy.backAdmin}</Link> : null}
          <button type="button" onClick={toggle}>{copy.language}</button>
          <span className="chat-email">{user.email}</span>
          <button type="button" onClick={logout}>
            {copy.logout}
          </button>
        </div>
      </header>
      <main className="chat-main">
        <Outlet context={user} />
      </main>
    </div>
  )
}
