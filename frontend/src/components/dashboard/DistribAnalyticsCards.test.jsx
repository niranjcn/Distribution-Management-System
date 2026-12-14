import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, it, expect } from 'vitest'
import DistribAnalyticsCards from './DistribAnalyticsCards'

const data = {
  global: {
    sent_total: 300,
    sent_confirmed: 180,
    sent_awaiting: 120,
    free_pdic_stock: 700,
    device_types: 2,
    vendors: 2,
  },
  device_type_summary: [
    { device_type: 'ONT', available: 400, sent_total: 200, sent_confirmed: 120, sent_awaiting: 80 },
    { device_type: 'STB', available: 300, sent_total: 100, sent_confirmed: 60, sent_awaiting: 40 },
  ],
  global_breakdown: [
    {
      device_type: 'ONT',
      manufacturer: 'Huawei',
      in_pdic: 400,
      sent_total: 200,
      sent_confirmed: 120,
      sent_awaiting: 80,
    },
    {
      device_type: 'STB',
      manufacturer: 'Skyworth',
      in_pdic: 300,
      sent_total: 100,
      sent_confirmed: 60,
      sent_awaiting: 40,
    },
  ],
}

describe('DistribAnalyticsCards', () => {
  it('shows sent total split into confirmed and awaiting with free PDIC stock', () => {
    render(<DistribAnalyticsCards data={data} />)

    const sentTile = screen.getByText('Confirmed 180 · Awaiting 120').parentElement
    expect(sentTile).toHaveTextContent('300')

    const remainingTile = screen.getByText('Free PDIC stock, not locked').parentElement
    expect(remainingTile).toHaveTextContent('700')
  })

  it('renders confirmed and awaiting columns per device type', () => {
    render(<DistribAnalyticsCards data={data} />)

    const ontRow = screen.getByText('ONT').closest('tr')
    expect(within(ontRow).getByText('200')).toBeInTheDocument()
    expect(within(ontRow).getByText('120')).toBeInTheDocument()
    expect(within(ontRow).getByText('80')).toBeInTheDocument()
    expect(within(ontRow).getByText('400')).toBeInTheDocument()
    expect(within(ontRow).getByText('600')).toBeInTheDocument()
  })

  it('shows vendor-level confirmed and awaiting counts when expanded', async () => {
    const user = userEvent.setup()
    render(<DistribAnalyticsCards data={data} />)

    await user.click(screen.getByText('ONT'))

    const vendorRow = screen.getByText('Huawei').closest('tr')
    expect(within(vendorRow).getByText('200')).toBeInTheDocument()
    expect(within(vendorRow).getByText('120')).toBeInTheDocument()
    expect(within(vendorRow).getByText('80')).toBeInTheDocument()
    expect(within(vendorRow).getByText('400')).toBeInTheDocument()
  })

  it('renders an empty state when no devices match', () => {
    render(<DistribAnalyticsCards data={{ global: {}, device_type_summary: [], global_breakdown: [] }} />)

    expect(screen.getByText('No devices match the selected range.')).toBeInTheDocument()
  })
})
