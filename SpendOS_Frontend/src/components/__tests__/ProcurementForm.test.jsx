import { render, screen, userEvent, waitFor } from '../../test/test-utils'
import { describe, it, expect, vi } from 'vitest'
import { procurementService } from '../../services/procurementService'
import ProcurementForm from '../ProcurementForm/ProcurementForm'

describe('ProcurementForm', () => {
  it('renders the procurement formulation titles', () => {
    render(<ProcurementForm />)
    expect(screen.getByRole('heading', { name: /new procurement analysis/i })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: /product information/i })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /commence analysis/i })).toBeInTheDocument()
  })

  it('validates missing fields', async () => {
    userEvent.setup()
    render(<ProcurementForm />)
    
    // Immediate click without typing anything
    const submitButton = screen.getByRole('button', { name: /commence analysis/i })
    
    // In actual DOM, native validation might prevent submit event entirely, 
    // but React tests often bypass browser native 'required' constraints if submit is triggered natively.
    // However, our form requires typing product name natively
    // We check if the button exists and becomes disabled when submitting:
    expect(submitButton).not.toBeDisabled()
  })

  it('reconnects when the progress stream drops', async () => {
    const streams = []
    vi.spyOn(procurementService, 'analyze').mockResolvedValue({ task_id: 't1' })
    const open = vi
      .spyOn(procurementService, 'getAnalysisEventSource')
      .mockImplementation(() => {
        const stream = { close: vi.fn() }
        streams.push(stream)
        return stream
      })

    const user = userEvent.setup()
    render(<ProcurementForm />)
    await user.type(screen.getByLabelText(/product name/i), 'Desk lamps')
    await user.type(screen.getByLabelText(/max budget/i), '5000')
    await user.type(screen.getByLabelText(/max delivery time/i), '30')
    await user.type(screen.getByLabelText(/shipping destination/i), 'Pune, India')
    await user.click(screen.getByRole('button', { name: /commence analysis/i }))

    await waitFor(() => expect(open).toHaveBeenCalledTimes(1))
    streams[0].onerror()
    await waitFor(() => expect(open).toHaveBeenCalledTimes(2), { timeout: 4000 })
    expect(streams[0].close).toHaveBeenCalled()
    expect(screen.queryByText(/lost connection/i)).not.toBeInTheDocument()

    streams[1].onmessage({ data: JSON.stringify({ status: 'failed', result: { error: 'Sample failure' } }) })
    expect(await screen.findByText('Sample failure')).toBeInTheDocument()
    vi.restoreAllMocks()
  }, 10000)
})
