---
name: MediFlow
colors:
  background: "#f3f6f6"
  surface: "#ffffff"
  text: "#11282b"
  muted: "#4d6366"
  primary: "#0e6b66"
  primary-dark: "#094e4a"
  tint: "#e4f2f0"
rounded:
  control: 8px
  card: 12px
---

# MediFlow: calm clinical

White cards on soft grey. Deep teal marks actions and where you are. Tokens live in `frontend/src/index.css`.

- System font. Page title 1.625rem, section 1.125rem. Tabular figures.
- One primary button per page head (`buttonClass()`); everything else is `secondary`.
- Status is always a dot and a word (`<Status>`): amber waiting, violet with doctor, green done, red cancelled, blue confirmed.
- Page parts: `.page-head`, `.toolbar` (filters and search), `.panel` (a step or a section), `.counts` (filters that show totals).
- Menu: grouped left sidebar (`frontend/src/lib/navGroups.ts`), a drawer under 900px. Icons come from `frontend/src/components/icons.tsx`, one stroke.
- Motion: 120-250ms ease-out, off with reduced motion. No meaning by colour alone. Print hides the menu and top bar.
