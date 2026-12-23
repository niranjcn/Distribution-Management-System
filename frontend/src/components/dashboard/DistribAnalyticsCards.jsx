import { Fragment, useMemo, useState } from 'react'
import { ChevronDown, ChevronRight, ChevronUp, Factory } from 'lucide-react'

const VENDOR_PREVIEW_COUNT = 5
const numberFormat = new Intl.NumberFormat('en-IN')

const formatCount = (value) => numberFormat.format(Number(value) || 0)

const percentOf = (part, total) => (total > 0 ? Math.round((part / total) * 100) : 0)

const SplitBar = ({ sent, remaining, className = '' }) => {
  const sentShare = percentOf(sent, sent + remaining)

  return (
    <div className={`h-2 w-full overflow-hidden rounded-full bg-gray-100 ${className}`}>
      <div className="flex h-full w-full">
        <div className="h-full bg-indigo-500" style={{ width: `${sentShare}%` }} />
        <div className="h-full bg-emerald-400" style={{ width: `${100 - sentShare}%` }} />
      </div>
    </div>
  )
}

const Legend = () => (
  <div className="flex items-center gap-4 text-[11px] font-medium text-gray-500">
    <span className="inline-flex items-center gap-1.5">
      <span className="h-2 w-2 rounded-full bg-indigo-500" />
      Sent
    </span>
    <span className="inline-flex items-center gap-1.5">
      <span className="h-2 w-2 rounded-full bg-emerald-400" />
      Remaining
    </span>
  </div>
)

const SummaryTile = ({ label, value, description, tone }) => (
  <div className={`rounded-xl border p-4 ${tone}`}>
    <p className="text-[11px] font-semibold uppercase tracking-wider opacity-70">{label}</p>
    <p className="mt-1 text-2xl font-bold tabular-nums">{formatCount(value)}</p>
    <p className="mt-0.5 text-xs opacity-60">{description}</p>
  </div>
)

const valueTone = (value, tone) => (value > 0 ? tone : 'text-gray-400')

const DistribAnalyticsCards = ({ data }) => {
  const [expandedTypes, setExpandedTypes] = useState(() => new Set())
  const [expandedVendors, setExpandedVendors] = useState(() => new Set())

  const types = data?.device_type_summary || []
  const vendorsByType = useMemo(() => {
    const grouped = {}
    ;(data?.global_breakdown || []).forEach((row) => {
      if (!grouped[row.device_type]) grouped[row.device_type] = []
      grouped[row.device_type].push(row)
    })
    return grouped
  }, [data])

  if (!data) return null

  const summary = data.global || {}
  const totalSent = summary.sent_total ?? 0
  const totalConfirmed = summary.sent_confirmed ?? 0
  const totalAwaiting = summary.sent_awaiting ?? 0
  const totalRemaining = summary.free_pdic_stock ?? 0
  const totalTypes = summary.device_types ?? types.length
  const totalVendors = summary.vendors ?? 0
  const grandTotal = totalSent + totalRemaining

  const toggleType = (deviceType) => {
    setExpandedTypes((prev) => {
      const next = new Set(prev)
      if (next.has(deviceType)) next.delete(deviceType)
      else next.add(deviceType)
      return next
    })
  }

  const toggleVendors = (deviceType) => {
    setExpandedVendors((prev) => {
      const next = new Set(prev)
      if (next.has(deviceType)) next.delete(deviceType)
      else next.add(deviceType)
      return next
    })
  }

  return (
    <div className="space-y-4 animate-slideUp">
      <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        <SummaryTile
          label="Sent"
          value={totalSent}
          description={`Confirmed ${formatCount(totalConfirmed)} · Awaiting ${formatCount(totalAwaiting)}`}
          tone="border-indigo-200 bg-gradient-to-br from-indigo-50 to-white text-indigo-700"
        />
        <SummaryTile
          label="Remaining Available"
          value={totalRemaining}
          description="Free PDIC stock, not locked"
          tone="border-emerald-200 bg-gradient-to-br from-emerald-50 to-white text-emerald-700"
        />
        <SummaryTile
          label="Device Types"
          value={totalTypes}
          description="Across devices in range"
          tone="border-blue-200 bg-gradient-to-br from-blue-50 to-white text-blue-700"
        />
        <SummaryTile
          label="Vendors"
          value={totalVendors}
          description="Across all device types"
          tone="border-slate-200 bg-gradient-to-br from-slate-50 to-white text-slate-700"
        />
      </div>

      <div className="overflow-hidden rounded-xl border border-gray-200 bg-white shadow-sm">
        <div className="flex flex-col gap-2 border-b border-gray-200 px-5 py-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h3 className="text-base font-semibold text-gray-800">Device Type Report</h3>
            <p className="text-xs text-gray-500">
              Sent (confirmed + awaiting receipt) vs remaining free PDIC stock, with vendor split
            </p>
          </div>
          <Legend />
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-gray-200 bg-gray-50 text-[11px] font-semibold uppercase tracking-wider text-gray-500">
                <th className="px-5 py-2.5 text-left">Device Type</th>
                <th className="px-4 py-2.5 text-right">Sent</th>
                <th className="hidden px-4 py-2.5 text-right sm:table-cell">Confirmed</th>
                <th className="px-4 py-2.5 text-right">Awaiting</th>
                <th className="px-4 py-2.5 text-right">Remaining</th>
                <th className="hidden px-4 py-2.5 text-right md:table-cell">Total</th>
                <th className="hidden w-44 px-4 py-2.5 text-left lg:table-cell">Split</th>
                <th className="w-10 px-2 py-2.5" />
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100">
              {types.length === 0 && (
                <tr>
                  <td colSpan={8} className="px-5 py-6 text-center text-sm text-gray-500">
                    No devices match the selected range.
                  </td>
                </tr>
              )}
              {types.map((item) => {
                const vendors = vendorsByType[item.device_type] || []
                const isOpen = expandedTypes.has(item.device_type)
                const isShowingAll = expandedVendors.has(item.device_type)
                const visibleVendors = isShowingAll ? vendors : vendors.slice(0, VENDOR_PREVIEW_COUNT)
                const sent = item.sent_total || 0
                const confirmed = item.sent_confirmed || 0
                const awaiting = item.sent_awaiting || 0
                const remaining = item.available || 0
                const typeTotal = sent + remaining

                return (
                  <Fragment key={item.device_type}>
                    <tr
                      onClick={() => toggleType(item.device_type)}
                      onKeyDown={(event) => {
                        if (event.key === 'Enter' || event.key === ' ') {
                          event.preventDefault()
                          toggleType(item.device_type)
                        }
                      }}
                      tabIndex={0}
                      className="cursor-pointer transition-colors hover:bg-gray-50 focus:bg-gray-50 focus:outline-none"
                    >
                      <td className="px-5 py-3">
                        <p className="font-semibold text-gray-800">{item.device_type}</p>
                        <p className="mt-0.5 text-xs text-gray-500">
                          {vendors.length} vendor{vendors.length === 1 ? '' : 's'}
                        </p>
                      </td>
                      <td className="px-4 py-3 text-right font-semibold text-indigo-700 tabular-nums">
                        {formatCount(sent)}
                      </td>
                      <td
                        className={`hidden px-4 py-3 text-right font-semibold tabular-nums sm:table-cell ${valueTone(
                          confirmed,
                          'text-indigo-600'
                        )}`}
                      >
                        {formatCount(confirmed)}
                      </td>
                      <td
                        className={`px-4 py-3 text-right font-semibold tabular-nums ${valueTone(
                          awaiting,
                          'text-amber-600'
                        )}`}
                      >
                        {formatCount(awaiting)}
                      </td>
                      <td className="px-4 py-3 text-right font-semibold text-emerald-700 tabular-nums">
                        {formatCount(remaining)}
                      </td>
                      <td className="hidden px-4 py-3 text-right text-gray-600 tabular-nums md:table-cell">
                        {formatCount(typeTotal)}
                      </td>
                      <td className="hidden px-4 py-3 lg:table-cell">
                        <SplitBar sent={sent} remaining={remaining} />
                        <p className="mt-1 text-[11px] text-gray-400">
                          {percentOf(sent, typeTotal)}% sent
                        </p>
                      </td>
                      <td className="px-2 py-3 text-gray-400">
                        {isOpen ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                      </td>
                    </tr>

                    {isOpen && (
                      <tr>
                        <td colSpan={8} className="bg-slate-50/70 px-5 py-4">
                          <div className="overflow-hidden rounded-lg border border-gray-200 bg-white">
                            <div className="flex items-center justify-between border-b border-gray-100 bg-gray-50 px-4 py-2.5">
                              <p className="text-[11px] font-semibold uppercase tracking-wider text-gray-500">
                                {item.device_type} · Vendor split
                              </p>
                              <Legend />
                            </div>
                            <table className="w-full text-sm">
                              <thead>
                                <tr className="text-[10px] font-semibold uppercase tracking-wider text-gray-400">
                                  <th className="px-4 py-2 text-left">Vendor</th>
                                  <th className="px-4 py-2 text-right">Sent</th>
                                  <th className="hidden px-4 py-2 text-right sm:table-cell">Confirmed</th>
                                  <th className="px-4 py-2 text-right">Awaiting</th>
                                  <th className="px-4 py-2 text-right">Remaining</th>
                                  <th className="hidden w-40 px-4 py-2 text-left lg:table-cell">Split</th>
                                </tr>
                              </thead>
                              <tbody className="divide-y divide-gray-100">
                                {visibleVendors.map((vendor) => {
                                  const vendorSent = vendor.sent_total || 0
                                  const vendorConfirmed = vendor.sent_confirmed || 0
                                  const vendorAwaiting = vendor.sent_awaiting || 0
                                  const vendorRemaining = vendor.in_pdic || 0

                                  return (
                                    <tr key={`${item.device_type}-${vendor.manufacturer}`} className="hover:bg-gray-50">
                                      <td className="px-4 py-2.5 text-gray-700">
                                        <span className="inline-flex items-center gap-1.5">
                                          <Factory className="h-3.5 w-3.5 text-gray-400" />
                                          {vendor.manufacturer}
                                        </span>
                                      </td>
                                      <td className="px-4 py-2.5 text-right font-semibold text-indigo-700 tabular-nums">
                                        {formatCount(vendorSent)}
                                      </td>
                                      <td
                                        className={`hidden px-4 py-2.5 text-right font-semibold tabular-nums sm:table-cell ${valueTone(
                                          vendorConfirmed,
                                          'text-indigo-600'
                                        )}`}
                                      >
                                        {formatCount(vendorConfirmed)}
                                      </td>
                                      <td
                                        className={`px-4 py-2.5 text-right font-semibold tabular-nums ${valueTone(
                                          vendorAwaiting,
                                          'text-amber-600'
                                        )}`}
                                      >
                                        {formatCount(vendorAwaiting)}
                                      </td>
                                      <td className="px-4 py-2.5 text-right font-semibold text-emerald-700 tabular-nums">
                                        {formatCount(vendorRemaining)}
                                      </td>
                                      <td className="hidden px-4 py-2.5 lg:table-cell">
                                        <SplitBar sent={vendorSent} remaining={vendorRemaining} />
                                      </td>
                                    </tr>
                                  )
                                })}
                              </tbody>
                            </table>
                            {vendors.length > VENDOR_PREVIEW_COUNT && (
                              <div className="border-t border-gray-100 px-4 py-2">
                                <button
                                  type="button"
                                  onClick={() => toggleVendors(item.device_type)}
                                  className="inline-flex items-center gap-1 text-xs font-semibold text-indigo-600 hover:text-indigo-800"
                                >
                                  {isShowingAll ? (
                                    <>
                                      <ChevronUp className="h-3.5 w-3.5" /> Show fewer vendors
                                    </>
                                  ) : (
                                    <>
                                      <ChevronDown className="h-3.5 w-3.5" /> Show all {vendors.length} vendors
                                    </>
                                  )}
                                </button>
                              </div>
                            )}
                          </div>
                        </td>
                      </tr>
                    )}
                  </Fragment>
                )
              })}
            </tbody>
            <tfoot>
              <tr className="border-t-2 border-gray-200 bg-gray-50 text-sm">
                <td className="px-5 py-3 font-semibold text-gray-700">All device types</td>
                <td className="px-4 py-3 text-right font-bold text-indigo-700 tabular-nums">
                  {formatCount(totalSent)}
                </td>
                <td className="hidden px-4 py-3 text-right font-bold text-indigo-600 tabular-nums sm:table-cell">
                  {formatCount(totalConfirmed)}
                </td>
                <td className="px-4 py-3 text-right font-bold text-amber-600 tabular-nums">
                  {formatCount(totalAwaiting)}
                </td>
                <td className="px-4 py-3 text-right font-bold text-emerald-700 tabular-nums">
                  {formatCount(totalRemaining)}
                </td>
                <td className="hidden px-4 py-3 text-right font-semibold text-gray-700 tabular-nums md:table-cell">
                  {formatCount(grandTotal)}
                </td>
                <td className="hidden px-4 py-3 lg:table-cell">
                  <SplitBar sent={totalSent} remaining={totalRemaining} />
                  <p className="mt-1 text-[11px] text-gray-400">
                    {percentOf(totalSent, grandTotal)}% sent
                  </p>
                </td>
                <td />
              </tr>
            </tfoot>
          </table>
        </div>
      </div>
    </div>
  )
}

export default DistribAnalyticsCards
