import { useEffect, useState } from 'react'
import { Navigate, Outlet, useOutletContext } from 'react-router-dom'
import { clearToken, fetchCurrentUser, getToken, homePath, type CurrentUser } from './auth.ts'
import { useLang } from './i18n.tsx'
import { Forbidden } from './pages/Forbidden.tsx'

type Status =
  | { kind: 'loading' }
  | { kind: 'guest' }
  | { kind: 'ready'; user: CurrentUser }

export function RoleHome() {
  const token = getToken()
  const [target, setTarget] = useState<string | null>(null)
  const { copy } = useLang()

  useEffect(() => {
    if (!token) {
      return
    }
    let active = true
    void fetchCurrentUser(token).then((result) => {
      if (!active) {
        return
      }
      if (!result.ok) {
        clearToken()
        setTarget('/login')
        return
      }
      setTarget(homePath(result.data.role))
    })
    return () => {
      active = false
    }
  }, [token])

  if (!token) {
    return <Navigate to="/login" replace />
  }
  if (!target) {
    return <p className="boot">{copy.entering}</p>
  }
  return <Navigate to={target} replace />
}

export function SessionGate() {
  const token = getToken()
  const [status, setStatus] = useState<Status>({ kind: 'loading' })
  const { copy } = useLang()

  useEffect(() => {
    if (!token) {
      return
    }
    let active = true
    void fetchCurrentUser(token).then((result) => {
      if (!active) {
        return
      }
      if (!result.ok) {
        clearToken()
        setStatus({ kind: 'guest' })
        return
      }
      setStatus({ kind: 'ready', user: result.data })
    })
    return () => {
      active = false
    }
  }, [token])

  if (!token || status.kind === 'guest') {
    return <Navigate to="/login" replace />
  }
  if (status.kind === 'loading') {
    return <p className="boot">{copy.checkingSession}</p>
  }
  return <Outlet context={status.user} />
}

export function RequireAdmin() {
  const user = useOutletContext<CurrentUser>()
  if (user.role !== 'admin' && user.role !== 'kb_admin') {
    return <Forbidden />
  }
  return <Outlet context={user} />
}
