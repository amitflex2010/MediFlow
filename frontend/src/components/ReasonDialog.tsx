import { useState } from 'react'
import { Button, FormField, Modal } from './ui'

/** Asks for a short reason before an audited action (cancel, reverse check-in, set priority). */
export function ReasonDialog({ title, onClose, onSubmit }: { title: string; onClose: () => void; onSubmit: (reason: string) => void }) {
  const [reason, setReason] = useState('')
  return (
    <Modal title={title} open onClose={onClose}>
      <FormField id="reason" label="Reason" value={reason} onChange={(e) => setReason(e.target.value)} minLength={3} maxLength={500} />
      <Button disabled={reason.trim().length < 3} onClick={() => onSubmit(reason.trim())}>Confirm</Button>
    </Modal>
  )
}
