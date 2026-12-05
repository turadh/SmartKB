import { useEffect, useState } from 'react'
import { NavLink, Outlet, useNavigate, useOutletContext } from 'react-router-dom'
import { listNotices, readAllNotices, type NoticeItem } from '../api.ts'
import { changePassword, clearToken, saveToken, type CurrentUser } from '../auth.ts'
import { useLang } from '../i18n.tsx'
import './AdminLayout.css'

const NAV = [
  { to: '/admin', label: 'overview', end: true, admin: false },
  { to: '/admin/knowledge', label: 'knowledge', end: false, admin: false },
  { to: '/admin/documents', label: 'documents', end: false, admin: false },
  { to: '/admin/tasks', label: 'tasks', end: false, admin: false },
  { to: '/admin/ai', label: 'ai', end: false, admin: true },
  { to: '/admin/qa', label: 'qa', end: false, admin: true },
  { to: '/admin/users', label: 'users', end: false, admin: true },
  { to: '/admin/monitor', label: 'monitor', end: false, admin: true },
  { to: '/admin/settings', label: 'settings', end: false, admin: true },
] as const

function roleLabel(role: string, copy: { roleAdmin: string; roleKb: string; roleAgent: string }): string {
  if (role === 'admin') {
    return copy.roleAdmin
  }
  if (role === 'kb_admin') {
    return copy.roleKb
  }
  if (role === 'agent') {
    return copy.roleAgent
  }
  return role
}

export function AdminLayout() {
  const navigate = useNavigate()
  const user = useOutletContext<CurrentUser>()
  const { lang, copy, toggle } = useLang()
  const [noticeOpen, setNoticeOpen] = useState(false)
  const [userOpen, setUserOpen] = useState(false)
  const [notices, setNotices] = useState<NoticeItem[]>([])
  const [unread, setUnread] = useState(0)
  const [passwordMessage, setPasswordMessage] = useState('')

  useEffect(() => {
    void listNotices().then((result) => {
      if (result.ok) {
        setNotices(result.data.items)
        setUnread(result.data.unread)
      }
    })
  }, [])

  function logout() {
    clearToken()
    navigate('/login', { replace: true })
  }

  return (
    <div className="admin-shell">
      <aside className="admin-side">
        <div className="admin-brand">
          <span className="admin-logo" aria-hidden="true">{copy.productMark}</span>
          <span>
            <strong>{copy.productName}</strong>
            <small>{copy.brandSub}</small>
          </span>
        </div>
        <p className="admin-nav-caption">{copy.navCaption}</p>
        <nav className="admin-nav" aria-label={copy.navLabel}>
          {NAV.filter((item) => user.role === 'admin' || !item.admin).map((item) => (
            <NavLink key={item.to} to={item.to} end={item.end}>
              {copy[item.label]}
            </NavLink>
          ))}
        </nav>
        <NavLink className="admin-switch" to="/chat">
          {copy.switchChat}
        </NavLink>
        <div className="admin-version">
          <span>{copy.version}</span>
          <strong>{copy.productName} v1.0</strong>
        </div>
      </aside>
      <div className="admin-body">
        <header className="admin-top">
          <button
            type="button"
            className="ghost-button"
            aria-expanded={noticeOpen}
            onClick={() => {
              setNoticeOpen((open) => !open)
              setUserOpen(false)
            }}
          >
            {copy.notices}{unread > 0 ? ` (${unread})` : ''}
          </button>
          <button type="button" className="ghost-button" onClick={toggle}>
            {copy.language}
          </button>
          <button
            type="button"
            className="avatar-button"
            aria-expanded={userOpen}
            aria-label={copy.accountMenu}
            onClick={() => {
              setUserOpen((open) => !open)
              setNoticeOpen(false)
            }}
          >
            {lang === 'en' ? 'A' : '管'}
          </button>
          {noticeOpen ? (
            <div className="top-panel" role="status">
              <strong>{copy.notices}</strong>
              {notices.length === 0 ? <p>{copy.noNotices}</p> : null}
              <ul>
                {notices.map((item) => (
                  <li key={item.id}>
                    {item.read ? '' : '• '}
                    {item.title}
                    <p>{item.body}</p>
                  </li>
                ))}
              </ul>
              <button
                type="button"
                onClick={() => {
                  void readAllNotices().then(() => {
                    setUnread(0)
                    setNotices((current) => current.map((item) => ({ ...item, read: true })))
                  })
                }}
              >
                {copy.markRead}
              </button>
            </div>
          ) : null}
          {userOpen ? (
            <div className="top-panel">
              <strong>{user.email}</strong>
              <p>{roleLabel(user.role, copy)}</p>
              <form
                onSubmit={(event) => {
                  event.preventDefault()
                  const form = new FormData(event.currentTarget)
                  void changePassword(String(form.get('old') ?? ''), String(form.get('next') ?? '')).then((result) => {
                    if (!result.ok) {
                      setPasswordMessage(result.message)
                      return
                    }
                    saveToken(result.data.access_token)
                    setPasswordMessage(copy.passwordChanged)
                  })
                }}
              >
                <label>
                  {copy.oldPassword}
                  <input name="old" type="password" required />
                </label>
                <label>
                  {copy.newPassword}
                  <input name="next" type="password" required minLength={8} />
                </label>
                <button type="submit">{copy.changePassword}</button>
              </form>
              {passwordMessage ? <p>{passwordMessage}</p> : null}
              <button type="button" onClick={logout}>
                {copy.logout}
              </button>
            </div>
          ) : null}
        </header>
        <main className="admin-main">
          <Outlet context={user} />
        </main>
      </div>
    </div>
  )
}
