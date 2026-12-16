# Edit clinic screen

`/clinics/:id/edit`, for clinic admins: details, address, opening hours, patient booking rules, deactivate and
reactivate. The server already supported all of these.

- The server replaces `settings` as a whole, so the screen reads the clinic again just before saving and
  carries everything else over (`frontend/src/lib/clinicForm.ts`).
- Booking rules are entered in hours and stored in minutes. An empty box removes the override.
- Opening hours limit when doctors can be booked. No hours on any day means no limit. Changing them does not
  touch existing appointments.
- Deactivating asks for confirmation.

Two server fixes it needed: phone and email can now be cleared with `null`, and bills print the address in
postal order (the database does not keep the order of the fields).

Not included: doctor approval and follow-up settings (they are on the doctor), a time zone list.
