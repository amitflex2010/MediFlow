export const money = (v: string | number) => `₹${Number(v).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`

/** A key the server uses to record a submission only once. */
export const newKey = () => `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}-${Math.random().toString(36).slice(2)}`

export const METHODS: [string, string][] = [['cash', 'Cash'], ['upi', 'UPI'], ['card', 'Card'], ['bank_transfer', 'Bank transfer']]
export const statusLabel = (s: string) => s.replaceAll('_', ' ')
export const methodLabel = (m: string) => METHODS.find(([k]) => k === m)?.[1] ?? m

export interface Line { description: string; quantity: number; unit_price: string; discount: string; tax_rate: string; tax: string; amount: string }
export interface Payment { id: string; number: string; amount: string; method: string; reference: string | null; received_at: string; refundable: string }
export interface Refund { id: string; payment_id: string; kind: string; amount: string; reason: string | null; status: string; requested_at: string; requested_by_me: boolean; decision_note: string | null }
export interface InvoiceSummary { id: string; number: string; issued_at: string; clinic_name: string; patient_name: string; total: string; balance: string; status: string; refund_waiting: boolean }
export interface Invoice extends InvoiceSummary {
  appointment_reference: string | null; subtotal: string; discount: string; tax: string; paid: string; refunded: string
  discount_reason: string | null; cancel_reason: string | null; allow_partial: boolean; lines: Line[]; payments: Payment[]; refunds: Refund[]
}
