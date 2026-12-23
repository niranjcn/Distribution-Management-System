import io
from unittest.mock import AsyncMock, patch

import pytest
from openpyxl import load_workbook

from app.services import distribution_report_service as drs
from app.services.distribution_report_service import (
    _device_date_clause,
    _distribution_date_clause,
    _filename_part,
    _range_label,
    build_distribution_report_workbook,
    get_distribution_report_data,
    get_distribution_report_export,
)


class _FakeResult:
    def __init__(self, rows=None, scalar_value=None, first_row=None):
        self._rows = list(rows or [])
        self._scalar = scalar_value
        self._first = first_row

    def scalar(self):
        return self._scalar

    def mappings(self):
        return self

    def all(self):
        return self._rows

    def first(self):
        return self._first


class _FakeSession:
    def __init__(self, results):
        self._results = iter(results)
        self.executed = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def execute(self, stmt, params=None):
        self.executed.append((str(stmt), dict(params or {})))
        return next(self._results)


def _sample_results():
    return [
        _FakeResult(scalar_value=100),
        _FakeResult(first_row={"device_types": 3, "vendors": 2}),
        _FakeResult(
            rows=[
                {"id": 1, "name": "Alpha"},
                {"id": 2, "name": "Beta"},
                {"id": 3, "name": "Zero"},
            ]
        ),
        _FakeResult(rows=[{"device_type": "ONT", "manufacturer": "Huawei", "total": 10}]),
        _FakeResult(
            rows=[
                {"holder_id": 1, "holder_name": "Alpha", "device_type": "ONT", "manufacturer": "Huawei", "bucket": "confirmed", "total": 5},
                {"holder_id": 1, "holder_name": "Alpha", "device_type": "ONT", "manufacturer": "Huawei", "bucket": "awaiting", "total": 2},
                {"holder_id": 2, "holder_name": "Beta", "device_type": "STB", "manufacturer": "Skyworth", "bucket": "confirmed", "total": 4},
                {"holder_id": 99, "holder_name": "Ghost", "device_type": "ONT", "manufacturer": "Huawei", "bucket": "confirmed", "total": 7},
            ]
        ),
        _FakeResult(
            rows=[
                {"holder_id": 1, "holder_name": "Alpha", "device_type": "ONT", "manufacturer": "Huawei", "total": 6},
                {"holder_id": 2, "holder_name": "Beta", "device_type": "STB", "manufacturer": "Skyworth", "total": 4},
                {"holder_id": 99, "holder_name": "Ghost", "device_type": "ONT", "manufacturer": "Huawei", "total": 7},
            ]
        ),
    ]


def _rich_results():
    """A richer dataset with two active holders, one idle holder, confirmed
    and pending buckets, four type/vendor combinations, and rows for an
    inactive holder that must be ignored."""
    return [
        _FakeResult(scalar_value=123),
        _FakeResult(first_row={"device_types": 4, "vendors": 4}),
        _FakeResult(
            rows=[
                {"id": 1, "name": "Alpha"},
                {"id": 2, "name": "Beta"},
                {"id": 3, "name": "Zero"},
            ]
        ),
        _FakeResult(
            rows=[
                {"device_type": "ONT", "manufacturer": "Huawei", "total": 10},
                {"device_type": "STB", "manufacturer": "Skyworth", "total": 5},
                {"device_type": "Router", "manufacturer": "TP-LINK", "total": 7},
                {"device_type": "Unknown", "manufacturer": "Unknown", "total": 1},
            ]
        ),
        _FakeResult(
            rows=[
                {"holder_id": 1, "holder_name": "Alpha", "device_type": "ONT", "manufacturer": "Huawei", "bucket": "confirmed", "total": 5},
                {"holder_id": 1, "holder_name": "Alpha", "device_type": "ONT", "manufacturer": "Huawei", "bucket": "awaiting", "total": 2},
                {"holder_id": 1, "holder_name": "Alpha", "device_type": "STB", "manufacturer": "Skyworth", "bucket": "confirmed", "total": 3},
                {"holder_id": 2, "holder_name": "Beta", "device_type": "ONT", "manufacturer": "Huawei", "bucket": "confirmed", "total": 4},
                {"holder_id": 2, "holder_name": "Beta", "device_type": "STB", "manufacturer": "Skyworth", "bucket": "awaiting", "total": 1},
                {"holder_id": 99, "holder_name": "Ghost", "device_type": "ONT", "manufacturer": "Huawei", "bucket": "confirmed", "total": 7},
            ]
        ),
        _FakeResult(
            rows=[
                {"holder_id": 1, "holder_name": "Alpha", "device_type": "ONT", "manufacturer": "Huawei", "total": 6},
                {"holder_id": 1, "holder_name": "Alpha", "device_type": "STB", "manufacturer": "Skyworth", "total": 2},
                {"holder_id": 2, "holder_name": "Beta", "device_type": "ONT", "manufacturer": "Huawei", "total": 4},
                {"holder_id": 99, "holder_name": "Ghost", "device_type": "ONT", "manufacturer": "Huawei", "total": 7},
            ]
        ),
    ]


def _onward_results():
    """A device was sent to a sub-distributor and later forwarded to a client:
    it stays in the confirmed sent count but has no in-hand row."""
    return [
        _FakeResult(scalar_value=10),
        _FakeResult(first_row={"device_types": 1, "vendors": 1}),
        _FakeResult(rows=[{"id": 1, "name": "Alpha"}]),
        _FakeResult(rows=[]),
        _FakeResult(
            rows=[
                {"holder_id": 1, "holder_name": "Alpha", "device_type": "ONT", "manufacturer": "Huawei", "bucket": "confirmed", "total": 1},
            ]
        ),
        _FakeResult(rows=[]),
    ]


def _resend_results():
    """The same device was sent in two different distributions. The SQL
    de-duplicates per (distribution, device), so both sends are counted."""
    return [
        _FakeResult(scalar_value=5),
        _FakeResult(first_row={"device_types": 1, "vendors": 1}),
        _FakeResult(rows=[{"id": 1, "name": "Alpha"}]),
        _FakeResult(rows=[]),
        _FakeResult(
            rows=[
                {"holder_id": 1, "holder_name": "Alpha", "device_type": "ONT", "manufacturer": "Huawei", "bucket": "confirmed", "total": 2},
            ]
        ),
        _FakeResult(rows=[]),
    ]


async def _report_data(results=None, start="2026-01-01", end="2026-01-31"):
    session = _FakeSession(results if results is not None else _rich_results())
    with patch.object(drs, "async_session_factory", return_value=session):
        data = await get_distribution_report_data(start, end)
    return data, session


@pytest.mark.asyncio
async def test_report_data_aggregates_and_includes_zero_sub_distributors():
    session = _FakeSession(_sample_results())
    with patch.object(drs, "async_session_factory", return_value=session):
        data = await get_distribution_report_data("2026-01-01", "2026-01-31")

    assert data["range"]["label"] == "2026-01-01 to 2026-01-31"
    assert data["global"] == {
        "total_devices": 100,
        "free_pdic_stock": 10,
        "sent_total": 11,
        "sent_confirmed": 9,
        "sent_awaiting": 2,
        "active_sub_distributors": 3,
        "device_types": 3,
        "vendors": 2,
    }

    subs = data["sub_distributors"]
    assert [item["holder_name"] for item in subs] == ["Alpha", "Beta", "Zero"]
    assert subs[0]["sent_total"] == 7
    assert subs[0]["sent_confirmed"] == 5
    assert subs[0]["sent_awaiting"] == 2
    assert subs[0]["in_hand"] == 6
    assert subs[0]["device_types"] == 1
    assert subs[0]["vendors"] == 1
    assert subs[2]["sent_total"] == 0
    assert subs[2]["in_hand"] == 0

    assert data["global_breakdown"] == [
        {"device_type": "ONT", "manufacturer": "Huawei", "in_pdic": 10, "sent_total": 7, "sent_confirmed": 5, "sent_awaiting": 2},
        {"device_type": "STB", "manufacturer": "Skyworth", "in_pdic": 0, "sent_total": 4, "sent_confirmed": 4, "sent_awaiting": 0},
    ]

    assert data["sub_distributor_breakdown"] == [
        {"holder_id": 1, "holder_name": "Alpha", "device_type": "ONT", "manufacturer": "Huawei", "sent_total": 7, "sent_confirmed": 5, "sent_awaiting": 2, "in_hand": 6},
        {"holder_id": 2, "holder_name": "Beta", "device_type": "STB", "manufacturer": "Skyworth", "sent_total": 4, "sent_confirmed": 4, "sent_awaiting": 0, "in_hand": 4},
    ]

    assert data["device_type_summary"] == [
        {"device_type": "ONT", "available": 10, "sent_total": 7, "sent_confirmed": 5, "sent_awaiting": 2},
        {"device_type": "STB", "available": 0, "sent_total": 4, "sent_confirmed": 4, "sent_awaiting": 0},
    ]
    assert data["vendor_summary"] == [
        {"manufacturer": "Huawei", "available": 10, "sent_total": 7, "sent_confirmed": 5, "sent_awaiting": 2},
        {"manufacturer": "Skyworth", "available": 0, "sent_total": 4, "sent_confirmed": 4, "sent_awaiting": 0},
    ]
    assert data["sub_type_breakdown"] == [
        {"holder_id": 1, "holder_name": "Alpha", "device_type": "ONT", "sent_total": 7, "sent_confirmed": 5, "sent_awaiting": 2},
        {"holder_id": 2, "holder_name": "Beta", "device_type": "STB", "sent_total": 4, "sent_confirmed": 4, "sent_awaiting": 0},
    ]
    assert data["sub_vendor_breakdown"] == [
        {"holder_id": 1, "holder_name": "Alpha", "manufacturer": "Huawei", "sent_total": 7, "sent_confirmed": 5, "sent_awaiting": 2},
        {"holder_id": 2, "holder_name": "Beta", "manufacturer": "Skyworth", "sent_total": 4, "sent_confirmed": 4, "sent_awaiting": 0},
    ]


@pytest.mark.asyncio
async def test_rich_dataset_global_metrics():
    data, _ = await _report_data()

    assert data["global"] == {
        "total_devices": 123,
        "free_pdic_stock": 23,
        "sent_total": 15,
        "sent_confirmed": 12,
        "sent_awaiting": 3,
        "active_sub_distributors": 3,
        "device_types": 4,
        "vendors": 4,
    }


@pytest.mark.asyncio
async def test_rich_dataset_sub_distributor_totals_and_sorting():
    data, _ = await _report_data()

    assert data["sub_distributors"] == [
        {
            "holder_id": 1,
            "holder_name": "Alpha",
            "sent_total": 10,
            "sent_confirmed": 8,
            "sent_awaiting": 2,
            "in_hand": 8,
            "device_types": 2,
            "vendors": 2,
        },
        {
            "holder_id": 2,
            "holder_name": "Beta",
            "sent_total": 5,
            "sent_confirmed": 4,
            "sent_awaiting": 1,
            "in_hand": 4,
            "device_types": 2,
            "vendors": 2,
        },
        {
            "holder_id": 3,
            "holder_name": "Zero",
            "sent_total": 0,
            "sent_confirmed": 0,
            "sent_awaiting": 0,
            "in_hand": 0,
            "device_types": 0,
            "vendors": 0,
        },
    ]


@pytest.mark.asyncio
async def test_rich_dataset_global_breakdown_math():
    data, _ = await _report_data()

    assert data["global_breakdown"] == [
        {"device_type": "ONT", "manufacturer": "Huawei", "in_pdic": 10, "sent_total": 11, "sent_confirmed": 9, "sent_awaiting": 2},
        {"device_type": "STB", "manufacturer": "Skyworth", "in_pdic": 5, "sent_total": 4, "sent_confirmed": 3, "sent_awaiting": 1},
        {"device_type": "Router", "manufacturer": "TP-LINK", "in_pdic": 7, "sent_total": 0, "sent_confirmed": 0, "sent_awaiting": 0},
        {"device_type": "Unknown", "manufacturer": "Unknown", "in_pdic": 1, "sent_total": 0, "sent_confirmed": 0, "sent_awaiting": 0},
    ]


@pytest.mark.asyncio
async def test_rich_dataset_type_and_vendor_summaries():
    data, _ = await _report_data()

    assert data["device_type_summary"] == [
        {"device_type": "ONT", "available": 10, "sent_total": 11, "sent_confirmed": 9, "sent_awaiting": 2},
        {"device_type": "STB", "available": 5, "sent_total": 4, "sent_confirmed": 3, "sent_awaiting": 1},
        {"device_type": "Router", "available": 7, "sent_total": 0, "sent_confirmed": 0, "sent_awaiting": 0},
        {"device_type": "Unknown", "available": 1, "sent_total": 0, "sent_confirmed": 0, "sent_awaiting": 0},
    ]
    assert data["vendor_summary"] == [
        {"manufacturer": "Huawei", "available": 10, "sent_total": 11, "sent_confirmed": 9, "sent_awaiting": 2},
        {"manufacturer": "Skyworth", "available": 5, "sent_total": 4, "sent_confirmed": 3, "sent_awaiting": 1},
        {"manufacturer": "TP-LINK", "available": 7, "sent_total": 0, "sent_confirmed": 0, "sent_awaiting": 0},
        {"manufacturer": "Unknown", "available": 1, "sent_total": 0, "sent_confirmed": 0, "sent_awaiting": 0},
    ]


@pytest.mark.asyncio
async def test_rich_dataset_per_sub_breakdowns():
    data, _ = await _report_data()

    assert data["sub_distributor_breakdown"] == [
        {"holder_id": 1, "holder_name": "Alpha", "device_type": "ONT", "manufacturer": "Huawei", "sent_total": 7, "sent_confirmed": 5, "sent_awaiting": 2, "in_hand": 6},
        {"holder_id": 1, "holder_name": "Alpha", "device_type": "STB", "manufacturer": "Skyworth", "sent_total": 3, "sent_confirmed": 3, "sent_awaiting": 0, "in_hand": 2},
        {"holder_id": 2, "holder_name": "Beta", "device_type": "ONT", "manufacturer": "Huawei", "sent_total": 4, "sent_confirmed": 4, "sent_awaiting": 0, "in_hand": 4},
        {"holder_id": 2, "holder_name": "Beta", "device_type": "STB", "manufacturer": "Skyworth", "sent_total": 1, "sent_confirmed": 0, "sent_awaiting": 1, "in_hand": 0},
    ]
    assert data["sub_type_breakdown"] == [
        {"holder_id": 1, "holder_name": "Alpha", "device_type": "ONT", "sent_total": 7, "sent_confirmed": 5, "sent_awaiting": 2},
        {"holder_id": 1, "holder_name": "Alpha", "device_type": "STB", "sent_total": 3, "sent_confirmed": 3, "sent_awaiting": 0},
        {"holder_id": 2, "holder_name": "Beta", "device_type": "ONT", "sent_total": 4, "sent_confirmed": 4, "sent_awaiting": 0},
        {"holder_id": 2, "holder_name": "Beta", "device_type": "STB", "sent_total": 1, "sent_confirmed": 0, "sent_awaiting": 1},
    ]
    assert data["sub_vendor_breakdown"] == [
        {"holder_id": 1, "holder_name": "Alpha", "manufacturer": "Huawei", "sent_total": 7, "sent_confirmed": 5, "sent_awaiting": 2},
        {"holder_id": 1, "holder_name": "Alpha", "manufacturer": "Skyworth", "sent_total": 3, "sent_confirmed": 3, "sent_awaiting": 0},
        {"holder_id": 2, "holder_name": "Beta", "manufacturer": "Huawei", "sent_total": 4, "sent_confirmed": 4, "sent_awaiting": 0},
        {"holder_id": 2, "holder_name": "Beta", "manufacturer": "Skyworth", "sent_total": 1, "sent_confirmed": 0, "sent_awaiting": 1},
    ]


@pytest.mark.asyncio
async def test_rich_dataset_totals_are_internally_consistent():
    data, _ = await _report_data()
    global_summary = data["global"]

    assert sum(item["available"] for item in data["device_type_summary"]) == global_summary["free_pdic_stock"]
    assert sum(item["sent_total"] for item in data["device_type_summary"]) == global_summary["sent_total"]
    assert sum(item["sent_confirmed"] for item in data["device_type_summary"]) == global_summary["sent_confirmed"]
    assert sum(item["sent_awaiting"] for item in data["device_type_summary"]) == global_summary["sent_awaiting"]

    assert sum(item["available"] for item in data["vendor_summary"]) == global_summary["free_pdic_stock"]
    assert sum(item["sent_total"] for item in data["vendor_summary"]) == global_summary["sent_total"]

    assert sum(item["in_pdic"] for item in data["global_breakdown"]) == global_summary["free_pdic_stock"]
    assert sum(item["sent_total"] for item in data["global_breakdown"]) == global_summary["sent_total"]
    assert sum(item["sent_confirmed"] for item in data["global_breakdown"]) == global_summary["sent_confirmed"]
    assert sum(item["sent_awaiting"] for item in data["global_breakdown"]) == global_summary["sent_awaiting"]

    assert sum(item["sent_total"] for item in data["sub_distributors"]) == global_summary["sent_total"]
    assert sum(item["sent_confirmed"] for item in data["sub_distributors"]) == global_summary["sent_confirmed"]
    assert sum(item["sent_awaiting"] for item in data["sub_distributors"]) == global_summary["sent_awaiting"]
    assert sum(item["in_hand"] for item in data["sub_distributors"]) == 12

    assert sum(item["sent_total"] for item in data["sub_type_breakdown"]) == global_summary["sent_total"]
    assert sum(item["sent_total"] for item in data["sub_vendor_breakdown"]) == global_summary["sent_total"]
    assert sum(item["sent_total"] for item in data["sub_distributor_breakdown"]) == global_summary["sent_total"]
    assert sum(item["in_hand"] for item in data["sub_distributor_breakdown"]) == 12


@pytest.mark.asyncio
async def test_device_sent_onward_stays_in_sent_but_not_in_hand():
    data, _ = await _report_data(_onward_results())

    sub = data["sub_distributors"][0]
    assert sub["sent_total"] == 1
    assert sub["sent_confirmed"] == 1
    assert sub["sent_awaiting"] == 0
    assert sub["in_hand"] == 0

    assert data["global"]["sent_total"] == 1
    assert data["global"]["free_pdic_stock"] == 0
    assert data["sub_distributor_breakdown"] == [
        {
            "holder_id": 1,
            "holder_name": "Alpha",
            "device_type": "ONT",
            "manufacturer": "Huawei",
            "sent_total": 1,
            "sent_confirmed": 1,
            "sent_awaiting": 0,
            "in_hand": 0,
        }
    ]


@pytest.mark.asyncio
async def test_cumulative_resends_count_each_distribution():
    data, session = await _report_data(_resend_results())

    assert data["global"]["sent_total"] == 2
    assert data["sub_distributors"][0]["sent_total"] == 2

    sent_sql = session.executed[4][0]
    assert "COUNT(DISTINCT distribution_ref, device_ref)" in sent_sql
    assert "COUNT(DISTINCT device_ref)" not in sent_sql


@pytest.mark.asyncio
async def test_report_data_passes_date_params_to_queries():
    session = _FakeSession(_sample_results())
    with patch.object(drs, "async_session_factory", return_value=session):
        await get_distribution_report_data("2026-01-01", "2026-01-31")

    first_stmt, first_params = session.executed[0]
    assert "d.created_at >= :device_start_date" in first_stmt
    assert "d.created_at < DATE_ADD(DATE(:device_end_date), INTERVAL 1 DAY)" in first_stmt
    assert first_params["device_start_date"] == "2026-01-01"
    assert first_params["device_end_date"] == "2026-01-31"

    sent_stmt, sent_params = session.executed[4]
    assert "COUNT(DISTINCT distribution_ref, device_ref)" in sent_stmt
    assert "COALESCE(dist.date_of_distribution, DATE(dist.created_at)) >= DATE(:distribution_start_date)" in sent_stmt
    assert sent_params["distribution_start_date"] == "2026-01-01"
    assert sent_params["distribution_end_date"] == "2026-01-31"


@pytest.mark.asyncio
async def test_start_only_range_sets_only_start_params():
    data, session = await _report_data(start="2026-01-01", end=None)

    assert data["range"] == {
        "start_date": "2026-01-01",
        "end_date": None,
        "label": "From 2026-01-01",
    }
    assert session.executed[0][1] == {
        "device_start_date": "2026-01-01",
        "distribution_start_date": "2026-01-01",
    }
    assert "DATE(:device_end_date)" not in session.executed[0][0]
    assert "DATE(:distribution_end_date)" not in session.executed[4][0]


@pytest.mark.asyncio
async def test_end_only_range_sets_only_end_params():
    data, session = await _report_data(start=None, end="2026-01-31")

    assert data["range"] == {
        "start_date": None,
        "end_date": "2026-01-31",
        "label": "Until 2026-01-31",
    }
    assert session.executed[0][1] == {
        "device_end_date": "2026-01-31",
        "distribution_end_date": "2026-01-31",
    }


@pytest.mark.asyncio
async def test_no_range_uses_all_time_and_no_date_params():
    data, session = await _report_data(start=None, end=None)

    assert data["range"]["label"] == "All Time"
    for _, params in session.executed:
        assert params == {}
    assert "WHERE 1=1" in session.executed[0][0]
    assert "1=1" in session.executed[4][0]


@pytest.mark.asyncio
async def test_all_queries_apply_expected_semantics():
    _, session = await _report_data()
    assert len(session.executed) == 6

    expected_params = {
        "device_start_date": "2026-01-01",
        "device_end_date": "2026-01-31",
        "distribution_start_date": "2026-01-01",
        "distribution_end_date": "2026-01-31",
    }

    total_sql, total_params = session.executed[0]
    assert "SELECT COUNT(*) FROM devices d" in total_sql
    assert "d.created_at >= :device_start_date" in total_sql
    assert "d.created_at < DATE_ADD(DATE(:device_end_date), INTERVAL 1 DAY)" in total_sql
    assert total_params == expected_params

    stats_sql, stats_params = session.executed[1]
    assert "COUNT(DISTINCT COALESCE(NULLIF(TRIM(d.device_type), ''), 'Unknown')) AS device_types" in stats_sql
    assert "COUNT(DISTINCT COALESCE(NULLIF(TRIM(d.manufacturer), ''), 'Unknown')) AS vendors" in stats_sql
    assert stats_params == expected_params

    subs_sql, subs_params = session.executed[2]
    assert "role = 'sub_distributor'" in subs_sql
    assert "status = 'active'" in subs_sql
    assert "ORDER BY name" in subs_sql
    assert subs_params == {}

    free_sql, free_params = session.executed[3]
    assert "d.status = 'available'" in free_sql
    assert "d.current_holder_id IS NULL" in free_sql
    assert "NOT EXISTS" in free_sql
    assert "lock_dist.status IN ('pending_receipt', 'disputed')" in free_sql
    assert "d.created_at >= :device_start_date" in free_sql
    assert "d.created_at < DATE_ADD(DATE(:device_end_date), INTERVAL 1 DAY)" in free_sql
    assert free_params == expected_params

    sent_sql, sent_params = session.executed[4]
    assert "dist.status = 'approved'" in sent_sql
    assert "dh.action = 'bulk_distributed'" in sent_sql
    assert "tu.role = 'sub_distributor'" in sent_sql
    assert "tu.status = 'active'" in sent_sql
    assert "UNION ALL" in sent_sql
    assert "dist.status = 'pending_receipt'" in sent_sql
    assert "COUNT(DISTINCT distribution_ref, device_ref)" in sent_sql
    assert "COALESCE(dist.date_of_distribution, DATE(dist.created_at))" in sent_sql
    assert sent_params == expected_params

    hand_sql, hand_params = session.executed[5]
    assert "d.current_holder_id = u.id" in hand_sql
    assert "u.role = 'sub_distributor'" in hand_sql
    assert "u.status = 'active'" in hand_sql
    assert "COUNT(*) AS total" in hand_sql
    assert "d.created_at >= :device_start_date" in hand_sql
    assert "d.created_at < DATE_ADD(DATE(:device_end_date), INTERVAL 1 DAY)" in hand_sql
    assert hand_params == expected_params


def test_device_date_clause_is_inclusive_and_optional():
    params = {}
    assert _device_date_clause(params, None, None) == "1=1"
    assert params == {}

    clause = _device_date_clause(params, "2026-01-01", None)
    assert clause == "d.created_at >= :device_start_date"
    assert params == {"device_start_date": "2026-01-01"}

    params = {}
    clause = _device_date_clause(params, None, "2026-01-31")
    assert clause == "d.created_at < DATE_ADD(DATE(:device_end_date), INTERVAL 1 DAY)"
    assert params == {"device_end_date": "2026-01-31"}


def test_device_end_date_includes_the_entire_day():
    params = {}
    clause = _device_date_clause(params, "2026-08-10", "2026-08-10")
    assert "d.created_at >= :device_start_date" in clause
    assert "d.created_at < DATE_ADD(DATE(:device_end_date), INTERVAL 1 DAY)" in clause
    assert "<= :device_end_date" not in clause
    assert params == {
        "device_start_date": "2026-08-10",
        "device_end_date": "2026-08-10",
    }


def test_distribution_date_clause_uses_business_date_fallback():
    params = {}
    assert _distribution_date_clause(params, None, None) == "1=1"

    clause = _distribution_date_clause(params, "2026-01-01", "2026-01-31")
    assert "COALESCE(dist.date_of_distribution, DATE(dist.created_at))" in clause
    assert "DATE(:distribution_start_date)" in clause
    assert "DATE(:distribution_end_date)" in clause
    assert params == {
        "distribution_start_date": "2026-01-01",
        "distribution_end_date": "2026-01-31",
    }


def test_range_label_and_filename_part_helpers():
    assert _range_label(None, None) == "All Time"
    assert _range_label("2026-01-01T00:00:00", None) == "From 2026-01-01"
    assert _range_label(None, "2026-01-31T23:59:59") == "Until 2026-01-31"
    assert _range_label("2026-01-01T00:00:00", "2026-01-31T23:59:59") == "2026-01-01 to 2026-01-31"
    assert _filename_part("2026/01/01") == "2026-01-01"
    assert _filename_part("") == "unknown"


def _workbook_data():
    return {
        "range": {"start_date": "2026-01-01", "end_date": "2026-01-31", "label": "2026-01-01 to 2026-01-31"},
        "global": {
            "total_devices": 100,
            "free_pdic_stock": 10,
            "sent_total": 11,
            "sent_confirmed": 9,
            "sent_awaiting": 2,
            "active_sub_distributors": 2,
            "device_types": 2,
            "vendors": 2,
        },
        "global_breakdown": [
            {"device_type": "ONT", "manufacturer": "Huawei", "in_pdic": 10, "sent_total": 7, "sent_confirmed": 5, "sent_awaiting": 2},
            {"device_type": "STB", "manufacturer": "Skyworth", "in_pdic": 0, "sent_total": 4, "sent_confirmed": 4, "sent_awaiting": 0},
        ],
        "device_type_summary": [
            {"device_type": "ONT", "available": 10, "sent_total": 7, "sent_confirmed": 5, "sent_awaiting": 2},
            {"device_type": "STB", "available": 0, "sent_total": 4, "sent_confirmed": 4, "sent_awaiting": 0},
        ],
        "vendor_summary": [
            {"manufacturer": "Huawei", "available": 10, "sent_total": 7, "sent_confirmed": 5, "sent_awaiting": 2},
            {"manufacturer": "Skyworth", "available": 0, "sent_total": 4, "sent_confirmed": 4, "sent_awaiting": 0},
        ],
        "sub_distributors": [
            {"holder_id": 1, "holder_name": "Alpha", "sent_total": 7, "sent_confirmed": 5, "sent_awaiting": 2, "in_hand": 6, "device_types": 1, "vendors": 1},
            {"holder_id": 2, "holder_name": "Beta", "sent_total": 4, "sent_confirmed": 4, "sent_awaiting": 0, "in_hand": 4, "device_types": 1, "vendors": 1},
        ],
        "sub_distributor_breakdown": [
            {"holder_id": 1, "holder_name": "Alpha", "device_type": "ONT", "manufacturer": "Huawei", "sent_total": 7, "sent_confirmed": 5, "sent_awaiting": 2, "in_hand": 6},
            {"holder_id": 2, "holder_name": "Beta", "device_type": "STB", "manufacturer": "Skyworth", "sent_total": 4, "sent_confirmed": 4, "sent_awaiting": 0, "in_hand": 4},
        ],
        "sub_type_breakdown": [
            {"holder_id": 1, "holder_name": "Alpha", "device_type": "ONT", "sent_total": 7, "sent_confirmed": 5, "sent_awaiting": 2},
            {"holder_id": 2, "holder_name": "Beta", "device_type": "STB", "sent_total": 4, "sent_confirmed": 4, "sent_awaiting": 0},
        ],
        "sub_vendor_breakdown": [
            {"holder_id": 1, "holder_name": "Alpha", "manufacturer": "Huawei", "sent_total": 7, "sent_confirmed": 5, "sent_awaiting": 2},
            {"holder_id": 2, "holder_name": "Beta", "manufacturer": "Skyworth", "sent_total": 4, "sent_confirmed": 4, "sent_awaiting": 0},
        ],
    }


def _rich_data():
    return {
        "range": {"start_date": "2026-01-01", "end_date": "2026-01-31", "label": "2026-01-01 to 2026-01-31"},
        "global": {
            "total_devices": 123,
            "free_pdic_stock": 23,
            "sent_total": 15,
            "sent_confirmed": 12,
            "sent_awaiting": 3,
            "active_sub_distributors": 3,
            "device_types": 4,
            "vendors": 4,
        },
        "global_breakdown": [
            {"device_type": "ONT", "manufacturer": "Huawei", "in_pdic": 10, "sent_total": 11, "sent_confirmed": 9, "sent_awaiting": 2},
            {"device_type": "STB", "manufacturer": "Skyworth", "in_pdic": 5, "sent_total": 4, "sent_confirmed": 3, "sent_awaiting": 1},
            {"device_type": "Router", "manufacturer": "TP-LINK", "in_pdic": 7, "sent_total": 0, "sent_confirmed": 0, "sent_awaiting": 0},
            {"device_type": "Unknown", "manufacturer": "Unknown", "in_pdic": 1, "sent_total": 0, "sent_confirmed": 0, "sent_awaiting": 0},
        ],
        "device_type_summary": [
            {"device_type": "ONT", "available": 10, "sent_total": 11, "sent_confirmed": 9, "sent_awaiting": 2},
            {"device_type": "STB", "available": 5, "sent_total": 4, "sent_confirmed": 3, "sent_awaiting": 1},
            {"device_type": "Router", "available": 7, "sent_total": 0, "sent_confirmed": 0, "sent_awaiting": 0},
            {"device_type": "Unknown", "available": 1, "sent_total": 0, "sent_confirmed": 0, "sent_awaiting": 0},
        ],
        "vendor_summary": [
            {"manufacturer": "Huawei", "available": 10, "sent_total": 11, "sent_confirmed": 9, "sent_awaiting": 2},
            {"manufacturer": "Skyworth", "available": 5, "sent_total": 4, "sent_confirmed": 3, "sent_awaiting": 1},
            {"manufacturer": "TP-LINK", "available": 7, "sent_total": 0, "sent_confirmed": 0, "sent_awaiting": 0},
            {"manufacturer": "Unknown", "available": 1, "sent_total": 0, "sent_confirmed": 0, "sent_awaiting": 0},
        ],
        "sub_distributors": [
            {"holder_id": 1, "holder_name": "Alpha", "sent_total": 10, "sent_confirmed": 8, "sent_awaiting": 2, "in_hand": 8, "device_types": 2, "vendors": 2},
            {"holder_id": 2, "holder_name": "Beta", "sent_total": 5, "sent_confirmed": 4, "sent_awaiting": 1, "in_hand": 4, "device_types": 2, "vendors": 2},
            {"holder_id": 3, "holder_name": "Zero", "sent_total": 0, "sent_confirmed": 0, "sent_awaiting": 0, "in_hand": 0, "device_types": 0, "vendors": 0},
        ],
        "sub_distributor_breakdown": [
            {"holder_id": 1, "holder_name": "Alpha", "device_type": "ONT", "manufacturer": "Huawei", "sent_total": 7, "sent_confirmed": 5, "sent_awaiting": 2, "in_hand": 6},
            {"holder_id": 1, "holder_name": "Alpha", "device_type": "STB", "manufacturer": "Skyworth", "sent_total": 3, "sent_confirmed": 3, "sent_awaiting": 0, "in_hand": 2},
            {"holder_id": 2, "holder_name": "Beta", "device_type": "ONT", "manufacturer": "Huawei", "sent_total": 4, "sent_confirmed": 4, "sent_awaiting": 0, "in_hand": 4},
            {"holder_id": 2, "holder_name": "Beta", "device_type": "STB", "manufacturer": "Skyworth", "sent_total": 1, "sent_confirmed": 0, "sent_awaiting": 1, "in_hand": 0},
        ],
        "sub_type_breakdown": [
            {"holder_id": 1, "holder_name": "Alpha", "device_type": "ONT", "sent_total": 7, "sent_confirmed": 5, "sent_awaiting": 2},
            {"holder_id": 1, "holder_name": "Alpha", "device_type": "STB", "sent_total": 3, "sent_confirmed": 3, "sent_awaiting": 0},
            {"holder_id": 2, "holder_name": "Beta", "device_type": "ONT", "sent_total": 4, "sent_confirmed": 4, "sent_awaiting": 0},
            {"holder_id": 2, "holder_name": "Beta", "device_type": "STB", "sent_total": 1, "sent_confirmed": 0, "sent_awaiting": 1},
        ],
        "sub_vendor_breakdown": [
            {"holder_id": 1, "holder_name": "Alpha", "manufacturer": "Huawei", "sent_total": 7, "sent_confirmed": 5, "sent_awaiting": 2},
            {"holder_id": 1, "holder_name": "Alpha", "manufacturer": "Skyworth", "sent_total": 3, "sent_confirmed": 3, "sent_awaiting": 0},
            {"holder_id": 2, "holder_name": "Beta", "manufacturer": "Huawei", "sent_total": 4, "sent_confirmed": 4, "sent_awaiting": 0},
            {"holder_id": 2, "holder_name": "Beta", "manufacturer": "Skyworth", "sent_total": 1, "sent_confirmed": 0, "sent_awaiting": 1},
        ],
    }


def _rows(ws, column=1):
    return [ws.cell(row=row, column=column).value for row in range(1, ws.max_row + 1)]


def _cell_values(ws, row, columns):
    values = [ws.cell(row=row, column=column).value for column in range(1, columns + 1)]
    return [None if value == "" else value for value in values]


def _find_row(ws, label, start_row=1):
    for row in range(start_row, ws.max_row + 1):
        if ws.cell(row=row, column=1).value == label:
            return row
    raise AssertionError(f"Row {label!r} not found")


def _table_block(ws, section_label, columns):
    section_row = _find_row(ws, section_label)
    row = section_row + 2
    block = []
    while row <= ws.max_row:
        values = _cell_values(ws, row, columns)
        if all(value is None for value in values):
            break
        block.append(values)
        row += 1
    return block


def test_workbook_has_summary_and_breakdown_sheets_with_metadata():
    content, filename = build_distribution_report_workbook(_workbook_data(), "Tester")

    assert filename.startswith("sub-distributor-device-report_2026-01-01_2026-01-31_")
    assert filename.endswith(".xlsx")

    wb = load_workbook(io.BytesIO(content))
    assert wb.sheetnames == ["Summary", "Breakdown"]

    summary = wb["Summary"]
    assert summary["A1"].value == "Sub-Distributor Device Report"
    assert summary["B3"].value == "Tester"
    assert summary["B4"].value == "2026-01-01 to 2026-01-31"

    labels = _rows(summary)
    assert "Total Devices (created in range)" in labels
    total_row = labels.index("Total Devices (created in range)") + 1
    assert summary.cell(row=total_row, column=2).value == 100
    assert "Free PDIC Stock" in labels
    assert "Device Type Summary" in labels
    assert "Vendor Summary" in labels
    assert "Sub-Distributor Breakdown" in labels
    assert "Sent by Device Type (per Sub-Distributor)" in labels
    assert "Sent by Vendor (per Sub-Distributor)" in labels
    assert "Alpha" in labels
    assert "Beta" in labels
    assert "TOTAL" in labels
    assert "Total - Alpha" in labels
    assert "Total - Beta" in labels

    type_summary_row = labels.index("Device Type Summary") + 3
    assert [summary.cell(row=type_summary_row, column=c).value for c in range(1, 6)] == [
        "ONT", 10, 7, 5, 2,
    ]

    vendor_summary_row = labels.index("Vendor Summary") + 3
    assert [summary.cell(row=vendor_summary_row, column=c).value for c in range(1, 6)] == [
        "Huawei", 10, 7, 5, 2,
    ]

    breakdown = wb["Breakdown"]
    breakdown_labels = _rows(breakdown)
    assert "Global Device Type & Vendor Breakdown" in breakdown_labels
    assert "ONT" in breakdown_labels
    assert "Total - ONT" in breakdown_labels
    assert breakdown_labels.count("GRAND TOTAL") == 2
    assert "Alpha" in breakdown_labels
    assert "Total - Alpha" in breakdown_labels


def test_workbook_rich_global_summary_metrics():
    content, _ = build_distribution_report_workbook(_rich_data(), "Tester")
    ws = load_workbook(io.BytesIO(content))["Summary"]

    expected = {
        "Total Devices (created in range)": 123,
        "Free PDIC Stock": 23,
        "Sent to Sub-Distributors": 15,
        "  - Confirmed": 12,
        "  - Awaiting Confirmation": 3,
        "Active Sub-Distributors": 3,
        "Device Types": 4,
        "Vendors": 4,
    }
    for label, value in expected.items():
        row = _find_row(ws, label)
        assert ws.cell(row=row, column=2).value == value, label


def test_workbook_rich_type_and_vendor_summary_tables():
    content, _ = build_distribution_report_workbook(_rich_data(), "Tester")
    ws = load_workbook(io.BytesIO(content))["Summary"]

    assert _table_block(ws, "Device Type Summary", 5) == [
        ["ONT", 10, 11, 9, 2],
        ["STB", 5, 4, 3, 1],
        ["Router", 7, 0, 0, 0],
        ["Unknown", 1, 0, 0, 0],
        ["TOTAL", 23, 15, 12, 3],
    ]
    assert _table_block(ws, "Vendor Summary", 5) == [
        ["Huawei", 10, 11, 9, 2],
        ["Skyworth", 5, 4, 3, 1],
        ["TP-LINK", 7, 0, 0, 0],
        ["Unknown", 1, 0, 0, 0],
        ["TOTAL", 23, 15, 12, 3],
    ]


def test_workbook_rich_sub_distributor_breakdown():
    content, _ = build_distribution_report_workbook(_rich_data(), "Tester")
    ws = load_workbook(io.BytesIO(content))["Summary"]

    assert _table_block(ws, "Sub-Distributor Breakdown", 7) == [
        ["Alpha", 10, 8, 2, 8, 2, 2],
        ["Beta", 5, 4, 1, 4, 2, 2],
        ["Zero", 0, 0, 0, 0, 0, 0],
        ["TOTAL", 15, 12, 3, 12, None, None],
    ]


def test_workbook_rich_per_sub_sent_tables():
    content, _ = build_distribution_report_workbook(_rich_data(), "Tester")
    ws = load_workbook(io.BytesIO(content))["Summary"]

    assert _table_block(ws, "Sent by Device Type (per Sub-Distributor)", 5) == [
        ["Alpha", "ONT", 7, 5, 2],
        ["Alpha", "STB", 3, 3, 0],
        ["Total - Alpha", None, 10, 8, 2],
        ["Beta", "ONT", 4, 4, 0],
        ["Beta", "STB", 1, 0, 1],
        ["Total - Beta", None, 5, 4, 1],
    ]
    assert _table_block(ws, "Sent by Vendor (per Sub-Distributor)", 5) == [
        ["Alpha", "Huawei", 7, 5, 2],
        ["Alpha", "Skyworth", 3, 3, 0],
        ["Total - Alpha", None, 10, 8, 2],
        ["Beta", "Huawei", 4, 4, 0],
        ["Beta", "Skyworth", 1, 0, 1],
        ["Total - Beta", None, 5, 4, 1],
    ]


def test_workbook_rich_breakdown_global_section():
    content, _ = build_distribution_report_workbook(_rich_data(), "Tester")
    ws = load_workbook(io.BytesIO(content))["Breakdown"]

    assert _table_block(ws, "Global Device Type & Vendor Breakdown", 6) == [
        ["ONT", "Huawei", 10, 11, 9, 2],
        ["Total - ONT", None, 10, 11, 9, 2],
        ["STB", "Skyworth", 5, 4, 3, 1],
        ["Total - STB", None, 5, 4, 3, 1],
        ["Router", "TP-LINK", 7, 0, 0, 0],
        ["Total - Router", None, 7, 0, 0, 0],
        ["Unknown", "Unknown", 1, 0, 0, 0],
        ["Total - Unknown", None, 1, 0, 0, 0],
        ["GRAND TOTAL", None, 23, 15, 12, 3],
    ]


def test_workbook_rich_breakdown_per_sub_section():
    content, _ = build_distribution_report_workbook(_rich_data(), "Tester")
    ws = load_workbook(io.BytesIO(content))["Breakdown"]

    assert _table_block(ws, "Per-Sub-Distributor Device Type & Vendor Breakdown", 7) == [
        ["Alpha", "ONT", "Huawei", 7, 5, 2, 6],
        ["Alpha", "STB", "Skyworth", 3, 3, 0, 2],
        ["Total - Alpha", None, None, 10, 8, 2, 8],
        ["Beta", "ONT", "Huawei", 4, 4, 0, 4],
        ["Beta", "STB", "Skyworth", 1, 0, 1, 0],
        ["Total - Beta", None, None, 5, 4, 1, 4],
        ["GRAND TOTAL", None, None, 15, 12, 3, 12],
    ]


def test_workbook_onward_sent_row_shows_zero_in_hand():
    data = _workbook_data()
    data["global"].update(
        {
            "total_devices": 10,
            "free_pdic_stock": 0,
            "sent_total": 1,
            "sent_confirmed": 1,
            "sent_awaiting": 0,
            "active_sub_distributors": 1,
            "device_types": 1,
            "vendors": 1,
        }
    )
    data["global_breakdown"] = [
        {"device_type": "ONT", "manufacturer": "Huawei", "in_pdic": 0, "sent_total": 1, "sent_confirmed": 1, "sent_awaiting": 0}
    ]
    data["device_type_summary"] = [
        {"device_type": "ONT", "available": 0, "sent_total": 1, "sent_confirmed": 1, "sent_awaiting": 0}
    ]
    data["vendor_summary"] = [
        {"manufacturer": "Huawei", "available": 0, "sent_total": 1, "sent_confirmed": 1, "sent_awaiting": 0}
    ]
    data["sub_distributors"] = [
        {"holder_id": 1, "holder_name": "Alpha", "sent_total": 1, "sent_confirmed": 1, "sent_awaiting": 0, "in_hand": 0, "device_types": 1, "vendors": 1}
    ]
    data["sub_distributor_breakdown"] = [
        {"holder_id": 1, "holder_name": "Alpha", "device_type": "ONT", "manufacturer": "Huawei", "sent_total": 1, "sent_confirmed": 1, "sent_awaiting": 0, "in_hand": 0}
    ]
    data["sub_type_breakdown"] = [
        {"holder_id": 1, "holder_name": "Alpha", "device_type": "ONT", "sent_total": 1, "sent_confirmed": 1, "sent_awaiting": 0}
    ]
    data["sub_vendor_breakdown"] = [
        {"holder_id": 1, "holder_name": "Alpha", "manufacturer": "Huawei", "sent_total": 1, "sent_confirmed": 1, "sent_awaiting": 0}
    ]

    content, _ = build_distribution_report_workbook(data, "Tester")
    wb = load_workbook(io.BytesIO(content))

    assert _table_block(wb["Summary"], "Sub-Distributor Breakdown", 7) == [
        ["Alpha", 1, 1, 0, 0, 1, 1],
        ["TOTAL", 1, 1, 0, 0, None, None],
    ]
    assert _table_block(wb["Breakdown"], "Per-Sub-Distributor Device Type & Vendor Breakdown", 7) == [
        ["Alpha", "ONT", "Huawei", 1, 1, 0, 0],
        ["Total - Alpha", None, None, 1, 1, 0, 0],
        ["GRAND TOTAL", None, None, 1, 1, 0, 0],
    ]


def test_workbook_uses_all_time_filename_without_range():
    data = _workbook_data()
    data["range"] = {"start_date": None, "end_date": None, "label": "All Time"}

    _, filename = build_distribution_report_workbook(data, "Tester")

    assert filename.startswith("sub-distributor-device-report_all-time_")


def test_workbook_filename_for_partial_ranges():
    data = _workbook_data()
    data["range"] = {"start_date": "2026-01-01", "end_date": None, "label": "From 2026-01-01"}
    _, filename = build_distribution_report_workbook(data, "Tester")
    assert filename.startswith("sub-distributor-device-report_2026-01-01_end_")

    data["range"] = {"start_date": None, "end_date": "2026-01-31", "label": "Until 2026-01-31"}
    _, filename = build_distribution_report_workbook(data, "Tester")
    assert filename.startswith("sub-distributor-device-report_start_2026-01-31_")


def test_workbook_handles_empty_breakdowns():
    data = _workbook_data()
    data["global_breakdown"] = []
    data["device_type_summary"] = []
    data["vendor_summary"] = []
    data["sub_distributors"] = []
    data["sub_distributor_breakdown"] = []
    data["sub_type_breakdown"] = []
    data["sub_vendor_breakdown"] = []

    content, _ = build_distribution_report_workbook(data, "Tester")

    wb = load_workbook(io.BytesIO(content))
    assert "No devices match the selected range." in _rows(wb["Breakdown"])
    assert "No sub-distributor device activity for the selected range." in _rows(wb["Breakdown"])

    summary_labels = _rows(wb["Summary"])
    assert "No devices match the selected range." in summary_labels
    assert "No sub-distributor sent activity for the selected range." in summary_labels

    type_block = _table_block(wb["Summary"], "Device Type Summary", 5)
    assert type_block[0][0] == "No devices match the selected range."
    assert type_block[-1] == ["TOTAL", 0, 0, 0, 0]

    vendor_block = _table_block(wb["Summary"], "Vendor Summary", 5)
    assert vendor_block[0][0] == "No devices match the selected range."
    assert vendor_block[-1] == ["TOTAL", 0, 0, 0, 0]

    assert _table_block(wb["Summary"], "Sub-Distributor Breakdown", 7) == [
        ["TOTAL", 0, 0, 0, 0, None, None],
    ]


@pytest.mark.asyncio
async def test_export_returns_xlsx_payload_with_media_type():
    data = _workbook_data()
    with patch.object(drs, "get_distribution_report_data", new=AsyncMock(return_value=data)):
        result = await get_distribution_report_export(
            "2026-01-01", "2026-01-31", generated_by="Tester"
        )

    assert result["media_type"] == drs.MEDIA_TYPE
    assert result["content"].startswith(b"PK")
    assert result["filename"].startswith("sub-distributor-device-report_2026-01-01_2026-01-31_")
    assert result["filename"].endswith(".xlsx")

    wb = load_workbook(io.BytesIO(result["content"]))
    assert wb["Summary"]["B3"].value == "Tester"
    assert wb["Summary"]["B4"].value == "2026-01-01 to 2026-01-31"


def _scoped_results():
    return [
        _FakeResult(scalar_value=12),
        _FakeResult(first_row={"device_types": 2, "vendors": 2}),
        _FakeResult(rows=[{"id": 1, "name": "Alpha"}]),
        _FakeResult(
            rows=[
                {"holder_id": 1, "holder_name": "Alpha", "device_type": "ONT", "manufacturer": "Huawei", "bucket": "confirmed", "total": 5},
                {"holder_id": 1, "holder_name": "Alpha", "device_type": "ONT", "manufacturer": "Huawei", "bucket": "awaiting", "total": 2},
                {"holder_id": 1, "holder_name": "Alpha", "device_type": "STB", "manufacturer": "Skyworth", "bucket": "confirmed", "total": 3},
            ]
        ),
        _FakeResult(
            rows=[
                {"holder_id": 1, "holder_name": "Alpha", "device_type": "ONT", "manufacturer": "Huawei", "total": 6},
                {"holder_id": 1, "holder_name": "Alpha", "device_type": "STB", "manufacturer": "Skyworth", "total": 2},
            ]
        ),
    ]


@pytest.mark.asyncio
async def test_scoped_report_filters_everything_to_selected_sub_distributor():
    session = _FakeSession(_scoped_results())
    with patch.object(drs, "async_session_factory", return_value=session):
        data = await get_distribution_report_data(
            "2026-01-01", "2026-01-31", sub_distributor_id=1
        )

    assert data["filter"] == {"sub_distributor_id": 1, "sub_distributor_name": "Alpha"}
    assert data["global"] == {
        "total_devices": 12,
        "free_pdic_stock": 0,
        "sent_total": 10,
        "sent_confirmed": 8,
        "sent_awaiting": 2,
        "active_sub_distributors": 1,
        "device_types": 2,
        "vendors": 2,
    }
    assert [item["holder_name"] for item in data["sub_distributors"]] == ["Alpha"]
    assert data["sub_distributors"][0]["sent_total"] == 10
    assert data["sub_distributors"][0]["in_hand"] == 8
    assert data["global_breakdown"] == [
        {"device_type": "ONT", "manufacturer": "Huawei", "in_pdic": 0, "sent_total": 7, "sent_confirmed": 5, "sent_awaiting": 2},
        {"device_type": "STB", "manufacturer": "Skyworth", "in_pdic": 0, "sent_total": 3, "sent_confirmed": 3, "sent_awaiting": 0},
    ]
    assert all(item["holder_id"] == 1 for item in data["sub_distributor_breakdown"])

    assert len(session.executed) == 5
    total_sql, total_params = session.executed[0]
    assert "COUNT(DISTINCT d.id)" in total_sql
    assert "d.current_holder_id = :sub_distributor_id" in total_sql
    assert "sd_dist.to_user_id = :sub_distributor_id" in total_sql
    assert total_params["sub_distributor_id"] == 1
    assert total_params["device_start_date"] == "2026-01-01"

    stats_sql, _ = session.executed[1]
    assert "d.current_holder_id = :sub_distributor_id" in stats_sql

    subs_sql, subs_params = session.executed[2]
    assert "AND id = :sub_distributor_id" in subs_sql
    assert subs_params == {"sub_distributor_id": 1}

    sent_sql, sent_params = session.executed[3]
    assert sent_sql.count("AND dist.to_user_id = :sub_distributor_id") == 2
    assert sent_params["sub_distributor_id"] == 1

    hand_sql, hand_params = session.executed[4]
    assert "AND d.current_holder_id = :sub_distributor_id" in hand_sql
    assert hand_params["sub_distributor_id"] == 1

    assert not any("lock_dist" in sql for sql, _ in session.executed)


@pytest.mark.asyncio
async def test_scoped_report_rejects_unknown_or_inactive_sub_distributor():
    results = [
        _FakeResult(scalar_value=0),
        _FakeResult(first_row={"device_types": 0, "vendors": 0}),
        _FakeResult(rows=[]),
    ]
    session = _FakeSession(results)
    with patch.object(drs, "async_session_factory", return_value=session):
        with pytest.raises(ValueError, match="Active sub-distributor not found"):
            await get_distribution_report_data(sub_distributor_id=99)

    assert len(session.executed) == 3


@pytest.mark.asyncio
async def test_export_forwards_sub_distributor_filter():
    data = _workbook_data()
    data["filter"] = {"sub_distributor_id": 7, "sub_distributor_name": "Alpha"}
    mocked = AsyncMock(return_value=data)
    with patch.object(drs, "get_distribution_report_data", new=mocked):
        await get_distribution_report_export(
            "2026-01-01", "2026-01-31", generated_by="Tester", sub_distributor_id=7
        )

    mocked.assert_awaited_once_with(
        "2026-01-01", "2026-01-31", sub_distributor_id=7
    )


def test_workbook_shows_sub_distributor_filter_metadata_and_note():
    data = _workbook_data()
    data["filter"] = {"sub_distributor_id": 7, "sub_distributor_name": "Alpha"}

    content, _ = build_distribution_report_workbook(data, "Tester")
    wb = load_workbook(io.BytesIO(content))

    assert wb["Summary"]["A5"].value == "Sub-Distributor"
    assert wb["Summary"]["B5"].value == "Alpha"
    assert wb["Breakdown"]["B5"].value == "Alpha"
    summary_labels = _rows(wb["Summary"])
    assert any(
        "Filtered to sub-distributor: Alpha" in str(label)
        for label in summary_labels
    )

    unscoped_content, _ = build_distribution_report_workbook(_workbook_data(), "Tester")
    unscoped_wb = load_workbook(io.BytesIO(unscoped_content))
    assert unscoped_wb["Summary"]["B5"].value == "All Sub-Distributors"
