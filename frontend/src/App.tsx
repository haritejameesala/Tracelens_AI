import { BackendWorkspace } from '@/components/BackendWorkspace'
import { InvitationAcceptance } from '@/components/InvitationAcceptance'

export default function App() {
  const params = new URLSearchParams(window.location.search)
  const token = params.get('token')
  if (window.location.pathname === '/invite' && token) {
    return <InvitationAcceptance token={token} />
  }
  return <BackendWorkspace />
}
