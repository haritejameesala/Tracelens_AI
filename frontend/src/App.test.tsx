import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import App from './App'

describe('investigation workspace sample', () => {
  it('labels fixture content as synthetic', () => {
    render(<App />)
    expect(screen.getByText(/All incident and telemetry details on this screen are synthetic demonstration data/)).toBeTruthy()
    expect(screen.getByText('Synthetic fixture evidence · no providers connected')).toBeTruthy()
  })
})
