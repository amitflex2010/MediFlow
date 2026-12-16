import { useEffect, useState } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom'
import { useAuth } from '../lib/auth'
import { navFor } from '../lib/nav'
import { groupNav } from '../lib/navGroups'
import { useLoad } from '../lib/useLoad'
import { Icon } from './icons'
import { Button, buttonClass } from './ui'

export function Shell() {
  const { me, role, logout } = useAuth()
  const [open, setOpen] = useState(false)
  const { pathname } = useLocation()
  const { data: unread, reload } = useLoad<{ count: number }>('/me/notifications/unread', role === 'patient' || role === 'clinic_admin' || role === 'receptionist')
  useEffect(() => {
    reload() // on every page change, and when the notifications page marks something read
    window.addEventListener('notifications-changed', reload)
    return () => window.removeEventListener('notifications-changed', reload)
  }, [pathname, reload])
  const brand = <Link to="/" className="brand"><Icon name="logo" size={24} />MediFlow</Link>
  const initials = me?.full_name.split(' ').map((w) => w[0]).slice(0, 2).join('').toUpperCase()
  return (
    <div className={`app ${me ? 'signed-in' : 'signed-out'}`}>
      <a href="#content" className="skip-link">Skip to content</a>
      {me && (
        <nav id="main-nav" aria-label="Main" className={`sidebar${open ? ' open' : ''}`}>
          {brand}
          {groupNav(navFor(role)).map((g) => (
            <div className="nav-group" key={g.title}>
              {g.title && <h2>{g.title}</h2>}
              <ul>
                {g.items.map((n) => (
                  <li key={n.to}>
                    <NavLink to={n.to} end={n.to === '/'} className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`} onClick={() => setOpen(false)}>
                      <Icon name={n.icon} />{n.label}
                      {n.to === '/my/notifications' && !!unread?.count && <span className="badge">{unread.count}</span>}
                    </NavLink>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </nav>
      )}
      <div className="column">
        {/* the sign-in page carries its own name, and a link to itself would do nothing */}
        {(me || pathname !== '/login') && (
          <header className="topbar">
            {brand}
            {me && <button type="button" className="menu-toggle" aria-expanded={open} aria-controls="main-nav" onClick={() => setOpen(!open)}><Icon name="menu" />Menu</button>}
            {me ? (
              <>
                <span className="who">
                  <span className="avatar" aria-hidden="true">{initials}</span>
                  <span className="who-name">{me.full_name}<small>{role?.replace('_', ' ')}</small></span>
                </span>
                <Button variant="secondary" onClick={logout}>Sign out</Button>
              </>
            ) : (
              <NavLink to="/login" className={buttonClass('secondary')}><Icon name="signin" size={16} />Sign in</NavLink>
            )}
          </header>
        )}
        <main id="content" tabIndex={-1} className={`content${pathname === '/login' ? ' wide' : ''}`} key={pathname}><Outlet /></main>
      </div>
    </div>
  )
}
