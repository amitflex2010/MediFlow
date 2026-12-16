# Sprint 14: billing and payments (design)

Approved in conversation on 2026-12-16, without online payment. Scope: Sprint 14 of the sprint plan.

## Design
- Invoices: reception or a clinic admin, for a visit (consultation or follow-up fee filled from the doctor's
  settings at that clinic) and/or services from the clinic's price list. Prices are not editable on the invoice.
  Tax rate is per service, zero unless set; consultation fees are untaxed.
- One consultation charge per appointment unless the earlier invoice is cancelled.
- Discounts: clinic admin only, with a reason.
- Issued invoices are frozen. Cancel (clinic admin, with reason) and reissue; money held must be refunded or
  reversed first.
- Payments: cash, UPI, card, bank transfer, recorded offline; a reference is required except for cash. Part
  payments only when the clinic turns them on. No overpayment. A repeated submission records once.
- Refunds: requested by billing staff, decided by a different clinic admin. Two kinds: `refund` (money returned,
  not owed again) and `reversal` (payment recorded in error; owed again). The payment row never changes.
- Views: staff list (pending, paid, cancelled, search), day's collections; patient list with invoice and receipt
  PDFs, and unpaid bills on the home page. Doctors have no billing access.
- A child aged 18 or over: the account owner sees bills, with lines reading only "Consultation" or "Service".

## Not goals
Online payment gateway (deferred by the user), insurance claims, stock, accounting export, notifications.
