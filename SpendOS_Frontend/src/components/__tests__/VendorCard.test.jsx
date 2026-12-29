import { render, screen } from '../../test/test-utils'
import { describe, it, expect } from 'vitest'
import VendorCard from '../Results/VendorCard'

describe('VendorCard', () => {
  it('marks the AI-written assessments as estimates', () => {
    render(
      <VendorCard
        vendor={{ vendor_name: 'Acme', risk_reasoning: 'Low risk.', reliability_reasoning: '92% on time.' }}
      />
    )
    expect(screen.getAllByText('AI estimate')).toHaveLength(2)
  })
})
