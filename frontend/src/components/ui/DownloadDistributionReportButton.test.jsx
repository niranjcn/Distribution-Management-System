import { render, screen, waitFor, fireEvent } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import DownloadDistributionReportButton from './DownloadDistributionReportButton'

const { downloadDistributionExcelMock, getUsersMock, showToastMock } = vi.hoisted(() => ({
  downloadDistributionExcelMock: vi.fn(),
  getUsersMock: vi.fn(),
  showToastMock: vi.fn(),
}))

vi.mock('../../services/api', () => ({
  reportsAPI: {
    downloadDistributionExcel: downloadDistributionExcelMock,
  },
  usersAPI: {
    getUsers: getUsersMock,
  },
}))

vi.mock('../../context/NotificationContext', () => ({
  useNotifications: () => ({ showToast: showToastMock }),
}))

const openPicker = async (user) => {
  await user.click(screen.getByRole('button', { name: /download report/i }))
}

describe('DownloadDistributionReportButton', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    getUsersMock.mockResolvedValue({
      data: [
        { id: 7, name: 'Alpha' },
        { id: 8, name: 'Beta' },
      ],
    })
    downloadDistributionExcelMock.mockResolvedValue({
      blob: new Blob(['test'], {
        type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      }),
      contentDisposition:
        'attachment; filename=sub-distributor-device-report_all-time_20260101_000000.xlsx',
    })
    window.URL.createObjectURL = vi.fn(() => 'blob:test')
    window.URL.revokeObjectURL = vi.fn()
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
  })

  it('renders the download button', () => {
    render(<DownloadDistributionReportButton />)
    expect(screen.getByRole('button', { name: /download report/i })).toBeInTheDocument()
  })

  it('shows all date range presets when opened', async () => {
    const user = userEvent.setup()
    render(<DownloadDistributionReportButton />)

    await openPicker(user)

    expect(screen.getByText('Today')).toBeInTheDocument()
    expect(screen.getByText('Last 7 Days')).toBeInTheDocument()
    expect(screen.getByText('Last 30 Days')).toBeInTheDocument()
    expect(screen.getByText('Specific Year')).toBeInTheDocument()
    expect(screen.getByText('Custom Range')).toBeInTheDocument()
    expect(screen.getByText('All Time')).toBeInTheDocument()
  })

  it('downloads all-time report without date params', async () => {
    const user = userEvent.setup()
    render(<DownloadDistributionReportButton />)

    await openPicker(user)
    await user.click(screen.getByRole('button', { name: /download excel/i }))

    await waitFor(() => {
      expect(downloadDistributionExcelMock).toHaveBeenCalledWith({})
    })
    expect(showToastMock).toHaveBeenCalledWith('Sub-distributor report downloaded', 'success')
  })

  it('downloads a specific past year with full-year bounds', async () => {
    const user = userEvent.setup()
    const pastYear = new Date().getFullYear() - 1
    render(<DownloadDistributionReportButton />)

    await openPicker(user)
    await user.click(screen.getByText('Specific Year'))
    await user.selectOptions(screen.getByLabelText('Year'), String(pastYear))
    await user.click(screen.getByRole('button', { name: /download excel/i }))

    await waitFor(() => {
      expect(downloadDistributionExcelMock).toHaveBeenCalledWith({
        start_date: `${pastYear}-01-01`,
        end_date: `${pastYear}-12-31`,
      })
    })
  })

  it('warns and skips download when custom range is incomplete', async () => {
    const user = userEvent.setup()
    render(<DownloadDistributionReportButton />)

    await openPicker(user)
    await user.click(screen.getByText('Custom Range'))
    await user.click(screen.getByRole('button', { name: /download excel/i }))

    expect(showToastMock).toHaveBeenCalledWith('Select both a start and end date', 'warning')
    expect(downloadDistributionExcelMock).not.toHaveBeenCalled()
  })

  it('warns and skips download when custom start is after end', async () => {
    const user = userEvent.setup()
    render(<DownloadDistributionReportButton />)

    await openPicker(user)
    await user.click(screen.getByText('Custom Range'))

    const dateInputs = document.querySelectorAll('input[type="date"]')
    fireEvent.change(dateInputs[0], { target: { value: '2026-02-01' } })
    fireEvent.change(dateInputs[1], { target: { value: '2026-01-01' } })
    await user.click(screen.getByRole('button', { name: /download excel/i }))

    expect(showToastMock).toHaveBeenCalledWith(
      'Start date must be before or equal to end date',
      'warning'
    )
    expect(downloadDistributionExcelMock).not.toHaveBeenCalled()
  })

  it('downloads a valid custom range', async () => {
    const user = userEvent.setup()
    render(<DownloadDistributionReportButton />)

    await openPicker(user)
    await user.click(screen.getByText('Custom Range'))

    const dateInputs = document.querySelectorAll('input[type="date"]')
    fireEvent.change(dateInputs[0], { target: { value: '2026-01-01' } })
    fireEvent.change(dateInputs[1], { target: { value: '2026-01-31' } })
    await user.click(screen.getByRole('button', { name: /download excel/i }))

    await waitFor(() => {
      expect(downloadDistributionExcelMock).toHaveBeenCalledWith({
        start_date: '2026-01-01',
        end_date: '2026-01-31',
      })
    })
  })

  it('lists active sub-distributors and scopes the download to the selected one', async () => {
    const user = userEvent.setup()
    render(<DownloadDistributionReportButton />)

    await openPicker(user)

    await waitFor(() => {
      expect(screen.getByRole('option', { name: 'Alpha' })).toBeInTheDocument()
      expect(screen.getByRole('option', { name: 'Beta' })).toBeInTheDocument()
    })
    expect(getUsersMock).toHaveBeenCalledWith({
      role: 'sub_distributor',
      status: 'active',
      page_size: 10000,
    })

    await user.selectOptions(screen.getByLabelText('Sub-Distributor'), '7')
    await user.click(screen.getByRole('button', { name: /download excel/i }))

    await waitFor(() => {
      expect(downloadDistributionExcelMock).toHaveBeenCalledWith({
        sub_distributor_id: '7',
      })
    })
  })

  it('combines the selected sub-distributor with the date range', async () => {
    const user = userEvent.setup()
    render(<DownloadDistributionReportButton />)

    await openPicker(user)
    await waitFor(() => {
      expect(screen.getByRole('option', { name: 'Alpha' })).toBeInTheDocument()
    })
    await user.click(screen.getByText('Last 7 Days'))
    await user.selectOptions(screen.getByLabelText('Sub-Distributor'), '8')
    await user.click(screen.getByRole('button', { name: /download excel/i }))

    await waitFor(() => {
      const params = downloadDistributionExcelMock.mock.calls[0][0]
      expect(Object.keys(params).sort()).toEqual(['end_date', 'start_date', 'sub_distributor_id'])
      expect(params.sub_distributor_id).toBe('8')
    })
  })

  it('shows an error toast when the download fails', async () => {
    downloadDistributionExcelMock.mockRejectedValueOnce(new Error('Download failed'))
    const user = userEvent.setup()
    render(<DownloadDistributionReportButton />)

    await openPicker(user)
    await user.click(screen.getByRole('button', { name: /download excel/i }))

    await waitFor(() => {
      expect(showToastMock).toHaveBeenCalledWith('Download failed', 'error')
    })
  })
})
