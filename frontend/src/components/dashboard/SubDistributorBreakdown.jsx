import { useMemo, useState } from 'react'
import { ChevronDown, ChevronRight, Factory, Search, Truck } from 'lucide-react'
import Card from '../ui/Card'

const numberFormat = new Intl.NumberFormat('en-IN')

const formatCount = (value) => numberFormat.format(Number(value) || 0)

const percentOf = (part, total) => (total > 0 ? Math.round((part / total) * 100) : 0)

const valueTone = (value, tone) => (value > 0 ? tone : 'text-gray-400')

const ReceivedBar = ({ confirmed, awaiting, className = '' }) => {
  const sent = confirmed + awaiting
  const confirmedShare = percentOf(confirmed, sent)

  return (
    <div className={`h-2 w-full overflow-hidden rounded-full bg-gray-100 ${className}`}>
      {sent > 0 && (
        <div className="flex h-full w-full">
          <div className="h-full bg-indigo-500" style={{ width: `${confirmedShare}%` }} />
          <div className="h-full bg-amber-400" style={{ width: `${100 - confirmedShare}%` }} />
        </div>
      )}
    </div>
  )
}

const SummaryTile = ({ label, value, description, tone }) => (
  <div className={`rounded-xl border p-4 ${tone}`}>
    <p className="text-[11px] font-semibold uppercase tracking-wider opacity-70">{label}</p>
    <p className="mt-1 text-2xl font-bold tabular-nums">{formatCount(value)}</p>
    <p className="mt-0.5 text-xs opacity-60">{description}</p>
  </div>
)

const Metric = ({ label, value, tone }) => (
  <span className="text-right">
    <span className="block text-[10px] font-semibold uppercase tracking-wider text-gray-400">{label}</span>
    <span className={`text-sm font-bold tabular-nums ${tone}`}>{formatCount(value)}</span>
  </span>
)

const SubDistributorBreakdown = ({ data }) => {
  const [expanded, setExpanded] = useState(() => new Set())
  const [search, setSearch] = useState('')

  const typeDetails = useMemo(() => {
    const byHolder = new Map()
    ;(data?.sub_distributor_breakdown || []).forEach((row) => {
      let types = byHolder.get(row.holder_id)
      if (!types) {
        types = new Map()
        byHolder.set(row.holder_id, types)
      }
      let type = types.get(row.device_type)
      if (!type) {
        type = {
          device_type: row.device_type,
          sent_total: 0,
          sent_confirmed: 0,
          sent_awaiting: 0,
          in_hand: 0,
          vendors: [],
        }
        types.set(row.device_type, type)
      }
      type.sent_total += row.sent_total || 0
      type.sent_confirmed += row.sent_confirmed || 0
      type.sent_awaiting += row.sent_awaiting || 0
      type.in_hand += row.in_hand || 0
      type.vendors.push(row)
    })
    return byHolder
  }, [data])

  const holders = useMemo(
    () =>
      (data?.sub_distributors || []).filter(
        (holder) => (holder.sent_total || 0) > 0 || (holder.in_hand || 0) > 0
      ),
    [data]
  )

  const filteredHolders = useMemo(() => {
    const term = search.trim().toLowerCase()
    if (!term) return holders
    return holders.filter((holder) => holder.holder_name?.toLowerCase().includes(term))
  }, [holders, search])

  const sentTotal = holders.reduce((sum, holder) => sum + (holder.sent_total || 0), 0)
  const confirmedTotal = holders.reduce((sum, holder) => sum + (holder.sent_confirmed || 0), 0)
  const awaitingTotal = holders.reduce((sum, holder) => sum + (holder.sent_awaiting || 0), 0)
  const inHandTotal = holders.reduce((sum, holder) => sum + (holder.in_hand || 0), 0)

  const toggle = (holderId) => {
    setExpanded((prev) => {
      const next = new Set(prev)
      if (next.has(holderId)) next.delete(holderId)
      else next.add(holderId)
      return next
    })
  }

  return (
    <Card
      title="Devices by Sub-Distributor"
      subtitle="Sent vs in-hand stock per sub-distributor, with confirmed/awaiting split by type and vendor"
      icon={Truck}
      action={
        <div className="relative">
          <Search className="w-4 h-4 text-gray-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Find sub-distributor"
            className="w-full sm:w-64 rounded-lg border border-gray-300 bg-white pl-9 pr-3 py-2 text-sm text-gray-700 placeholder-gray-400 focus:border-green-500 focus:outline-none focus:ring-1 focus:ring-green-500"
          />
        </div>
      }
    >
      <div className="mb-5 grid gap-2 rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 text-xs text-slate-600 sm:grid-cols-2">
        <p className="flex items-start gap-2">
          <span className="mt-1 h-2 w-2 flex-shrink-0 rounded-full bg-indigo-500" />
          <span>
            <span className="font-semibold text-slate-700">Sent</span> — devices sent to the
            sub-distributor in approved or awaiting-receipt distributions.
          </span>
        </p>
        <p className="flex items-start gap-2">
          <span className="mt-1 h-2 w-2 flex-shrink-0 rounded-full bg-sky-500" />
          <span>
            <span className="font-semibold text-slate-700">Confirmed</span> — the sub-distributor
            confirmed receipt of the sent devices.
          </span>
        </p>
        <p className="flex items-start gap-2">
          <span className="mt-1 h-2 w-2 flex-shrink-0 rounded-full bg-amber-400" />
          <span>
            <span className="font-semibold text-slate-700">Awaiting</span> — sent devices whose
            receipt has not been confirmed yet.
          </span>
        </p>
        <p className="flex items-start gap-2">
          <span className="mt-1 h-2 w-2 flex-shrink-0 rounded-full bg-emerald-400" />
          <span>
            <span className="font-semibold text-slate-700">In Hand</span> — all devices currently
            held by the sub-distributor.
          </span>
        </p>
      </div>

      <div className="mb-5 grid grid-cols-2 gap-3 xl:grid-cols-4">
        <SummaryTile
          label="Sub-Distributors"
          value={holders.length}
          description="With sent or in-hand devices"
          tone="border-blue-200 bg-gradient-to-br from-blue-50 to-white text-blue-700"
        />
        <SummaryTile
          label="Sent"
          value={sentTotal}
          description={`Confirmed ${formatCount(confirmedTotal)} · Awaiting ${formatCount(awaitingTotal)}`}
          tone="border-indigo-200 bg-gradient-to-br from-indigo-50 to-white text-indigo-700"
        />
        <SummaryTile
          label="Awaiting Confirmation"
          value={awaitingTotal}
          description="Receipt not yet confirmed"
          tone="border-amber-200 bg-gradient-to-br from-amber-50 to-white text-amber-700"
        />
        <SummaryTile
          label="In Hand"
          value={inHandTotal}
          description="Currently held by holders"
          tone="border-emerald-200 bg-gradient-to-br from-emerald-50 to-white text-emerald-700"
        />
      </div>

      {filteredHolders.length === 0 ? (
        <p className="py-6 text-center text-sm text-gray-500">
          {holders.length === 0
            ? 'No devices have been sent to or are held by sub-distributors yet.'
            : 'No sub-distributors match your search.'}
        </p>
      ) : (
        <div className="divide-y divide-gray-200 overflow-hidden rounded-xl border border-gray-200">
          {filteredHolders.map((holder) => {
            const isOpen = expanded.has(holder.holder_id)
            const types = typeDetails.get(holder.holder_id)
              ? Array.from(typeDetails.get(holder.holder_id).values())
              : []
            const sent = holder.sent_total || 0
            const confirmed = holder.sent_confirmed || 0
            const awaiting = holder.sent_awaiting || 0
            const inHand = holder.in_hand || 0
            const typeCount = holder.device_types ?? types.length
            const vendorCount =
              holder.vendors ?? types.reduce((sum, type) => sum + (type.vendors?.length || 0), 0)

            return (
              <div key={holder.holder_id}>
                <button
                  type="button"
                  onClick={() => toggle(holder.holder_id)}
                  className="flex w-full flex-col gap-3 px-4 py-4 text-left transition-colors hover:bg-gray-50 sm:flex-row sm:items-center sm:px-5"
                >
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-semibold text-gray-800">
                      {holder.holder_name}
                    </span>
                    <span className="mt-0.5 block text-xs text-gray-500">
                      {typeCount} device type{typeCount === 1 ? '' : 's'} · {vendorCount} vendor
                      {vendorCount === 1 ? '' : 's'}
                    </span>
                  </span>
                  <span className="flex flex-wrap items-center gap-4 sm:gap-6">
                    <Metric label="Sent" value={sent} tone="text-indigo-700" />
                    <span className="hidden sm:block">
                      <Metric
                        label="Confirmed"
                        value={confirmed}
                        tone={valueTone(confirmed, 'text-indigo-600')}
                      />
                    </span>
                    <Metric
                      label="Awaiting"
                      value={awaiting}
                      tone={valueTone(awaiting, 'text-amber-600')}
                    />
                    <Metric label="In Hand" value={inHand} tone="text-emerald-700" />
                    <span className="hidden w-40 md:block">
                      <ReceivedBar confirmed={confirmed} awaiting={awaiting} />
                      <span className="mt-1 block text-[11px] text-gray-400">
                        {sent > 0 ? `${percentOf(confirmed, sent)}% confirmed` : 'No devices sent yet'}
                      </span>
                    </span>
                    <span className="text-gray-400">
                      {isOpen ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                    </span>
                  </span>
                </button>

                {isOpen && (
                  <div className="space-y-3 border-t border-gray-100 bg-slate-50/70 px-4 py-4 sm:px-5">
                    {types.length === 0 ? (
                      <p className="text-xs text-gray-500">No device types recorded for this holder.</p>
                    ) : (
                      types.map((type) => {
                        const typeSent = type.sent_total || 0
                        const typeConfirmed = type.sent_confirmed || 0
                        const typeAwaiting = type.sent_awaiting || 0
                        const typeInHand = type.in_hand || 0
                        const vendors = type.vendors || []

                        return (
                          <div
                            key={`${holder.holder_id}-${type.device_type}`}
                            className="overflow-hidden rounded-lg border border-gray-200 bg-white"
                          >
                            <div className="border-b border-gray-100 bg-gray-50/80 px-4 py-3">
                              <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                                <div>
                                  <p className="text-sm font-semibold text-gray-800">{type.device_type}</p>
                                  <p className="text-[11px] text-gray-500">
                                    {vendors.length} vendor{vendors.length === 1 ? '' : 's'} ·{' '}
                                    {typeSent > 0
                                      ? `${percentOf(typeConfirmed, typeSent)}% confirmed`
                                      : 'No devices sent yet'}
                                  </p>
                                </div>
                                <div className="flex flex-wrap items-center gap-4 sm:gap-6">
                                  <Metric label="Sent" value={typeSent} tone="text-indigo-700" />
                                  <Metric
                                    label="Confirmed"
                                    value={typeConfirmed}
                                    tone={valueTone(typeConfirmed, 'text-indigo-600')}
                                  />
                                  <Metric
                                    label="Awaiting"
                                    value={typeAwaiting}
                                    tone={valueTone(typeAwaiting, 'text-amber-600')}
                                  />
                                  <Metric label="In Hand" value={typeInHand} tone="text-emerald-700" />
                                  <div className="hidden w-32 sm:block">
                                    <ReceivedBar confirmed={typeConfirmed} awaiting={typeAwaiting} />
                                  </div>
                                </div>
                              </div>
                            </div>

                            {vendors.length === 0 ? (
                              <p className="px-4 py-3 text-xs text-gray-400">No vendor data</p>
                            ) : (
                              <table className="w-full text-sm">
                                <thead>
                                  <tr className="text-[10px] font-semibold uppercase tracking-wider text-gray-400">
                                    <th className="px-4 py-2 text-left">Vendor</th>
                                    <th className="px-4 py-2 text-right">Sent</th>
                                    <th className="hidden px-4 py-2 text-right sm:table-cell">Confirmed</th>
                                    <th className="px-4 py-2 text-right">Awaiting</th>
                                    <th className="px-4 py-2 text-right">In Hand</th>
                                    <th className="hidden w-36 px-4 py-2 text-left lg:table-cell">Split</th>
                                  </tr>
                                </thead>
                                <tbody className="divide-y divide-gray-50">
                                  {vendors.map((vendor) => {
                                    const vendorSent = vendor.sent_total || 0
                                    const vendorConfirmed = vendor.sent_confirmed || 0
                                    const vendorAwaiting = vendor.sent_awaiting || 0
                                    const vendorInHand = vendor.in_hand || 0

                                    return (
                                      <tr
                                        key={`${holder.holder_id}-${type.device_type}-${vendor.manufacturer}`}
                                        className="hover:bg-gray-50"
                                      >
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
                                          {formatCount(vendorInHand)}
                                        </td>
                                        <td className="hidden px-4 py-2.5 lg:table-cell">
                                          <ReceivedBar
                                            confirmed={vendorConfirmed}
                                            awaiting={vendorAwaiting}
                                          />
                                        </td>
                                      </tr>
                                    )
                                  })}
                                </tbody>
                              </table>
                            )}
                          </div>
                        )
                      })
                    )}
                  </div>
                )}
              </div>
            )
          })}
        </div>
      )}
    </Card>
  )
}

export default SubDistributorBreakdown
