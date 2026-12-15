import { NavLink, Outlet } from 'react-router-dom'
import { navFor, type Role } from '../lib/nav'

export function Shell({ role }: { role: Role | null }) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', minHeight: '100vh' }}>
      <header style={{ background: 'var(--c-primary)', color: '#fff', padding: '.75rem 1rem', display: 'flex', gap: '1.5rem', flexWrap: 'wrap', alignItems: 'center' }}>
        <strong>MediFlow</strong>
        <nav aria-label="Main" style={{ display: 'flex', gap: '1rem', flexWrap: 'wrap' }}>
          {navFor(role).map((n) => <NavLink key={n.to} to={n.to} style={{ color: '#fff' }}>{n.label}</NavLink>)}
          {!role && <NavLink to="/login" style={{ color: '#fff' }}>Login</NavLink>}
        </nav>
      </header>
      <main style={{ padding: '1.5rem', maxWidth: 960, width: '100%', margin: '0 auto' }}><Outlet /></main>
    </div>
  )
}
