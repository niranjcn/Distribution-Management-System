import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, it, expect } from 'vitest'
import SubDistributorBreakdown from './SubDistributorBreakdown'

const data = {
  sub_distributors: [
    {
      holder_id: 1,
      holder_name: 'Alpha',
      sent_total: 150,
      sent_confirmed: 100,
      sent_awaiting: 50,
      in_hand: 70,
      device_types: 1,
      vendors: 1,
    },
    {
      holder_id: 2,
      holder_name: 'Idle',
      sent_total: 0,
      sent_confirmed: 0,
      sent_awaiting: 0,
      in_hand: 0,
      device_types: 0,
      vendors: 0,
    },
  ],
  sub_distributor_breakdown: [
    {
      holder_id: 1,
      holder_name: 'Alpha',
      device_type: 'ONT',
      manufacturer: 'Huawei',
      sent_total: 150,
      sent_confirmed: 100,
      sent_awaiting: 50,
      in_hand: 70,
    },
  ],
}

describe('SubDistributorBreakdown', () => {
  it('shows sent, awaiting, and in-hand totals for active holders only', () => {
    render(<SubDistributorBreakdown data={data} />)

    expect(screen.getByText('Alpha')).toBeInTheDocument()
    expect(screen.queryByText('Idle')).not.toBeInTheDocument()

    const sentTile = screen.getByText('Confirmed 100 · Awaiting 50').parentElement
    expect(sentTile).toHaveTextContent('150')

    const awaitingTile = screen.getByText('Awaiting Confirmation').parentElement
    expect(awaitingTile).toHaveTextContent('50')

    const inHandTile = screen.getByText('Currently held by holders').parentElement
    expect(inHandTile).toHaveTextContent('70')
  })

  it('renders confirmed and awaiting per holder row', () => {
    render(<SubDistributorBreakdown data={data} />)

    const holderRow = screen.getByText('Alpha').closest('button')
    expect(within(holderRow).getByText('150')).toBeInTheDocument()
    expect(within(holderRow).getByText('100')).toBeInTheDocument()
    expect(within(holderRow).getByText('50')).toBeInTheDocument()
    expect(within(holderRow).getByText('70')).toBeInTheDocument()
  })

  it('expands into type and vendor rows with confirmed and awaiting counts', async () => {
    const user = userEvent.setup()
    render(<SubDistributorBreakdown data={data} />)

    await user.click(screen.getByText('Alpha'))

    expect(screen.getByText('Huawei')).toBeInTheDocument()

    const vendorRow = screen.getByText('Huawei').closest('tr')
    expect(within(vendorRow).getByText('150')).toBeInTheDocument()
    expect(within(vendorRow).getByText('100')).toBeInTheDocument()
    expect(within(vendorRow).getByText('50')).toBeInTheDocument()
    expect(within(vendorRow).getByText('70')).toBeInTheDocument()
  })

  it('filters holders by search', async () => {
    const user = userEvent.setup()
    render(<SubDistributorBreakdown data={data} />)

    await user.type(screen.getByPlaceholderText('Find sub-distributor'), 'zzz')

    expect(screen.getByText('No sub-distributors match your search.')).toBeInTheDocument()
  })
})
