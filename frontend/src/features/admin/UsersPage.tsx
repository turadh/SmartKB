import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import {
  createUser,
  deleteGrant,
  forceLogout,
  listGrants,
  listKnowledgeBases,
  listUsers,
  patchUser,
  resetUserPassword,
  saveGrant,
  type AdminUser,
  type Grant,
  type KnowledgeBase,
} from '../../api.ts'
import { PageHeader } from '../../components/PageHeader.tsx'
import { useLang, type Copy } from '../../i18n.tsx'
import '../knowledge/knowledge.css'
import './admin.css'

const ROLE_VALUES = ['agent', 'kb_admin', 'admin'] as const

function roleName(role: string, copy: Copy): string {
  if (role === 'admin') {
    return copy.roleAdmin
  }
  if (role === 'kb_admin') {
    return copy.roleKb
  }
  return copy.roleAgent
}

export function UsersPage() {
  const [users, setUsers] = useState<AdminUser[]>([])
  const [libraries, setLibraries] = useState<KnowledgeBase[]>([])
  const [grants, setGrants] = useState<Grant[]>([])
  const [selected, setSelected] = useState<number | null>(null)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [role, setRole] = useState('agent')
  const [limited, setLimited] = useState(false)
  const [libraryId, setLibraryId] = useState<number | ''>('')
  const [canManage, setCanManage] = useState(false)
  const [canDownload, setCanDownload] = useState(false)
  const [message, setMessage] = useState('')
  const { copy } = useLang()

  async function reload() {
    const result = await listUsers()
    if (!result.ok) {
      setMessage(result.message)
      return
    }
    setUsers(result.data)
  }

  useEffect(() => {
    void reload()
    void listKnowledgeBases().then((result) => {
      if (result.ok) {
        setLibraries(result.data)
        setLibraryId(result.data[0]?.id ?? '')
      }
    })
  }, [])

  useEffect(() => {
    if (selected === null) {
      return
    }
    void listGrants(selected).then((result) => {
      if (result.ok) {
        setGrants(result.data)
      }
    })
  }, [selected])

  async function onCreate(event: FormEvent) {
    event.preventDefault()
    const result = await createUser({ email, password, role, access_limited: limited })
    if (!result.ok) {
      setMessage(result.message)
      return
    }
    setEmail('')
    setPassword('')
    setMessage(copy.userCreated)
    await reload()
  }

  const current = users.find((item) => item.id === selected) ?? null

  return (
    <section>
      <PageHeader title={copy.users} trail={`${copy.productName} / ${copy.adminHome} / ${copy.users}`} />
      <p className="help">{copy.usersNote}</p>
      {message ? <p className="form-message">{message}</p> : null}
      <form className="toolbar" onSubmit={(event) => void onCreate(event)}>
        <label>
          {copy.email}
          <input value={email} onChange={(event) => setEmail(event.target.value)} required />
        </label>
        <label>
          {copy.initialPassword}
          <input value={password} onChange={(event) => setPassword(event.target.value)} required minLength={8} />
        </label>
        <label>
          {copy.role}
          <select value={role} onChange={(event) => setRole(event.target.value)}>
            {ROLE_VALUES.map((value) => (
              <option key={value} value={value}>
                {roleName(value, copy)}
              </option>
            ))}
          </select>
        </label>
        <label className="inline-checks">
          <input type="checkbox" checked={limited} onChange={(event) => setLimited(event.target.checked)} />
          {copy.limitLibraries}
        </label>
        <button className="primary" type="submit">
          {copy.createUser}
        </button>
      </form>
      <div className="split-2">
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>{copy.email}</th>
                <th>{copy.role}</th>
              </tr>
            </thead>
            <tbody>
              {users.map((user) => (
                <tr key={user.id}>
                  <td>
                    <button type="button" onClick={() => setSelected(user.id)}>
                      {user.email}
                    </button>
                  </td>
                  <td>{roleName(user.role, copy)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <article className="library-panel">
          {current ? (
            <>
              <h2>{current.email}</h2>
              <p className="help">{copy.lastLogin}{current.last_login_at ? current.last_login_at.replace('T', ' ').slice(0, 16) : copy.neverLogin}</p>
              <div className="table-actions">
                <button type="button" onClick={() => void patchUser(current.id, { disabled: !current.disabled }).then(reload)}>
                  {current.disabled ? copy.enable : copy.disable}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    const next = window.prompt(copy.resetPrompt)
                    if (!next) {
                      return
                    }
                    void resetUserPassword(current.id, next).then((result) => {
                      setMessage(result.ok ? copy.passwordReset : result.message)
                    })
                  }}
                >
                  {copy.resetPassword}
                </button>
                <button type="button" onClick={() => void forceLogout(current.id).then(() => setMessage(copy.forced))}>
                  {copy.forceLogout}
                </button>
                <button
                  type="button"
                  onClick={() => void patchUser(current.id, { access_limited: !current.access_limited }).then(reload)}
                >
                  {current.access_limited ? copy.allowAll : copy.limitOnly}
                </button>
              </div>
              <h2>{copy.grants}</h2>
              <form
                className="toolbar"
                onSubmit={(event) => {
                  event.preventDefault()
                  if (libraryId === '') {
                    return
                  }
                  void saveGrant(current.id, {
                    knowledge_base_id: libraryId,
                    can_manage: canManage,
                    can_download: canDownload,
                  }).then(async (result) => {
                    if (!result.ok) {
                      setMessage(result.message)
                      return
                    }
                    const listed = await listGrants(current.id)
                    if (listed.ok) {
                      setGrants(listed.data)
                    }
                  })
                }}
              >
                <label>
                  {copy.library}
                  <select value={libraryId} onChange={(event) => setLibraryId(Number(event.target.value))}>
                    {libraries.map((item) => (
                      <option key={item.id} value={item.id}>
                        {item.name}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="inline-checks">
                  <input type="checkbox" checked={canManage} onChange={(event) => setCanManage(event.target.checked)} />
                  {copy.canManage}
                </label>
                <label className="inline-checks">
                  <input type="checkbox" checked={canDownload} onChange={(event) => setCanDownload(event.target.checked)} />
                  {copy.canDownload}
                </label>
                <button type="submit">{copy.saveGrant}</button>
              </form>
              <ul>
                {grants.map((grant) => (
                  <li key={grant.id}>
                    {libraries.find((item) => item.id === grant.knowledge_base_id)?.name ?? grant.knowledge_base_id}
                    {grant.can_manage ? ` · ${copy.canManage}` : ''}
                    {grant.can_download ? ` · ${copy.canDownload}` : ''}
                    <button type="button" onClick={() => void deleteGrant(grant.id).then(() => listGrants(current.id).then((result) => result.ok && setGrants(result.data)))}>
                      {copy.cancelGrant}
                    </button>
                  </li>
                ))}
              </ul>
            </>
          ) : (
            <p>{copy.pickUser}</p>
          )}
        </article>
      </div>
    </section>
  )
}
