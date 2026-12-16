import { Alert } from './ui'

/** Shown in place of records for a child who has turned 18. */
export function ClosedNote() {
  return <Alert kind="info">This person is now an adult, so their medical records are no longer shown here. They can get them from the clinic.</Alert>
}
