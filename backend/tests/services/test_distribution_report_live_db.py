"""Read-only verification of the sub-distributor report against the live MySQL.

These tests are skipped by default. Enable them with ``DMS_REPORT_LIVE_DB=1``
and point the usual DB_* environment variables at a database that contains
real data. They only issue SELECT statements.

The oracle is deliberately written differently from the service:

- Confirmed sends are summed from ``distributions.device_count`` (the
  distribution header) instead of counting ``device_history`` rows, then
  cross-checked against a DISTINCT pair count from ``device_history``.
- Free PDIC stock uses a LEFT JOIN instead of a NOT EXISTS subquery.
- Device end-date filtering uses ``< DATE_ADD(DATE(:end), INTERVAL 1 DAY)``
  to prove the whole end day is included.
"""

import io
import os
from datetime import date

import pytest
from openpyxl import load_workbook
from sqlalchemy import text

from app.database_sqlalchemy import async_session_factory, engine
from app.services.distribution_report_service import (
    build_distribution_report_workbook,
    get_distribution_report_data,
)

pytestmark = pytest.mark.skipif(
    os.getenv("DMS_REPORT_LIVE_DB") != "1",
    reason="Set DMS_REPORT_LIVE_DB=1 to run live-DB verification (read-only).",
)


@pytest.fixture(autouse=True)
async def _dispose_engine_between_tests():
    """Each test runs in its own event loop; empty the connection pool so a
    pooled aiomysql connection from a closed loop is never reused."""
    yield
    await engine.dispose()


async def _scalar(session, sql, params):
    return (await session.execute(text(sql), params)).scalar() or 0


async def _oracle(start, end):
    device_conditions = []
    device_params = {}
    if start:
        device_conditions.append("d.created_at >= :start")
        device_params["start"] = start
    if end:
        device_conditions.append("d.created_at < DATE_ADD(DATE(:end), INTERVAL 1 DAY)")
        device_params["end"] = end
    device_where = " AND ".join(device_conditions) or "1=1"

    distribution_conditions = []
    distribution_params = {}
    if start:
        distribution_conditions.append(
            "COALESCE(dist.date_of_distribution, DATE(dist.created_at)) >= DATE(:start)"
        )
        distribution_params["start"] = start
    if end:
        distribution_conditions.append(
            "COALESCE(dist.date_of_distribution, DATE(dist.created_at)) <= DATE(:end)"
        )
        distribution_params["end"] = end
    distribution_where = " AND ".join(distribution_conditions) or "1=1"

    async with async_session_factory() as session:
        total_devices = await _scalar(
            session, f"SELECT COUNT(*) FROM devices d WHERE {device_where}", device_params
        )
        free_pdic_stock = await _scalar(
            session,
            f"""
            SELECT COUNT(*)
            FROM devices d
            LEFT JOIN distributions lock_dist
              ON lock_dist.distribution_id = d.current_distribution_id
            WHERE d.status = 'available'
              AND d.current_holder_id IS NULL
              AND (
                  lock_dist.distribution_id IS NULL
                  OR lock_dist.status NOT IN ('pending_receipt', 'disputed')
              )
              AND {device_where}
            """,
            device_params,
        )
        sent_confirmed_header = await _scalar(
            session,
            f"""
            SELECT COALESCE(SUM(dist.device_count), 0)
            FROM distributions dist
            INNER JOIN users tu ON tu.id = dist.to_user_id
            WHERE dist.status = 'approved'
              AND tu.role = 'sub_distributor'
              AND tu.status = 'active'
              AND {distribution_where}
            """,
            distribution_params,
        )
        sent_confirmed_history = await _scalar(
            session,
            f"""
            SELECT COUNT(*)
            FROM (
                SELECT DISTINCT dist.distribution_id, dh.device_id
                FROM distributions dist
                INNER JOIN device_history dh
                  ON dh.distribution_id = dist.distribution_id
                 AND dh.action = 'bulk_distributed'
                INNER JOIN users tu ON tu.id = dist.to_user_id
                WHERE dist.status = 'approved'
                  AND tu.role = 'sub_distributor'
                  AND tu.status = 'active'
                  AND {distribution_where}
            ) pairs
            """,
            distribution_params,
        )
        sent_awaiting = await _scalar(
            session,
            f"""
            SELECT COUNT(*)
            FROM devices d
            INNER JOIN distributions dist
              ON dist.distribution_id = d.current_distribution_id
            INNER JOIN users tu ON tu.id = dist.to_user_id
            WHERE dist.status = 'pending_receipt'
              AND tu.role = 'sub_distributor'
              AND tu.status = 'active'
              AND {distribution_where}
            """,
            distribution_params,
        )
        in_hand = await _scalar(
            session,
            f"""
            SELECT COUNT(*)
            FROM devices d
            INNER JOIN users u ON u.id = d.current_holder_id
            WHERE u.role = 'sub_distributor'
              AND u.status = 'active'
              AND {device_where}
            """,
            device_params,
        )
        active_sub_distributors = await _scalar(
            session,
            "SELECT COUNT(*) FROM users WHERE role = 'sub_distributor' AND status = 'active'",
            {},
        )
        type_vendor = (
            await session.execute(
                text(
                    f"""
                    SELECT
                        COUNT(DISTINCT COALESCE(NULLIF(TRIM(d.device_type), ''), 'Unknown')) AS device_types,
                        COUNT(DISTINCT COALESCE(NULLIF(TRIM(d.manufacturer), ''), 'Unknown')) AS vendors
                    FROM devices d
                    WHERE {device_where}
                    """
                ),
                device_params,
            )
        ).mappings().first()

    return {
        "total_devices": int(total_devices),
        "free_pdic_stock": int(free_pdic_stock),
        "sent_confirmed": int(sent_confirmed_header),
        "sent_confirmed_history": int(sent_confirmed_history),
        "sent_awaiting": int(sent_awaiting),
        "sent_total": int(sent_confirmed_header) + int(sent_awaiting),
        "active_sub_distributors": int(active_sub_distributors),
        "in_hand": int(in_hand),
        "device_types": int(type_vendor["device_types"] or 0),
        "vendors": int(type_vendor["vendors"] or 0),
    }


async def _busiest_created_day():
    async with async_session_factory() as session:
        row = (
            await session.execute(
                text(
                    "SELECT DATE(created_at) AS day FROM devices "
                    "GROUP BY DATE(created_at) ORDER BY COUNT(*) DESC LIMIT 1"
                )
            )
        ).first()
    return str(row[0]) if row is not None else None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "start,end",
    [
        (None, None),
        (f"{date.today().year}-01-01", f"{date.today().year}-12-31"),
    ],
    ids=["all-time", "calendar-year"],
)
async def test_live_global_metrics_match_independent_queries(start, end):
    data = await get_distribution_report_data(start, end)
    oracle = await _oracle(start, end)
    global_summary = data["global"]

    assert global_summary["total_devices"] == oracle["total_devices"]
    assert global_summary["free_pdic_stock"] == oracle["free_pdic_stock"]
    assert global_summary["sent_confirmed"] == oracle["sent_confirmed"]
    assert global_summary["sent_awaiting"] == oracle["sent_awaiting"]
    assert global_summary["sent_total"] == oracle["sent_total"]
    assert global_summary["active_sub_distributors"] == oracle["active_sub_distributors"]
    assert global_summary["device_types"] == oracle["device_types"]
    assert global_summary["vendors"] == oracle["vendors"]

    assert oracle["sent_confirmed"] == oracle["sent_confirmed_history"]


@pytest.mark.asyncio
async def test_live_single_day_range_includes_whole_day():
    day = await _busiest_created_day()
    if day is None:
        pytest.skip("no devices in the live database")

    single_day = await get_distribution_report_data(day, day)
    oracle = await _oracle(day, day)

    assert oracle["total_devices"] > 0
    assert single_day["global"]["total_devices"] == oracle["total_devices"]
    assert single_day["global"]["free_pdic_stock"] == oracle["free_pdic_stock"]
    assert single_day["global"]["sent_total"] == oracle["sent_total"]
    assert sum(item["in_hand"] for item in single_day["sub_distributors"]) == oracle["in_hand"]


@pytest.mark.asyncio
async def test_live_aggregations_are_internally_consistent():
    data = await get_distribution_report_data()
    oracle = await _oracle(None, None)
    global_summary = data["global"]

    assert sum(item["available"] for item in data["device_type_summary"]) == global_summary["free_pdic_stock"]
    assert sum(item["sent_total"] for item in data["device_type_summary"]) == global_summary["sent_total"]
    assert sum(item["sent_confirmed"] for item in data["device_type_summary"]) == global_summary["sent_confirmed"]
    assert sum(item["sent_awaiting"] for item in data["device_type_summary"]) == global_summary["sent_awaiting"]

    assert sum(item["available"] for item in data["vendor_summary"]) == global_summary["free_pdic_stock"]
    assert sum(item["sent_total"] for item in data["vendor_summary"]) == global_summary["sent_total"]
    assert sum(item["sent_confirmed"] for item in data["vendor_summary"]) == global_summary["sent_confirmed"]
    assert sum(item["sent_awaiting"] for item in data["vendor_summary"]) == global_summary["sent_awaiting"]

    assert sum(item["in_pdic"] for item in data["global_breakdown"]) == global_summary["free_pdic_stock"]
    assert sum(item["sent_total"] for item in data["global_breakdown"]) == global_summary["sent_total"]

    assert sum(item["sent_total"] for item in data["sub_distributors"]) == global_summary["sent_total"]
    assert sum(item["sent_confirmed"] for item in data["sub_distributors"]) == global_summary["sent_confirmed"]
    assert sum(item["sent_awaiting"] for item in data["sub_distributors"]) == global_summary["sent_awaiting"]
    assert sum(item["in_hand"] for item in data["sub_distributors"]) == oracle["in_hand"]

    assert sum(item["sent_total"] for item in data["sub_type_breakdown"]) == global_summary["sent_total"]
    assert sum(item["sent_total"] for item in data["sub_vendor_breakdown"]) == global_summary["sent_total"]
    assert sum(item["sent_total"] for item in data["sub_distributor_breakdown"]) == global_summary["sent_total"]
    assert sum(item["in_hand"] for item in data["sub_distributor_breakdown"]) == oracle["in_hand"]

    assert len(data["sub_distributors"]) == global_summary["active_sub_distributors"]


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


@pytest.mark.asyncio
async def test_live_workbook_totals_match_live_data():
    data = await get_distribution_report_data()
    content, filename = build_distribution_report_workbook(data, "Live Check")
    wb = load_workbook(io.BytesIO(content))

    assert filename.startswith("sub-distributor-device-report_all-time_")
    assert filename.endswith(".xlsx")

    summary = wb["Summary"]
    assert summary["B3"].value == "Live Check"
    assert summary["B4"].value == "All Time"

    expected_metrics = {
        "Total Devices (created in range)": data["global"]["total_devices"],
        "Free PDIC Stock": data["global"]["free_pdic_stock"],
        "Sent to Sub-Distributors": data["global"]["sent_total"],
        "  - Confirmed": data["global"]["sent_confirmed"],
        "  - Awaiting Confirmation": data["global"]["sent_awaiting"],
        "Active Sub-Distributors": data["global"]["active_sub_distributors"],
        "Device Types": data["global"]["device_types"],
        "Vendors": data["global"]["vendors"],
    }
    for label, value in expected_metrics.items():
        row = _find_row(summary, label)
        assert summary.cell(row=row, column=2).value == value, label

    expected_type_total = [
        "TOTAL",
        data["global"]["free_pdic_stock"],
        data["global"]["sent_total"],
        data["global"]["sent_confirmed"],
        data["global"]["sent_awaiting"],
    ]
    assert _table_block(summary, "Device Type Summary", 5)[-1] == expected_type_total

    expected_vendor_total = [
        "TOTAL",
        data["global"]["free_pdic_stock"],
        data["global"]["sent_total"],
        data["global"]["sent_confirmed"],
        data["global"]["sent_awaiting"],
    ]
    assert _table_block(summary, "Vendor Summary", 5)[-1] == expected_vendor_total

    expected_sub_total = [
        "TOTAL",
        data["global"]["sent_total"],
        data["global"]["sent_confirmed"],
        data["global"]["sent_awaiting"],
        sum(item["in_hand"] for item in data["sub_distributors"]),
        None,
        None,
    ]
    assert _table_block(summary, "Sub-Distributor Breakdown", 7)[-1] == expected_sub_total

    breakdown = wb["Breakdown"]
    assert _table_block(breakdown, "Global Device Type & Vendor Breakdown", 6)[-1] == [
        "GRAND TOTAL",
        None,
        data["global"]["free_pdic_stock"],
        data["global"]["sent_total"],
        data["global"]["sent_confirmed"],
        data["global"]["sent_awaiting"],
    ]
    assert _table_block(breakdown, "Per-Sub-Distributor Device Type & Vendor Breakdown", 7)[-1] == [
        "GRAND TOTAL",
        None,
        None,
        data["global"]["sent_total"],
        data["global"]["sent_confirmed"],
        data["global"]["sent_awaiting"],
        sum(item["in_hand"] for item in data["sub_distributors"]),
    ]
