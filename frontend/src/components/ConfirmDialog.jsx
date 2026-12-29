import { useId } from 'react'
import { createPortal } from 'react-dom'
import { useDialog } from '../hooks/useDialog.js'

export default function ConfirmDialog({ title, children, action, busyLabel, busy, onConfirm, onClose }) {
  const ref = useDialog(onClose, { escape: !busy })
  const id = useId()
  return createPortal(
    <div className="fixed inset-0 z-50 grid place-items-center bg-black/70 p-4" onClick={() => !busy && onClose()}>
      <div
        ref={ref}
        role="alertdialog"
        aria-modal="true"
        aria-labelledby={id}
        className="w-full max-w-sm rounded-xl border border-line bg-surface p-5"
        onClick={(event) => event.stopPropagation()}
      >
        <h2 id={id} className="font-semibold">{title}</h2>
        <div className="mt-2 text-sm wrap-anywhere text-muted">{children}</div>
        <div className="mt-5 flex justify-end gap-2">
          <button type="button" className="quiet-button" data-autofocus onClick={onClose} disabled={busy}>Cancel</button>
          <button type="button" className="primary-button bg-danger!" onClick={onConfirm} disabled={busy}>
            {busy ? busyLabel : action}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  )
}
