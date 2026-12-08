import { useEffect, useRef, useState } from 'react';
import { Calendar, ChevronDown, Download } from 'lucide-react';
import Button from './Button';
import { reportsAPI, usersAPI } from '../../services/api';
import { useNotifications } from '../../context/NotificationContext';

const PRESETS = [
  { value: 'today', label: 'Today' },
  { value: 'last7', label: 'Last 7 Days' },
  { value: 'last30', label: 'Last 30 Days' },
  { value: 'year', label: 'Specific Year' },
  { value: 'custom', label: 'Custom Range' },
  { value: 'all', label: 'All Time' },
];

const pad = (value) => String(value).padStart(2, '0');

const toDateParam = (date) =>
  `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;

const buildRange = (preset, year, customStart, customEnd) => {
  const now = new Date();

  if (preset === 'today') {
    const today = toDateParam(now);
    return { start: today, end: today };
  }
  if (preset === 'last7') {
    const start = new Date(now);
    start.setDate(start.getDate() - 6);
    return { start: toDateParam(start), end: toDateParam(now) };
  }
  if (preset === 'last30') {
    const start = new Date(now);
    start.setDate(start.getDate() - 29);
    return { start: toDateParam(start), end: toDateParam(now) };
  }
  if (preset === 'year') {
    const selectedYear = Number(year);
    const start = `${selectedYear}-01-01`;
    const end = selectedYear === now.getFullYear() ? toDateParam(now) : `${selectedYear}-12-31`;
    return { start, end };
  }
  if (preset === 'custom') {
    if (!customStart || !customEnd) return null;
    return { start: customStart, end: customEnd };
  }
  return { start: null, end: null };
};

const DownloadDistributionReportButton = ({ className = '' }) => {
  const { showToast } = useNotifications();
  const [open, setOpen] = useState(false);
  const [preset, setPreset] = useState('all');
  const [year, setYear] = useState(String(new Date().getFullYear()));
  const [customStart, setCustomStart] = useState('');
  const [customEnd, setCustomEnd] = useState('');
  const [subDistributors, setSubDistributors] = useState([]);
  const [subDistributorId, setSubDistributorId] = useState('');
  const [downloading, setDownloading] = useState(false);
  const ref = useRef(null);

  useEffect(() => {
    const handleClick = (event) => {
      if (ref.current && !ref.current.contains(event.target)) setOpen(false);
    };
    document.addEventListener('mousedown', handleClick);
    return () => document.removeEventListener('mousedown', handleClick);
  }, []);

  useEffect(() => {
    let cancelled = false;
    usersAPI
      .getUsers({ role: 'sub_distributor', status: 'active', page_size: 10000 })
      .then((response) => {
        if (cancelled) return;
        setSubDistributors(Array.isArray(response?.data) ? response.data : []);
      })
      .catch(() => {
        if (!cancelled) setSubDistributors([]);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const currentYear = new Date().getFullYear();
  const years = [];
  for (let value = currentYear; value >= currentYear - 9; value -= 1) {
    years.push(value);
  }

  const handleDownload = async () => {
    const range = buildRange(preset, year, customStart, customEnd);
    if (!range) {
      showToast('Select both a start and end date', 'warning');
      return;
    }
    if (range.start && range.end && range.start > range.end) {
      showToast('Start date must be before or equal to end date', 'warning');
      return;
    }

    try {
      setDownloading(true);
      const params = {};
      if (range.start) params.start_date = range.start;
      if (range.end) params.end_date = range.end;
      if (subDistributorId) params.sub_distributor_id = subDistributorId;

      const response = await reportsAPI.downloadDistributionExcel(params);
      const disposition = response.contentDisposition || '';
      let fileName = 'sub-distributor-device-report.xlsx';
      const fileNameMatch = disposition.match(/filename="?([^";]+)"?/i);
      if (fileNameMatch?.[1]) fileName = fileNameMatch[1];

      const url = window.URL.createObjectURL(response.blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = fileName;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      window.URL.revokeObjectURL(url);

      showToast('Sub-distributor report downloaded', 'success');
      setOpen(false);
    } catch (error) {
      showToast(error.message || 'Failed to download sub-distributor report', 'error');
    } finally {
      setDownloading(false);
    }
  };

  return (
    <div className={`relative ${className}`} ref={ref}>
      <Button
        variant="outline"
        icon={Download}
        onClick={() => setOpen((value) => !value)}
        className="w-full sm:w-auto justify-center"
      >
        Download Report
        <ChevronDown className="w-4 h-4 text-gray-500" />
      </Button>

      {open && (
        <div className="absolute right-0 mt-1 w-72 bg-white border border-gray-200 rounded-lg shadow-lg z-50">
          <div className="p-2">
            <p className="px-2 py-1 text-xs font-semibold text-gray-500 uppercase tracking-wide">
              Date Range
            </p>
            {PRESETS.map((item) => (
              <button
                key={item.value}
                type="button"
                onClick={() => setPreset(item.value)}
                className={`w-full text-left px-3 py-2 rounded-md text-sm transition-colors ${
                  preset === item.value
                    ? 'bg-green-50 text-green-700 font-medium'
                    : 'text-gray-700 hover:bg-gray-50'
                }`}
              >
                {item.label}
              </button>
            ))}
          </div>

          {preset === 'year' && (
            <div className="border-t border-gray-200 p-3">
              <label htmlFor="distribution-report-year" className="block text-xs text-gray-500 mb-1">Year</label>
              <select
                id="distribution-report-year"
                value={year}
                onChange={(event) => setYear(event.target.value)}
                className="w-full px-2 py-1.5 border border-gray-300 rounded text-sm"
              >
                {years.map((value) => (
                  <option key={value} value={value}>{value}</option>
                ))}
              </select>
            </div>
          )}

          {preset === 'custom' && (
            <div className="border-t border-gray-200 p-3 space-y-2">
              <div>
                <label className="block text-xs text-gray-500 mb-1">Start Date</label>
                <input
                  type="date"
                  value={customStart}
                  onChange={(event) => setCustomStart(event.target.value)}
                  className="w-full px-2 py-1.5 border border-gray-300 rounded text-sm"
                />
              </div>
              <div>
                <label className="block text-xs text-gray-500 mb-1">End Date</label>
                <input
                  type="date"
                  value={customEnd}
                  onChange={(event) => setCustomEnd(event.target.value)}
                  className="w-full px-2 py-1.5 border border-gray-300 rounded text-sm"
                />
              </div>
            </div>
          )}

          <div className="border-t border-gray-200 p-3">
            <label
              htmlFor="distribution-report-sub-distributor"
              className="block text-xs text-gray-500 mb-1"
            >
              Sub-Distributor
            </label>
            <select
              id="distribution-report-sub-distributor"
              value={subDistributorId}
              onChange={(event) => setSubDistributorId(event.target.value)}
              className="w-full px-2 py-1.5 border border-gray-300 rounded text-sm"
            >
              <option value="">All Sub-Distributors</option>
              {subDistributors.map((subDistributor) => (
                <option key={subDistributor.id} value={subDistributor.id}>
                  {subDistributor.name}
                </option>
              ))}
            </select>
          </div>

          <div className="border-t border-gray-200 p-3">
            <Button
              icon={Calendar}
              onClick={handleDownload}
              loading={downloading}
              className="w-full justify-center"
            >
              Download Excel
            </Button>
          </div>
        </div>
      )}
    </div>
  );
};

export default DownloadDistributionReportButton;
