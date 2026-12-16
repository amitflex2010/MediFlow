# Sprint 14: billing and payments

Design: `docs/superpowers/specs/2026-12-16-billing-design.md`. Online payment is not part of this sprint.

## Who can do what
| | Receptionist | Clinic admin | Patient |
|---|---|---|---|
| Issue invoices, record payments, request refunds | yes | yes | |
| Price list, settings, discounts, cancel, approve refunds | | yes | |
| See own and family bills, download invoice and receipt | | | yes |

Doctors and the platform admin have no billing access.

## Invoices
- One step: an invoice is issued as soon as it is created and is then frozen (database trigger). Numbers run per clinic:
  `INV-<clinic code>-000001`, receipts `RCT-…`.
- The consultation or follow-up fee comes from the doctor's settings at the clinic; staff choose which. A visit is
  charged for consultation once. Cancelled, no-show and unconfirmed visits cannot be charged a fee.
- Services come from the clinic's price list. Tax is per service (zero unless set) and worked out per line, rounded
  half-up. Consultation fees are untaxed. Prices cannot be typed on the invoice.
- Cancel needs a reason and no money held; then issue a new one.

## Payments and refunds
- Cash, UPI, card or bank transfer, recorded by staff; a reference is required except for cash. Full amount only
  unless the clinic turns on part payments. Sending the same request twice records one payment.
- A refund request is decided by a clinic admin who did not make it. A clinic with a single admin needs reception to
  make the request. `refund` returns money that is then not owed; `reversal` undoes a payment recorded by mistake, so
  it is owed again. The payment row never changes.
- Collections for a day (clinic time) count payments received and refunds approved that day.

## Children who turn 18
The account owner still sees their bills, with lines reading "Consultation" or "Service". Staff see the full text.

## Not included
Online payment gateway and its verified callbacks (deferred), insurance, accounting export, payment notifications
(Sprint 15) and revenue analytics beyond the day's collections.
