"""Sub-distributor device Excel report.

This module is self-contained: it only reads data and builds an Excel
workbook. It does not modify any existing dashboard/report code path.

Definitions used by the report
------------------------------
- Total Devices: every device created within the selected range.
- Free PDIC Stock: available devices with no holder, created in range, and
  not locked in an unconfirmed/disputed distribution.
- Sent to Sub-Distributors: devices in distributions to active
  ``sub_distributor`` accounts with status ``approved`` or
  ``pending_receipt``, dated within the range (any sender). Approved sends
  come from ``device_history``; pending sends come from
  ``devices.current_distribution_id``.
- In Hand: devices currently held by an active sub-distributor, created in
  range.

When ``sub_distributor_id`` is supplied the entire report is scoped to that
active sub-distributor: device counts only include devices associated with
them, sent/in-hand metrics only include distributions to them, and PDIC-owned
stock figures become zero because free PDIC stock is not attributable to a
sub-distributor.
"""

import io
from datetime import datetime
from typing import Any, Dict, List, Optional, Set, Tuple

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from sqlalchemy import text

from app.database_sqlalchemy import async_session_factory


MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

TITLE_FILL = PatternFill("solid", fgColor="1F4E78")
SECTION_FILL = PatternFill("solid", fgColor="E2EFDA")
HEADER_FILL = PatternFill("solid", fgColor="D9E1F2")
TOTAL_FILL = PatternFill("solid", fgColor="FFF2CC")
_THIN_SIDE = Side(style="thin", color="BFBFBF")
BORDER = Border(left=_THIN_SIDE, right=_THIN_SIDE, top=_THIN_SIDE, bottom=_THIN_SIDE)


def _device_date_clause(params: Dict[str, Any], start_date: Optional[str], end_date: Optional[str], alias: str = "d") -> str:
    """Filter devices by ``created_at``. The end date is inclusive of the whole
    day, so a same-day range includes every device created that day."""
    conditions: List[str] = []
    if start_date:
        conditions.append(f"{alias}.created_at >= :device_start_date")
        params["device_start_date"] = start_date
    if end_date:
        conditions.append(
            f"{alias}.created_at < DATE_ADD(DATE(:device_end_date), INTERVAL 1 DAY)"
        )
        params["device_end_date"] = end_date
    return " AND ".join(conditions) if conditions else "1=1"


def _distribution_date_clause(params: Dict[str, Any], start_date: Optional[str], end_date: Optional[str]) -> str:
    """Filter distributions by their business date (fallback created_at)."""
    conditions: List[str] = []
    if start_date:
        conditions.append(
            "COALESCE(dist.date_of_distribution, DATE(dist.created_at)) >= DATE(:distribution_start_date)"
        )
        params["distribution_start_date"] = start_date
    if end_date:
        conditions.append(
            "COALESCE(dist.date_of_distribution, DATE(dist.created_at)) <= DATE(:distribution_end_date)"
        )
        params["distribution_end_date"] = end_date
    return " AND ".join(conditions) if conditions else "1=1"


def _sub_distributor_device_clause(alias: str, sub_distributor_id: Optional[int]) -> str:
    """Restrict device rows to devices associated with one sub-distributor."""
    if sub_distributor_id is None:
        return "1=1"
    return f"""(
        {alias}.current_holder_id = :sub_distributor_id
        OR EXISTS (
            SELECT 1
            FROM device_history sd_dh
            INNER JOIN distributions sd_dist ON sd_dh.distribution_id = sd_dist.distribution_id
            WHERE sd_dh.device_id = {alias}.id
              AND sd_dist.to_user_id = :sub_distributor_id
              AND sd_dist.status = 'approved'
              AND sd_dh.action = 'bulk_distributed'
        )
        OR EXISTS (
            SELECT 1
            FROM distributions sd_pending
            WHERE sd_pending.distribution_id = {alias}.current_distribution_id
              AND sd_pending.to_user_id = :sub_distributor_id
              AND sd_pending.status = 'pending_receipt'
        )
    )"""


def _range_label(start_date: Optional[str], end_date: Optional[str]) -> str:
    if start_date and end_date:
        return f"{str(start_date)[:10]} to {str(end_date)[:10]}"
    if start_date:
        return f"From {str(start_date)[:10]}"
    if end_date:
        return f"Until {str(end_date)[:10]}"
    return "All Time"


def _filename_part(value: str) -> str:
    cleaned = "".join(ch if ch.isalnum() or ch in {"-", "_"} else "-" for ch in str(value or ""))
    return cleaned.strip("-") or "unknown"


def _normalize_type(value: Any) -> str:
    return str(value or "").strip() or "Unknown"


async def get_distribution_report_data(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    sub_distributor_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Aggregate the report data with a handful of grouped queries."""
    params: Dict[str, Any] = {}
    if sub_distributor_id is not None:
        params["sub_distributor_id"] = int(sub_distributor_id)
        sub_distributor_id = int(sub_distributor_id)
    is_scoped = sub_distributor_id is not None
    device_cond = _device_date_clause(params, start_date, end_date)
    distribution_cond = _distribution_date_clause(params, start_date, end_date)
    scoped_device_cond = _sub_distributor_device_clause("d", sub_distributor_id)
    device_scope_cond = (
        f"({device_cond}) AND {scoped_device_cond}" if is_scoped else device_cond
    )
    sent_scope_clause = (
        "AND dist.to_user_id = :sub_distributor_id" if is_scoped else ""
    )
    in_hand_scope_clause = (
        "AND d.current_holder_id = :sub_distributor_id" if is_scoped else ""
    )

    async with async_session_factory() as session:
        total_select = "COUNT(DISTINCT d.id)" if is_scoped else "COUNT(*)"
        total_devices = (
            await session.execute(
                text(f"SELECT {total_select} FROM devices d WHERE {device_scope_cond}"),
                params,
            )
        ).scalar() or 0

        type_vendor_stats = (
            await session.execute(
                text(
                    f"""
                    SELECT
                        COUNT(DISTINCT COALESCE(NULLIF(TRIM(d.device_type), ''), 'Unknown')) AS device_types,
                        COUNT(DISTINCT COALESCE(NULLIF(TRIM(d.manufacturer), ''), 'Unknown')) AS vendors
                    FROM devices d
                    WHERE {device_scope_cond}
                    """
                ),
                params,
            )
        ).mappings().first()

        sub_params: Dict[str, Any] = {}
        sub_filter = ""
        if is_scoped:
            sub_filter = " AND id = :sub_distributor_id"
            sub_params["sub_distributor_id"] = sub_distributor_id
        sub_rows = (
            await session.execute(
                text(
                    f"""
                    SELECT id, name
                    FROM users
                    WHERE role = 'sub_distributor' AND status = 'active'{sub_filter}
                    ORDER BY name
                    """
                ),
                sub_params,
            )
        ).mappings().all()

        if is_scoped and not sub_rows:
            raise ValueError("Active sub-distributor not found")

        if is_scoped:
            free_rows = []
        else:
            free_rows = (
                await session.execute(
                    text(
                        f"""
                        SELECT
                            COALESCE(NULLIF(TRIM(d.device_type), ''), 'Unknown') AS device_type,
                            COALESCE(NULLIF(TRIM(d.manufacturer), ''), 'Unknown') AS manufacturer,
                            COUNT(*) AS total
                        FROM devices d
                        WHERE d.status = 'available'
                          AND d.current_holder_id IS NULL
                          AND {device_cond}
                          AND NOT EXISTS (
                              SELECT 1
                              FROM distributions lock_dist
                              WHERE lock_dist.distribution_id = d.current_distribution_id
                                AND lock_dist.status IN ('pending_receipt', 'disputed')
                          )
                        GROUP BY device_type, manufacturer
                        """
                    ),
                    params,
                )
            ).mappings().all()

        sent_rows = (
            await session.execute(
                text(
                    f"""
                    SELECT
                        holder_id,
                        holder_name,
                        device_type,
                        manufacturer,
                        bucket,
                        COUNT(DISTINCT distribution_ref, device_ref) AS total
                    FROM (
                        SELECT
                            dist.distribution_id AS distribution_ref,
                            dh.device_id AS device_ref,
                            dist.to_user_id AS holder_id,
                            COALESCE(NULLIF(TRIM(tu.name), ''), 'Unknown') AS holder_name,
                            COALESCE(NULLIF(TRIM(d.device_type), ''), 'Unknown') AS device_type,
                            COALESCE(NULLIF(TRIM(d.manufacturer), ''), 'Unknown') AS manufacturer,
                            'confirmed' AS bucket
                        FROM device_history dh
                        INNER JOIN distributions dist ON dh.distribution_id = dist.distribution_id
                        INNER JOIN devices d ON dh.device_id = d.id
                        INNER JOIN users tu ON dist.to_user_id = tu.id
                        WHERE dist.status = 'approved'
                          AND dh.action = 'bulk_distributed'
                          AND tu.role = 'sub_distributor'
                          AND tu.status = 'active'
                          AND {distribution_cond}
                          {sent_scope_clause}

                        UNION ALL

                        SELECT
                            dist.distribution_id AS distribution_ref,
                            d.id AS device_ref,
                            dist.to_user_id AS holder_id,
                            COALESCE(NULLIF(TRIM(tu.name), ''), 'Unknown') AS holder_name,
                            COALESCE(NULLIF(TRIM(d.device_type), ''), 'Unknown') AS device_type,
                            COALESCE(NULLIF(TRIM(d.manufacturer), ''), 'Unknown') AS manufacturer,
                            'awaiting' AS bucket
                        FROM devices d
                        INNER JOIN distributions dist ON d.current_distribution_id = dist.distribution_id
                        INNER JOIN users tu ON dist.to_user_id = tu.id
                        WHERE dist.status = 'pending_receipt'
                          AND tu.role = 'sub_distributor'
                          AND tu.status = 'active'
                          AND {distribution_cond}
                          {sent_scope_clause}
                    ) sent
                    GROUP BY holder_id, holder_name, device_type, manufacturer, bucket
                    """
                ),
                params,
            )
        ).mappings().all()

        in_hand_rows = (
            await session.execute(
                text(
                    f"""
                    SELECT
                        d.current_holder_id AS holder_id,
                        COALESCE(NULLIF(TRIM(u.name), ''), 'Unknown') AS holder_name,
                        COALESCE(NULLIF(TRIM(d.device_type), ''), 'Unknown') AS device_type,
                        COALESCE(NULLIF(TRIM(d.manufacturer), ''), 'Unknown') AS manufacturer,
                        COUNT(*) AS total
                    FROM devices d
                    INNER JOIN users u ON d.current_holder_id = u.id
                    WHERE u.role = 'sub_distributor'
                      AND u.status = 'active'
                      {in_hand_scope_clause}
                      AND {device_cond}
                    GROUP BY holder_id, holder_name, device_type, manufacturer
                    """
                ),
                params,
            )
        ).mappings().all()

    sub_entries: Dict[int, Dict[str, Any]] = {}
    for row in sub_rows:
        holder_id = int(row["id"])
        sub_entries[holder_id] = {
            "holder_id": holder_id,
            "holder_name": _normalize_type(row["name"]),
            "sent_total": 0,
            "sent_confirmed": 0,
            "sent_awaiting": 0,
            "in_hand": 0,
            "device_types": set(),
            "vendors": set(),
        }

    free_total = 0
    free_breakdown: Dict[Tuple[str, str], int] = {}
    for row in free_rows:
        count = int(row["total"] or 0)
        free_total += count
        free_breakdown[(row["device_type"], row["manufacturer"])] = count

    global_sent = 0
    global_confirmed = 0
    global_awaiting = 0
    global_sent_breakdown: Dict[Tuple[str, str], Dict[str, int]] = {}
    breakdown: Dict[Tuple[int, str, str], Dict[str, int]] = {}

    for row in sent_rows:
        holder_id = int(row["holder_id"])
        entry = sub_entries.get(holder_id)
        if entry is None:
            continue
        count = int(row["total"] or 0)
        bucket = row["bucket"]
        device_type = row["device_type"]
        manufacturer = row["manufacturer"]

        entry["sent_total"] += count
        if bucket == "confirmed":
            entry["sent_confirmed"] += count
            global_confirmed += count
        else:
            entry["sent_awaiting"] += count
            global_awaiting += count
        global_sent += count
        entry["device_types"].add(device_type)
        entry["vendors"].add(manufacturer)

        global_bucket = global_sent_breakdown.setdefault(
            (device_type, manufacturer), {"confirmed": 0, "awaiting": 0}
        )
        global_bucket[bucket] += count

        holder_bucket = breakdown.setdefault(
            (holder_id, device_type, manufacturer),
            {"confirmed": 0, "awaiting": 0, "in_hand": 0},
        )
        holder_bucket[bucket] += count

    for row in in_hand_rows:
        holder_id = int(row["holder_id"])
        entry = sub_entries.get(holder_id)
        if entry is None:
            continue
        count = int(row["total"] or 0)
        device_type = row["device_type"]
        manufacturer = row["manufacturer"]

        entry["in_hand"] += count
        entry["device_types"].add(device_type)
        entry["vendors"].add(manufacturer)

        holder_bucket = breakdown.setdefault(
            (holder_id, device_type, manufacturer),
            {"confirmed": 0, "awaiting": 0, "in_hand": 0},
        )
        holder_bucket["in_hand"] += count

    sub_distributors: List[Dict[str, Any]] = []
    for entry in sub_entries.values():
        sub_distributors.append(
            {
                "holder_id": entry["holder_id"],
                "holder_name": entry["holder_name"],
                "sent_total": entry["sent_total"],
                "sent_confirmed": entry["sent_confirmed"],
                "sent_awaiting": entry["sent_awaiting"],
                "in_hand": entry["in_hand"],
                "device_types": len(entry["device_types"]),
                "vendors": len(entry["vendors"]),
            }
        )
    sub_distributors.sort(
        key=lambda item: (
            -item["sent_total"],
            -item["in_hand"],
            item["holder_name"].lower(),
        )
    )

    holder_order = {item["holder_id"]: index for index, item in enumerate(sub_distributors)}

    sub_breakdown: List[Dict[str, Any]] = []
    for (holder_id, device_type, manufacturer), bucket in breakdown.items():
        sent_total = bucket["confirmed"] + bucket["awaiting"]
        if sent_total == 0 and bucket["in_hand"] == 0:
            continue
        entry = sub_entries[holder_id]
        sub_breakdown.append(
            {
                "holder_id": holder_id,
                "holder_name": entry["holder_name"],
                "device_type": device_type,
                "manufacturer": manufacturer,
                "sent_total": sent_total,
                "sent_confirmed": bucket["confirmed"],
                "sent_awaiting": bucket["awaiting"],
                "in_hand": bucket["in_hand"],
            }
        )
    sub_breakdown.sort(
        key=lambda item: (
            holder_order.get(item["holder_id"], 9999),
            item["device_type"].lower(),
            -item["sent_total"],
            -item["in_hand"],
            item["manufacturer"].lower(),
        )
    )

    global_breakdown: List[Dict[str, Any]] = []
    type_totals: Dict[str, int] = {}
    for key in set(free_breakdown) | set(global_sent_breakdown):
        device_type, manufacturer = key
        in_pdic = int(free_breakdown.get(key, 0))
        sent_bucket = global_sent_breakdown.get(key, {"confirmed": 0, "awaiting": 0})
        sent_confirmed = int(sent_bucket.get("confirmed", 0))
        sent_awaiting = int(sent_bucket.get("awaiting", 0))
        sent_total = sent_confirmed + sent_awaiting
        type_totals[device_type] = type_totals.get(device_type, 0) + in_pdic + sent_total
        global_breakdown.append(
            {
                "device_type": device_type,
                "manufacturer": manufacturer,
                "in_pdic": in_pdic,
                "sent_total": sent_total,
                "sent_confirmed": sent_confirmed,
                "sent_awaiting": sent_awaiting,
            }
        )
    global_breakdown.sort(
        key=lambda item: (
            -type_totals.get(item["device_type"], 0),
            item["device_type"].lower(),
            -item["sent_total"],
            -item["in_pdic"],
            item["manufacturer"].lower(),
        )
    )

    device_type_summary_map: Dict[str, Dict[str, int]] = {}
    vendor_summary_map: Dict[str, Dict[str, int]] = {}
    for item in global_breakdown:
        type_bucket = device_type_summary_map.setdefault(
            item["device_type"],
            {"available": 0, "sent_total": 0, "sent_confirmed": 0, "sent_awaiting": 0},
        )
        type_bucket["available"] += item["in_pdic"]
        type_bucket["sent_total"] += item["sent_total"]
        type_bucket["sent_confirmed"] += item["sent_confirmed"]
        type_bucket["sent_awaiting"] += item["sent_awaiting"]

        vendor_bucket = vendor_summary_map.setdefault(
            item["manufacturer"],
            {"available": 0, "sent_total": 0, "sent_confirmed": 0, "sent_awaiting": 0},
        )
        vendor_bucket["available"] += item["in_pdic"]
        vendor_bucket["sent_total"] += item["sent_total"]
        vendor_bucket["sent_confirmed"] += item["sent_confirmed"]
        vendor_bucket["sent_awaiting"] += item["sent_awaiting"]

    device_type_summary = [
        {"device_type": device_type, **bucket}
        for device_type, bucket in device_type_summary_map.items()
    ]
    device_type_summary.sort(
        key=lambda item: (
            -(item["available"] + item["sent_total"]),
            item["device_type"].lower(),
        )
    )

    vendor_summary = [
        {"manufacturer": manufacturer, **bucket}
        for manufacturer, bucket in vendor_summary_map.items()
    ]
    vendor_summary.sort(
        key=lambda item: (
            -(item["available"] + item["sent_total"]),
            item["manufacturer"].lower(),
        )
    )

    sub_type_map: Dict[Tuple[int, str], Dict[str, int]] = {}
    sub_vendor_map: Dict[Tuple[int, str], Dict[str, int]] = {}
    for item in sub_breakdown:
        if item["sent_total"] == 0:
            continue
        type_key = (item["holder_id"], item["device_type"])
        type_bucket = sub_type_map.setdefault(
            type_key, {"sent_total": 0, "sent_confirmed": 0, "sent_awaiting": 0}
        )
        type_bucket["sent_total"] += item["sent_total"]
        type_bucket["sent_confirmed"] += item["sent_confirmed"]
        type_bucket["sent_awaiting"] += item["sent_awaiting"]

        vendor_key = (item["holder_id"], item["manufacturer"])
        vendor_bucket = sub_vendor_map.setdefault(
            vendor_key, {"sent_total": 0, "sent_confirmed": 0, "sent_awaiting": 0}
        )
        vendor_bucket["sent_total"] += item["sent_total"]
        vendor_bucket["sent_confirmed"] += item["sent_confirmed"]
        vendor_bucket["sent_awaiting"] += item["sent_awaiting"]

    sub_type_breakdown = [
        {
            "holder_id": holder_id,
            "holder_name": sub_entries[holder_id]["holder_name"],
            "device_type": device_type,
            **bucket,
        }
        for (holder_id, device_type), bucket in sub_type_map.items()
    ]
    sub_type_breakdown.sort(
        key=lambda item: (
            holder_order.get(item["holder_id"], 9999),
            -item["sent_total"],
            item["device_type"].lower(),
        )
    )

    sub_vendor_breakdown = [
        {
            "holder_id": holder_id,
            "holder_name": sub_entries[holder_id]["holder_name"],
            "manufacturer": manufacturer,
            **bucket,
        }
        for (holder_id, manufacturer), bucket in sub_vendor_map.items()
    ]
    sub_vendor_breakdown.sort(
        key=lambda item: (
            holder_order.get(item["holder_id"], 9999),
            -item["sent_total"],
            item["manufacturer"].lower(),
        )
    )

    selected_sub_name = (
        _normalize_type(sub_rows[0]["name"]) if is_scoped and sub_rows else None
    )

    return {
        "range": {
            "start_date": start_date,
            "end_date": end_date,
            "label": _range_label(start_date, end_date),
        },
        "filter": {
            "sub_distributor_id": sub_distributor_id,
            "sub_distributor_name": selected_sub_name,
        },
        "global": {
            "total_devices": int(total_devices or 0),
            "free_pdic_stock": free_total,
            "sent_total": global_sent,
            "sent_confirmed": global_confirmed,
            "sent_awaiting": global_awaiting,
            "active_sub_distributors": len(sub_rows),
            "device_types": int(type_vendor_stats["device_types"] or 0) if type_vendor_stats else 0,
            "vendors": int(type_vendor_stats["vendors"] or 0) if type_vendor_stats else 0,
        },
        "global_breakdown": global_breakdown,
        "device_type_summary": device_type_summary,
        "vendor_summary": vendor_summary,
        "sub_distributors": sub_distributors,
        "sub_distributor_breakdown": sub_breakdown,
        "sub_type_breakdown": sub_type_breakdown,
        "sub_vendor_breakdown": sub_vendor_breakdown,
    }


def _style_title(ws, title: str, last_col: int) -> None:
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=last_col)
    cell = ws.cell(row=1, column=1, value=title)
    cell.font = Font(name="Calibri", size=14, bold=True, color="FFFFFF")
    cell.fill = TITLE_FILL
    cell.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[1].height = 26


def _write_meta(ws, row: int, label: str, value: str) -> None:
    label_cell = ws.cell(row=row, column=1, value=label)
    label_cell.font = Font(bold=True)
    ws.cell(row=row, column=2, value=value)


def _section_header(ws, row: int, label: str, last_col: int) -> None:
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=last_col)
    cell = ws.cell(row=row, column=1, value=label)
    cell.font = Font(bold=True, size=11, color="1F4E78")
    cell.fill = SECTION_FILL
    cell.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[row].height = 20


def _table_header(ws, row: int, headers: List[str]) -> None:
    for index, header in enumerate(headers, start=1):
        cell = ws.cell(row=row, column=index, value=header)
        cell.font = Font(bold=True)
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = BORDER
    ws.row_dimensions[row].height = 28


def _write_row(ws, row: int, values: List[Any], *, bold: bool = False, fill: Optional[PatternFill] = None) -> None:
    for index, value in enumerate(values, start=1):
        cell = ws.cell(row=row, column=index, value=value)
        cell.border = BORDER
        if bold:
            cell.font = Font(bold=True)
        if fill is not None:
            cell.fill = fill
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            cell.number_format = "#,##0"
            cell.alignment = Alignment(horizontal="right")
        else:
            cell.alignment = Alignment(horizontal="left" if index == 1 else "center")


def _write_note(ws, row: int, note: str, last_col: int) -> None:
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=last_col)
    cell = ws.cell(row=row, column=1, value=note)
    cell.font = Font(italic=True, size=9, color="595959")
    cell.alignment = Alignment(wrap_text=True, vertical="top")


def _set_widths(ws, widths: List[int]) -> None:
    for index, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(index)].width = width


def _build_summary_sheet(workbook: Workbook, data: Dict[str, Any], meta: Dict[str, str]) -> None:
    ws = workbook.active
    ws.title = "Summary"
    last_col = 7

    _style_title(ws, "Sub-Distributor Device Report", last_col)
    row = 2
    _write_meta(ws, row, "Generated at", meta["generated_at"])
    row += 1
    _write_meta(ws, row, "Generated by", meta["generated_by"])
    row += 1
    _write_meta(ws, row, "Date range", meta["range_label"])
    row += 1
    _write_meta(ws, row, "Sub-Distributor", meta["sub_distributor_label"])
    row += 2

    _section_header(ws, row, "Global Summary", last_col)
    row += 1
    summary = data["global"]
    metrics = [
        ("Total Devices (created in range)", summary["total_devices"]),
        ("Free PDIC Stock", summary["free_pdic_stock"]),
        ("Sent to Sub-Distributors", summary["sent_total"]),
        ("  - Confirmed", summary["sent_confirmed"]),
        ("  - Awaiting Confirmation", summary["sent_awaiting"]),
        ("Active Sub-Distributors", summary["active_sub_distributors"]),
        ("Device Types", summary["device_types"]),
        ("Vendors", summary["vendors"]),
    ]
    for label, value in metrics:
        label_cell = ws.cell(row=row, column=1, value=label)
        label_cell.border = BORDER
        value_cell = ws.cell(row=row, column=2, value=int(value or 0))
        value_cell.number_format = "#,##0"
        value_cell.alignment = Alignment(horizontal="right")
        value_cell.border = BORDER
        row += 1

    row += 1

    def write_global_summary_table(title: str, label_header: str, rows: List[Dict[str, Any]], label_key: str) -> None:
        nonlocal row
        _section_header(ws, row, title, last_col)
        row += 1
        _table_header(ws, row, [label_header, "Available", "Sent Total", "Confirmed", "Awaiting"])
        row += 1
        if not rows:
            ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=5)
            cell = ws.cell(row=row, column=1, value="No devices match the selected range.")
            cell.font = Font(italic=True, color="595959")
            row += 1
        for item in rows:
            _write_row(
                ws,
                row,
                [
                    item[label_key],
                    item["available"],
                    item["sent_total"],
                    item["sent_confirmed"],
                    item["sent_awaiting"],
                ],
            )
            row += 1
        _write_row(
            ws,
            row,
            [
                "TOTAL",
                sum(item["available"] for item in rows),
                sum(item["sent_total"] for item in rows),
                sum(item["sent_confirmed"] for item in rows),
                sum(item["sent_awaiting"] for item in rows),
            ],
            bold=True,
            fill=TOTAL_FILL,
        )
        row += 2

    write_global_summary_table(
        "Device Type Summary", "Device Type", data["device_type_summary"], "device_type"
    )
    write_global_summary_table(
        "Vendor Summary", "Vendor", data["vendor_summary"], "manufacturer"
    )

    _section_header(ws, row, "Sub-Distributor Breakdown", last_col)
    row += 1
    headers = ["Sub-Distributor", "Sent Total", "Confirmed", "Awaiting", "In Hand", "Device Types", "Vendors"]
    _table_header(ws, row, headers)
    table_header_row = row
    row += 1

    first_data_row = row
    for entry in data["sub_distributors"]:
        _write_row(
            ws,
            row,
            [
                entry["holder_name"],
                entry["sent_total"],
                entry["sent_confirmed"],
                entry["sent_awaiting"],
                entry["in_hand"],
                entry["device_types"],
                entry["vendors"],
            ],
        )
        row += 1
    last_data_row = row - 1

    _write_row(
        ws,
        row,
        [
            "TOTAL",
            sum(entry["sent_total"] for entry in data["sub_distributors"]),
            sum(entry["sent_confirmed"] for entry in data["sub_distributors"]),
            sum(entry["sent_awaiting"] for entry in data["sub_distributors"]),
            sum(entry["in_hand"] for entry in data["sub_distributors"]),
            "",
            "",
        ],
        bold=True,
        fill=TOTAL_FILL,
    )
    row += 2

    def write_sub_sent_table(title: str, label_header: str, rows: List[Dict[str, Any]], label_key: str) -> None:
        nonlocal row
        _section_header(ws, row, title, last_col)
        row += 1
        _table_header(ws, row, ["Sub-Distributor", label_header, "Sent Total", "Confirmed", "Awaiting"])
        row += 1
        if not rows:
            ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=5)
            cell = ws.cell(row=row, column=1, value="No sub-distributor sent activity for the selected range.")
            cell.font = Font(italic=True, color="595959")
            row += 1
            row += 1
            return

        current_holder: Optional[int] = None
        holder_name = ""
        holder_totals = {"sent_total": 0, "sent_confirmed": 0, "sent_awaiting": 0}

        def flush_holder() -> None:
            nonlocal row, current_holder, holder_totals
            if current_holder is None:
                return
            _write_row(
                ws,
                row,
                [
                    f"Total - {holder_name}",
                    "",
                    holder_totals["sent_total"],
                    holder_totals["sent_confirmed"],
                    holder_totals["sent_awaiting"],
                ],
                bold=True,
                fill=TOTAL_FILL,
            )
            row += 1

        for item in rows:
            if item["holder_id"] != current_holder:
                flush_holder()
                current_holder = item["holder_id"]
                holder_name = item["holder_name"]
                holder_totals = {"sent_total": 0, "sent_confirmed": 0, "sent_awaiting": 0}
            _write_row(
                ws,
                row,
                [
                    item["holder_name"],
                    item[label_key],
                    item["sent_total"],
                    item["sent_confirmed"],
                    item["sent_awaiting"],
                ],
            )
            holder_totals["sent_total"] += item["sent_total"]
            holder_totals["sent_confirmed"] += item["sent_confirmed"]
            holder_totals["sent_awaiting"] += item["sent_awaiting"]
            row += 1
        flush_holder()
        row += 2

    write_sub_sent_table(
        "Sent by Device Type (per Sub-Distributor)",
        "Device Type",
        data["sub_type_breakdown"],
        "device_type",
    )
    write_sub_sent_table(
        "Sent by Vendor (per Sub-Distributor)",
        "Vendor",
        data["sub_vendor_breakdown"],
        "manufacturer",
    )

    notes = [
        "Definitions:",
        *(
            [
                f"Filtered to sub-distributor: {meta['sub_distributor_name']}. "
                "Device counts, sent/in-hand metrics and breakdowns include only this sub-distributor; "
                "Free PDIC Stock is not applicable and shown as zero."
            ]
            if meta.get("sub_distributor_name")
            else []
        ),
        "Total Devices: every device created within the selected date range, regardless of status.",
        "Free PDIC Stock: available devices with no holder, created in range, excluding devices locked in pending-receipt or disputed distributions.",
        "Sent to Sub-Distributors: devices in approved or pending-receipt distributions to active sub-distributors (any sender), dated within the selected range.",
        "In Hand: devices currently held by an active sub-distributor, created within the selected range.",
        "Device Type / Vendor Summary: Available (free PDIC stock) plus Sent quantities for the selected range.",
        "Device metrics use devices.created_at. Sent metrics use date_of_distribution (fallback created_at).",
    ]
    for note in notes:
        _write_note(ws, row, note, last_col)
        row += 1

    _set_widths(ws, [36, 14, 14, 14, 14, 14, 14])
    ws.freeze_panes = "A2"
    if last_data_row >= first_data_row:
        ws.auto_filter.ref = f"A{table_header_row}:G{last_data_row}"


def _build_breakdown_sheet(workbook: Workbook, data: Dict[str, Any], meta: Dict[str, str]) -> None:
    ws = workbook.create_sheet("Breakdown")
    last_col = 7

    _style_title(ws, "Sub-Distributor Device Report - Breakdown", last_col)
    row = 2
    _write_meta(ws, row, "Generated at", meta["generated_at"])
    row += 1
    _write_meta(ws, row, "Generated by", meta["generated_by"])
    row += 1
    _write_meta(ws, row, "Date range", meta["range_label"])
    row += 1
    _write_meta(ws, row, "Sub-Distributor", meta["sub_distributor_label"])
    row += 2

    _section_header(ws, row, "Global Device Type & Vendor Breakdown", last_col)
    row += 1
    _table_header(ws, row, ["Device Type", "Vendor", "In PDIC", "Sent Total", "Confirmed", "Awaiting"])
    row += 1

    current_type: Optional[str] = None
    type_totals = {"in_pdic": 0, "sent_total": 0, "sent_confirmed": 0, "sent_awaiting": 0}

    def flush_type() -> None:
        nonlocal row, current_type, type_totals
        if current_type is None:
            return
        _write_row(
            ws,
            row,
            [
                f"Total - {current_type}",
                "",
                type_totals["in_pdic"],
                type_totals["sent_total"],
                type_totals["sent_confirmed"],
                type_totals["sent_awaiting"],
            ],
            bold=True,
            fill=TOTAL_FILL,
        )
        row += 1

    global_rows = data["global_breakdown"]
    if not global_rows:
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=6)
        cell = ws.cell(row=row, column=1, value="No devices match the selected range.")
        cell.font = Font(italic=True, color="595959")
        row += 1
    for item in global_rows:
        if item["device_type"] != current_type:
            flush_type()
            current_type = item["device_type"]
            type_totals = {"in_pdic": 0, "sent_total": 0, "sent_confirmed": 0, "sent_awaiting": 0}
        _write_row(
            ws,
            row,
            [
                item["device_type"],
                item["manufacturer"],
                item["in_pdic"],
                item["sent_total"],
                item["sent_confirmed"],
                item["sent_awaiting"],
            ],
        )
        type_totals["in_pdic"] += item["in_pdic"]
        type_totals["sent_total"] += item["sent_total"]
        type_totals["sent_confirmed"] += item["sent_confirmed"]
        type_totals["sent_awaiting"] += item["sent_awaiting"]
        row += 1
    flush_type()

    _write_row(
        ws,
        row,
        [
            "GRAND TOTAL",
            "",
            sum(item["in_pdic"] for item in global_rows),
            sum(item["sent_total"] for item in global_rows),
            sum(item["sent_confirmed"] for item in global_rows),
            sum(item["sent_awaiting"] for item in global_rows),
        ],
        bold=True,
        fill=TOTAL_FILL,
    )
    row += 2

    _section_header(ws, row, "Per-Sub-Distributor Device Type & Vendor Breakdown", last_col)
    row += 1
    _table_header(
        ws,
        row,
        ["Sub-Distributor", "Device Type", "Vendor", "Sent Total", "Confirmed", "Awaiting", "In Hand"],
    )
    section_header_row = row
    row += 1

    current_holder: Optional[int] = None
    holder_name = ""
    holder_totals = {"sent_total": 0, "sent_confirmed": 0, "sent_awaiting": 0, "in_hand": 0}

    def flush_holder() -> None:
        nonlocal row, current_holder, holder_totals
        if current_holder is None:
            return
        _write_row(
            ws,
            row,
            [
                f"Total - {holder_name}",
                "",
                "",
                holder_totals["sent_total"],
                holder_totals["sent_confirmed"],
                holder_totals["sent_awaiting"],
                holder_totals["in_hand"],
            ],
            bold=True,
            fill=TOTAL_FILL,
        )
        row += 1

    sub_rows = data["sub_distributor_breakdown"]
    if not sub_rows:
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=7)
        cell = ws.cell(row=row, column=1, value="No sub-distributor device activity for the selected range.")
        cell.font = Font(italic=True, color="595959")
        row += 1
    for item in sub_rows:
        if item["holder_id"] != current_holder:
            flush_holder()
            current_holder = item["holder_id"]
            holder_name = item["holder_name"]
            holder_totals = {"sent_total": 0, "sent_confirmed": 0, "sent_awaiting": 0, "in_hand": 0}
        _write_row(
            ws,
            row,
            [
                item["holder_name"],
                item["device_type"],
                item["manufacturer"],
                item["sent_total"],
                item["sent_confirmed"],
                item["sent_awaiting"],
                item["in_hand"],
            ],
        )
        holder_totals["sent_total"] += item["sent_total"]
        holder_totals["sent_confirmed"] += item["sent_confirmed"]
        holder_totals["sent_awaiting"] += item["sent_awaiting"]
        holder_totals["in_hand"] += item["in_hand"]
        row += 1
    flush_holder()

    _write_row(
        ws,
        row,
        [
            "GRAND TOTAL",
            "",
            "",
            sum(item["sent_total"] for item in sub_rows),
            sum(item["sent_confirmed"] for item in sub_rows),
            sum(item["sent_awaiting"] for item in sub_rows),
            sum(item["in_hand"] for item in sub_rows),
        ],
        bold=True,
        fill=TOTAL_FILL,
    )
    last_data_row = row
    row += 2

    _write_note(
        ws,
        row,
        "Breakdown rows are shown only where Sent or In Hand is greater than zero. "
        "Sub-distributors with no activity are still listed in the Summary sheet.",
        last_col,
    )

    _set_widths(ws, [34, 20, 22, 14, 14, 14, 14])
    ws.freeze_panes = "A2"
    if last_data_row >= section_header_row:
        ws.auto_filter.ref = f"A{section_header_row}:G{last_data_row}"


def build_distribution_report_workbook(data: Dict[str, Any], generated_by: str = "") -> Tuple[bytes, str]:
    """Build the workbook and return ``(content, filename)``."""
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    filter_meta = data.get("filter") or {}
    sub_distributor_name = filter_meta.get("sub_distributor_name")
    meta = {
        "generated_at": generated_at,
        "generated_by": str(generated_by or "Unknown"),
        "range_label": data["range"]["label"],
        "sub_distributor_name": sub_distributor_name,
        "sub_distributor_label": sub_distributor_name or "All Sub-Distributors",
    }

    workbook = Workbook()
    _build_summary_sheet(workbook, data, meta)
    _build_breakdown_sheet(workbook, data, meta)

    payload = io.BytesIO()
    workbook.save(payload)
    payload.seek(0)

    start = data["range"].get("start_date")
    end = data["range"].get("end_date")
    if start or end:
        range_part = f"{_filename_part(str(start)[:10]) if start else 'start'}_{_filename_part(str(end)[:10]) if end else 'end'}"
    else:
        range_part = "all-time"
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"sub-distributor-device-report_{range_part}_{timestamp}.xlsx"
    return payload.getvalue(), filename


async def get_distribution_report_export(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    generated_by: str = "",
    sub_distributor_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Build the Excel export payload used by the reports route."""
    data = await get_distribution_report_data(
        start_date, end_date, sub_distributor_id=sub_distributor_id
    )
    content, filename = build_distribution_report_workbook(data, generated_by)
    return {
        "content": content,
        "filename": filename,
        "media_type": MEDIA_TYPE,
    }
