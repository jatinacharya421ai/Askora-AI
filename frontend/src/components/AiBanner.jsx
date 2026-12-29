import { AnimatePresence, motion } from 'framer-motion'
import { X } from 'lucide-react'
import { useEffect } from 'react'
import { useDispatch, useSelector } from 'react-redux'
import { bannerHidden } from '../redux/ui.slice.js'

const VISIBLE_MS = 5000

export default function AiBanner() {
  const dispatch = useDispatch()
  const banner = useSelector((state) => state.ui.banner)
  useEffect(() => {
    if (!banner) return
    const timer = setTimeout(() => dispatch(bannerHidden()), VISIBLE_MS)
    return () => clearTimeout(timer)
  }, [banner, dispatch])
  return (
    <div role="alert" className="pointer-events-none absolute inset-x-4 top-16 z-20 flex justify-center">
      <AnimatePresence>
        {banner && (
          <motion.div
            initial={{ opacity: 0, y: -8 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0 }}
            className="pointer-events-auto flex max-w-md items-start gap-3 rounded-lg border border-danger/40 bg-raised py-2 pr-2 pl-4 text-sm"
          >
            <div className="py-1.5">
              <p className="font-medium">{banner.title}</p>
              <p className="text-muted">{banner.message}</p>
            </div>
            <button type="button" className="icon-button shrink-0" aria-label="Dismiss" onClick={() => dispatch(bannerHidden())}>
              <X className="size-4" />
            </button>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}
