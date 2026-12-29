import { X } from 'lucide-react'
import { createPortal } from 'react-dom'
import { useDialog } from '../hooks/useDialog.js'

export default function Lightbox({ image, onClose }) {
  const ref = useDialog(onClose)
  return createPortal(
    <div
      ref={ref}
      role="dialog"
      aria-modal="true"
      aria-label={image.alt || 'Image'}
      className="fixed inset-0 z-50 grid place-items-center bg-black/90 p-4"
      onClick={onClose}
    >
      <img src={image.src} alt={image.alt} className="max-h-[90dvh] max-w-full object-contain" onClick={(e) => e.stopPropagation()} />
      <button type="button" className="icon-button absolute top-3 right-3 bg-raised" aria-label="Close image" onClick={onClose}>
        <X className="size-5" />
      </button>
    </div>,
    document.body,
  )
}
