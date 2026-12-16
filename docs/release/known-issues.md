# Known issues and limits

As of 2026-12-17. "Before go-live" items need a decision or action before real patients.

## Before go-live
| # | Issue | What to do |
|---|---|---|
| 1 | No legal review of health-data handling, and the AI provider's data terms are not confirmed | Get both; use test data only until then |
| 2 | Backups stay on the same server and are not encrypted | Copy them off the server daily, encrypted |
| 3 | The monitor cannot report that the server itself is down | Add an outside uptime check |
| 4 | Request limits rely on the server seeing real visitor addresses; not provable on a development machine | Do the check in deployment.md |
| 5 | Restore and load test were run only on a laptop with almost no data | Repeat both on the real server |

## Limits
| # | Limit |
|---|---|
| 6 | One server: any failure or update interrupts service |
| 7 | Messages are email and in-app only. No SMS or WhatsApp, so a mobile number cannot be verified; verify by email |
| 8 | No online payment; payments are recorded by staff |
| 9 | "Teleconsultation" is only a booking type; there is no video call |
| 10 | No ABDM/ABHA or FHIR exchange (deferred) |
| 11 | Clinics cannot switch patient reminders or lab notices off; only staff notices have switches |
| 12 | Clinics sharing one internet connection share one sign-in limit |
| 13 | AI agents have not been tried with a real AI application, only with a test client |

## Minor
| # | Issue |
|---|---|
| 14 | Opening the consultation or prescription of a visit not yet started shows the reason without a page heading |
| 15 | The browser tab title is "MediFlow" on every page |
| 16 | Checked in Chrome only; not in Safari, Firefox or on a physical phone, and not with a screen reader |
| 17 | The platform administrator's Tenants page was not included in the phone check |
| 18 | An allergy or other history item sent twice at the same instant is recorded twice; mark the extra one as entered in error |
