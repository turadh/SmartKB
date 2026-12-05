import { useState } from 'react'
import type { FormEvent } from 'react'
import '../App.css'
import { getToken, loginAccount, registerAccount, saveToken } from '../auth.ts'
import { useLang } from '../i18n.tsx'
import { RoleHome } from '../session.tsx'

type Mode = 'login' | 'register'

export function Login() {
  const [mode, setMode] = useState<Mode>('login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [message, setMessage] = useState('')
  const [pending, setPending] = useState(false)
  const [done, setDone] = useState(false)
  const { copy, toggle } = useLang()

  if (done || getToken()) {
    return <RoleHome />
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    setPending(true)
    setMessage('')
    if (mode === 'register') {
      const registered = await registerAccount(email, password)
      if (!registered.ok) {
        setMessage(registered.message)
        setPending(false)
        return
      }
      setMode('login')
      setMessage(copy.registered)
      setPending(false)
      return
    }
    const loggedIn = await loginAccount(email, password)
    if (!loggedIn.ok) {
      setMessage(loggedIn.message)
      setPending(false)
      return
    }
    saveToken(loggedIn.data.access_token)
    setDone(true)
    setPending(false)
  }

  return (
    <main className="login-screen">
      <section className="login-card">
        <p className="brand">{copy.productName}</p>
        <h1>{mode === 'register' ? copy.registerTitle : copy.loginTitle}</h1>
        <p className="lead">{copy.loginLead}</p>
        <button type="button" onClick={toggle}>{copy.language}</button>
        <div className="mode-switch">
          <button type="button" className={mode === 'login' ? 'primary' : ''} disabled={mode === 'login'} onClick={() => setMode('login')}>
            {copy.login}
          </button>
          <button type="button" className={mode === 'register' ? 'primary' : ''} disabled={mode === 'register'} onClick={() => setMode('register')}>
            {copy.register}
          </button>
        </div>
        <form className="form" onSubmit={(event) => void onSubmit(event)}>
          <label>
            {copy.email}
            <input
              type="email"
              autoComplete="username"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              required
            />
          </label>
          <label>
            {copy.password}
            <input
              type="password"
              autoComplete={mode === 'register' ? 'new-password' : 'current-password'}
              value={password}
              minLength={8}
              maxLength={72}
              onChange={(event) => setPassword(event.target.value)}
              required
            />
          </label>
          {message ? <p className="form-message">{message}</p> : null}
          <button className="primary" type="submit" disabled={pending}>
            {pending ? copy.submitting : mode === 'register' ? copy.register : copy.login}
          </button>
        </form>
      </section>
    </main>
  )
}
