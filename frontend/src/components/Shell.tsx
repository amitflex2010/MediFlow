import { useEffect, useState } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom'
import { useAuth } from '../lib/auth'
import { navFor } from '../lib/nav'
import { groupNav } from '../lib/navGroups'
import { useLoad } from '../lib/useLoad'
import { Icon } from './icons'
import { Avatar } from './portal'
import { buttonClass } from './ui'

const COLLAPSED = 'mediflow.menu-collapsed'
const remembered = () => { try { return localStorage.getItem(COLLAPSED) === '1' } catch { return false } }

export function Shell() {
  const { me, role, logout } = useAuth()
  const [open, setOpen] = useState(false)
  const [collapsed, setCollapsed] = useState(remembered)
  const { pathname } = useLocation()
  const hasInbox = role === 'patient' || role === 'clinic_admin' || role === 'receptionist'
  const { data: unread, reload } = useLoad<{ count: number }>('/me/notifications/unread', hasInbox)
  useEffect(() => {
    reload() // on every page change, and when the notifications page marks something read
    window.addEventListener('notifications-changed', reload)
    return () => window.removeEventListener('notifications-changed', reload)
  }, [pathname, reload])
  const collapse = () => {
    setCollapsed(!collapsed)
    try { localStorage.setItem(COLLAPSED, collapsed ? '0' : '1') } catch { /* private window: keep it for this visit */ }
  }

  const brand = <Link to="/" className="brand"><Icon name="logo" size={26} /><span>MediFlow</span></Link>
  const items = navFor(role)
  const here = items.filter((n) => (n.to === '/' ? pathname === '/' : pathname.startsWith(n.to))).pop()
  const myProfile = role === 'patient' ? '/my/profiles' : role === 'doctor' ? '/my/doctor' : null
  const closeMenu = () => document.getElementById('user-menu')?.hidePopover?.()
  const who = me && <><Avatar name={me.full_name} /><span className="who-name">{me.full_name}<small>{role?.replace('_', ' ')}</small></span></>

  return (
    <div className={`app ${me ? 'signed-in' : 'signed-out'}${collapsed ? ' collapsed' : ''}`}>
      <a href="#content" className="skip-link">Skip to content</a>
      {me && (
        <nav id="main-nav" aria-label="Main" className={`sidebar${open ? ' open' : ''}`}>
          <div className="sidebar-head">
            {brand}
            <button type="button" className="collapse" aria-pressed={collapsed} aria-label="Collapse menu" title={collapsed ? 'Expand menu' : 'Collapse menu'} onClick={collapse}>
              <Icon name={collapsed ? 'right' : 'left'} size={16} />
            </button>
          </div>
          <div className="sidebar-scroll">
            {groupNav(items).map((g) => (
              <div className="nav-group" key={g.title}>
                {g.title && <h2>{g.title}</h2>}
                <ul>
                  {g.items.map((n) => (
                    <li key={n.to}>
                      <NavLink to={n.to} end={n.to === '/'} title={collapsed ? n.label : undefined} className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`} onClick={() => setOpen(false)}>
                        <Icon name={n.icon} /><span className="nav-text">{n.label}</span>
                        {n.to === '/my/notifications' && !!unread?.count && <span className="badge">{unread.count}</span>}
                      </NavLink>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
          {myProfile
            ? <Link to={myProfile} className="sidebar-who" title={me.full_name} onClick={() => setOpen(false)}>{who}</Link>
            : <div className="sidebar-who" title={me.full_name}>{who}</div>}
        </nav>
      )}
      <div className="column">
        {/* the sign-in page carries its own name, and a link to itself would do nothing */}
        {(me || pathname !== '/login') && (
          <header className="topbar">
            {brand}
            {me ? (
              <>
                <button type="button" className="menu-toggle" aria-expanded={open} aria-controls="main-nav" onClick={() => setOpen(!open)}><Icon name="menu" />Menu</button>
                <p className="crumb">{here?.label}</p>
                {hasInbox && (
                  <Link to="/my/notifications" className="bell" aria-label={unread?.count ? `Notifications, ${unread.count} unread` : 'Notifications'}>
                    <Icon name="bell" size={20} />{!!unread?.count && <span className="badge">{unread.count}</span>}
                  </Link>
                )}
                <button type="button" className="who" popoverTarget="user-menu">{who}<Icon name="down" size={16} /></button>
                <div id="user-menu" popover="auto" className="menu">
                  <p><strong>{me.full_name}</strong><br /><small>{me.email}</small></p>
                  {myProfile && <Link to={myProfile} onClick={closeMenu}><Icon name="people" />My profile</Link>}
                  {hasInbox && <Link to="/my/notifications" onClick={closeMenu}><Icon name="bell" />Notifications</Link>}
                  <button type="button" onClick={() => { closeMenu(); logout() }}><Icon name="signout" />Sign out</button>
                </div>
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
