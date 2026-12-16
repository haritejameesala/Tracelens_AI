import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import App from './App'

describe('TraceLens incident response console', () => {
  afterEach(cleanup)

  it('renders the team overview and identifies fixture data', () => {
    render(<App />)
    expect(screen.getByRole('heading', { name: 'Platform reliability' })).toBeTruthy()
    expect(screen.getByRole('heading', { name: 'Active incidents' })).toBeTruthy()
    expect(screen.getAllByText('INC-014')).toHaveLength(2)
    expect(screen.getByText('Demo data is labeled synthetic. No live providers are connected.')).toBeTruthy()
  })

  it('reveals related alert signals and switches telemetry workbench tabs', () => {
    const { container } = render(<App />)

    fireEvent.click(screen.getByRole('button', { name: /Show related signals/ }))
    expect(screen.getByText('Database pool saturation')).toBeTruthy()
    expect(container.querySelectorAll('.related-alert-row')).toHaveLength(3)

    fireEvent.click(screen.getByRole('tab', { name: /Structured logs/ }))
    fireEvent.change(screen.getByRole('textbox', { name: 'Filter structured logs' }), { target: { value: 'tr-8b2f1d7c' } })
    expect(container.querySelectorAll('.log-line')).toHaveLength(2)
  })

  it('keeps proposed mitigation behind an explicit human decision', () => {
    render(<App />)

    fireEvent.click(screen.getByRole('button', { name: 'Reject' }))
    expect(screen.getByRole('status').textContent).toContain('Mitigation rejected. No changes were made.')
  })

  it('shows a local approval without claiming an execution occurred', () => {
    render(<App />)

    fireEvent.click(screen.getByRole('button', { name: /Approve & Execute/ }))
    expect(screen.getByRole('status').textContent).toContain('Approved locally; no command was executed')
  })
})
