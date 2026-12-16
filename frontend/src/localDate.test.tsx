import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import * as auth from './lib/auth'
import { Register } from './pages/Register'

// the zone is read from the environment; this project does not carry Node's types
declare const process: { env: Record<string, string | undefined> }

describe('just after midnight in India', () => {
  const zone = process.env.TZ
  afterEach(() => { vi.useRealTimers(); process.env.TZ = zone })

  it('lets a date of birth be today, not only up to the UTC date', () => {
    process.env.TZ = 'Asia/Kolkata'
    vi.useFakeTimers()
    vi.setSystemTime(new Date('2027-01-01T20:00:00Z')) // 01:30 on 2 January in India
    vi.spyOn(auth, 'useAuth').mockReturnValue({ me: null, role: null, adoptToken: vi.fn() } as never)
    render(<MemoryRouter><Register /></MemoryRouter>)
    expect(screen.getByLabelText(/date of birth/i).getAttribute('max')).toBe('2027-01-02')
  })
})
