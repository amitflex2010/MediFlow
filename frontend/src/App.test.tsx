import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import { Shell } from './components/Shell'
import { Alert, Table } from './components/ui'
import { navFor } from './lib/nav'
import { Login } from './pages/Login'

describe('ui', () => {
  it('renders login form with labelled fields', () => {
    render(<MemoryRouter><Login /></MemoryRouter>)
    expect(screen.getByLabelText('Email')).toBeInTheDocument()
    expect(screen.getByLabelText('Password')).toBeInTheDocument()
  })
  it('shows empty state in table', () => {
    render(<Table columns={[]} rows={[]} rowKey={() => ''} empty="Nothing here" />)
    expect(screen.getByText('Nothing here')).toBeInTheDocument()
  })
  it('alert text is not color-only', () => {
    render(<Alert kind="error">boom</Alert>)
    expect(screen.getByRole('alert')).toHaveTextContent('Error: boom')
  })
  it('nav is role aware', () => {
    expect(navFor('super_admin').map((n) => n.label)).toContain('Tenants')
    expect(navFor('patient').map((n) => n.label)).not.toContain('Tenants')
    expect(navFor(null)).toEqual([])
  })
  it('shell shows login link when unauthenticated', () => {
    vi.stubGlobal('fetch', vi.fn())
    render(<MemoryRouter><Shell role={null} /></MemoryRouter>)
    expect(screen.getByText('Login')).toBeInTheDocument()
  })
})
