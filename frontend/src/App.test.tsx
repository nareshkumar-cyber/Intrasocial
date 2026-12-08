import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import App from './App'
import { LoginPage } from './pages/LoginPage'

describe('IntraSocial Frontend Tests', () => {
  it('renders IntraSocial landing page', () => {
    const qc = new QueryClient()
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={['/']}>
          <App />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    expect(screen.getByText('IntraSocial')).toBeTruthy()
    expect(screen.getByText(/Multi-Tenant Isolation/i)).toBeTruthy()
  })

  it('validates login form inputs in Local LAN mode', async () => {
    render(
      <MemoryRouter>
        <LoginPage />
      </MemoryRouter>,
    )
    expect(screen.getByText(/Sign in to IntraSocial/i)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /Sign In/i }))
    expect(await screen.findByText(/Enter a valid organizational email/i)).toBeTruthy()
  })
})
