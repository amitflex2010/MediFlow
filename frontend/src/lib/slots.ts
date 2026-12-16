/** Changing the date cannot help when the doctor has no hours at all, so say that instead. */
export function emptyReason(hasHours: boolean, patient: boolean): string {
  if (hasHours) return 'No open slots for these 3 days. Try another date.'
  return patient
    ? 'This doctor is not taking online bookings at this clinic yet. Please contact the clinic.'
    : 'This doctor has no working hours set at this clinic. A clinic admin or the doctor can add them on the doctor\'s Schedule page.'
}
