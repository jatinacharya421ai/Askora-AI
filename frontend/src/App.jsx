import { MotionConfig } from 'framer-motion'
import { useCurrentUser } from './hooks/useCurrentUser.jsx'
import Home from './pages/Home.jsx'

export default function App() {
  const { user, checked } = useCurrentUser()
  return (
    <MotionConfig reducedMotion="user">
      <Home user={user} checked={checked} />
    </MotionConfig>
  )
}
