import { AnimatePresence } from 'framer-motion'
import { lazy, Suspense } from 'react'
import { useSelector } from 'react-redux'
import BillingDrawer from '../components/BillingDrawer.jsx'
import ChatArea from '../components/ChatArea.jsx'
import Mark from '../components/Mark.jsx'
import Sidebar from '../components/Sidebar.jsx'
import SignIn from '../components/SignIn.jsx'
import { selectArtifact } from '../redux/message.slice.js'

const ArtifactPanel = lazy(() => import('../components/ArtifactPanel.jsx'))

export default function Home({ user, checked }) {
  const artifact = useSelector(selectArtifact)
  const { artifactOpen, billingOpen } = useSelector((state) => state.ui)
  if (!checked) {
    return (
      <div className="grid h-full place-items-center" role="status" aria-label="Loading">
        <Mark className="breathe size-12" />
      </div>
    )
  }
  if (!user) return <SignIn />
  return (
    <div className="flex h-dvh overflow-hidden">
      <Sidebar user={user} />
      <ChatArea user={user} />
      <Suspense fallback={null}>
        {artifact && artifactOpen && <ArtifactPanel key={artifact.id} artifact={artifact} />}
      </Suspense>
      <AnimatePresence>{billingOpen && <BillingDrawer user={user} />}</AnimatePresence>
    </div>
  )
}
