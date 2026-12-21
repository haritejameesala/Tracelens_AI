import { FormEvent, useState } from 'react'
import { Activity } from 'lucide-react'
import { acceptProjectInvitation } from '@/lib/api'

export function InvitationAcceptance({ token }: { token: string }) {
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [accepted, setAccepted] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    if (password !== confirmPassword) {
      setError('Passwords do not match.')
      return
    }
    setBusy(true)
    try {
      await acceptProjectInvitation(token, password)
      setAccepted(true)
      window.history.replaceState({}, '', '/')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not accept invitation.')
    } finally {
      setBusy(false)
    }
  }

  return <main className="tl-auth">
    <div className="tl-auth-brand"><span className="tl-mark"><Activity size={20}/></span><div><b>TraceLens</b><small>Architecture-aware SRE</small></div></div>
    <section className="tl-auth-card">
      <div className="eyebrow">TRACE LENS 2.0 · PROJECT INVITATION</div>
      <h1>{accepted ? 'Invitation accepted' : 'Join your project'}</h1>
      {accepted
        ? <><p>Your account has been added to the invited project. Sign in using the invited email. If you already had a TraceLens account in this organization, continue using your existing password.</p><a className="tl-primary" href="/">Continue to sign in</a></>
        : <><p>Accept your TraceLens project invitation. If this is your first account in this organization, choose a password. Existing users keep their current password. Your invited email is verified by the invitation token.</p>
          <form onSubmit={submit} className="tl-form">
            <label>Password<input type="password" autoComplete="new-password" minLength={12} maxLength={128} required value={password} onChange={e=>setPassword(e.target.value)}/></label>
            <label>Confirm password<input type="password" autoComplete="new-password" minLength={12} maxLength={128} required value={confirmPassword} onChange={e=>setConfirmPassword(e.target.value)}/></label>
            <button className="tl-primary" disabled={busy}>{busy?'Accepting…':'Accept invitation'}</button>
          </form>
          {error&&<div className="tl-error" role="alert">{error}</div>}
        </>}
    </section>
  </main>
}
