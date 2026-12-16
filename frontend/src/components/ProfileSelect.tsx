export interface Profile { id: string; first_name: string; last_name: string | null; relationship: string; records_open?: boolean }

export const profileName = (p: Profile) => `${p.first_name} ${p.last_name ?? ''}`.trim() + (p.relationship === 'self' ? ' (me)' : ` (${p.relationship})`)

/** Which family member the page is about. */
export function ProfileSelect({ profiles, value, onChange, all }: { profiles: Profile[]; value: string; onChange: (id: string) => void; all?: string }) {
  return (
    <div style={{ marginBottom: '1rem' }}>
      <label htmlFor="profile"><strong>Family member</strong></label><br />
      <select id="profile" value={value} onChange={(e) => onChange(e.target.value)}>
        {all && <option value="">{all}</option>}
        {profiles.map((p) => <option key={p.id} value={p.id}>{profileName(p)}</option>)}
      </select>
    </div>
  )
}
