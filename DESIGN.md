---
name: MediFlow
colors:
  background: "#f1f5f6"
  surface: "#ffffff"
  text: "#11282b"
  muted: "#4d6366"
  primary: "#0e6b66"
  primary-dark: "#094e4a"
  tint: "#e4f2f0"
  menu-top: "#0c4a47"
  menu-bottom: "#08302f"
rounded:
  control: 9px
  card: 14px
---

# MediFlow: a calm clinical portal

A deep teal menu beside soft grey pages with white, softly shadowed cards. Teal marks actions and where you are. Tokens live in `frontend/src/index.css`.

## Typography

System font. Page title 1.625rem, section 1.125rem, card title 1.05rem. Tabular figures.

## Components

- Shared pieces are in `frontend/src/components/portal.tsx`: `PageHead` (icon tile, title, one-line lead, actions), `Card` (icon, title, link), `Avatar`, `DateTile`, `Choice` (pill radios), `Tabs`.
- Lists inside cards use `.rows`: picture or date, words, then actions. Facts use `.chips` and `.pill`.
- Family member: always `ProfileSelect` (pills with initials), never a dropdown.
- Dates: `FormField type="date"` or `DateInput` (typed or picked from the calendar). Dropdowns are native `select`, drawn by the page where the browser supports it.
- One primary button per page head (`buttonClass()`); everything else is `secondary`.
- Status is always a dot and a word (`<Status>`): amber waiting, violet with doctor, green done, red cancelled, blue confirmed.
- Staff page parts: `.page-head`, `.toolbar` (filters and search), `.panel`, `.counts` (filters that show totals).

## Layout

- Menu: grouped, fixed on the left (`frontend/src/lib/navGroups.ts`), can be narrowed to icons, a drawer under 900px. Profile card at its foot. Icons come from `frontend/src/components/icons.tsx`, one stroke.
- Top bar: current section, notifications, account menu.

Motion is 120-250ms ease-out and off with reduced motion. No meaning by colour alone. Print hides the menu and top bar.
