import { useEffect, useState } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router-dom'
import { useAuth } from '../lib/auth'
import { navFor } from '../lib/nav'
import { useLoad } from '../lib/useLoad'
import { Button } from './ui'

export function Shell() {
  const { me, role, logout } = useAuth()
  const link = { color: '#fff' }
  const [open, setOpen] = useState(false)
  const { pathname } = useLocation()
  const { data: unread, reload } = useLoad<{ count: number }>('/me/notifications/unread', role === 'patient' || role === 'clinic_admin' || role === 'receptionist')
  useEffect(() => {
    reload() // on every page change, and when the notifications page marks something read
    window.addEventListener('notifications-changed', reload)
    return () => window.removeEventListener('notifications-changed', reload)
  }, [pathname, reload])
  return (
    <div style={{ display: 'flex', flexDirection: 'column', minHeight: '100vh' }}>
      <a href="#content" className="skip-link">Skip to content</a>
      <header style={{ background: 'var(--c-primary)', color: '#fff', padding: '.75rem 1rem', display: 'flex', gap: '1.5rem', flexWrap: 'wrap', alignItems: 'center' }}>
        <strong>MediFlow</strong>
        {me && <button className="menu-toggle" aria-expanded={open} aria-controls="main-nav" onClick={() => setOpen(!open)}>Menu</button>}
        <nav id="main-nav" aria-label="Main" className={`main-nav${open ? ' open' : ''}`} style={{ display: 'flex', gap: '1rem', flexWrap: 'wrap', flex: 1 }}>
          {navFor(role).map((n) => <NavLink key={n.to} to={n.to} style={link} onClick={() => setOpen(false)}>{n.label}{n.to === '/my/notifications' && !!unread?.count && ` (${unread.count})`}</NavLink>)}
        </nav>
        {me ? (
          <span>{me.full_name} ({role?.replace('_', ' ')}) <Button variant="secondary" onClick={logout}>Sign out</Button></span>
        ) : (
          <NavLink to="/login" style={link}>Sign in</NavLink>
        )}
      </header>
      <main id="content" tabIndex={-1} style={{ padding: 'clamp(.75rem, 3vw, 1.5rem)', maxWidth: 1000, width: '100%', margin: '0 auto' }}><Outlet /></main>
    </div>
  )
}
