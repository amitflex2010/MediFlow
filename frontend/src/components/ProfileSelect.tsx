import { Choice } from './portal'

export interface Profile { id: string; first_name: string; last_name: string | null; relationship: string; records_open?: boolean }

export const profileName = (p: Profile) => `${p.first_name} ${p.last_name ?? ''}`.trim() + (p.relationship === 'self' ? ' (me)' : ` (${p.relationship})`)

/** Which family member the page is about. */
export function ProfileSelect({ profiles, value, onChange, all, legend = 'Family member' }: { profiles: Profile[]; value: string; onChange: (id: string) => void; all?: string; legend?: string }) {
  const options: [string, string][] = profiles.map((p) => [p.id, profileName(p)])
  return <Choice legend={legend} avatars value={value} onChange={onChange} options={all ? [['', all], ...options] : options} />
}
