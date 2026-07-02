from __future__ import annotations

import sqlite3
from datetime import datetime
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.table import Table, TableStyleInfo


def safe_project_name(project: str) -> str:
    return "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in project)


def excel_export_name(project: str) -> str:
    return f"{safe_project_name(project)}_job_config_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"


def export_project_excel(conn: sqlite3.Connection, project: str) -> bytes:
    metadata_rows = conn.execute(
        """
        select project, job_nm, job_type, comment1, comment2, comment3
        from job_metadata
        where project = ?
        order by job_nm
        """,
        (project,),
    ).fetchall()
    seq_rows = conn.execute(
        """
        select project, job_nm, pre_job
        from job_seq
        where project = ?
        order by job_nm, pre_job
        """,
        (project,),
    ).fetchall()

    wb = Workbook()
    ws_meta = wb.active
    ws_meta.title = "job_metadata"
    ws_seq = wb.create_sheet("job_seq")

    write_sheet(
        ws_meta,
        ["project", "job_nm", "job_type", "comment1", "comment2", "comment3"],
        [list(row) for row in metadata_rows],
        "job_metadata_table",
    )
    write_sheet(
        ws_seq,
        ["project", "job_nm", "pre_job"],
        [list(row) for row in seq_rows],
        "job_seq_table",
    )

    output = BytesIO()
    wb.save(output)
    return output.getvalue()


def write_sheet(ws, headers: list[str], rows: list[list], table_name: str) -> None:
    ws.append(headers)
    for row in rows:
        ws.append(row)

    header_fill = PatternFill("solid", fgColor="DCEBFA")
    header_font = Font(name="Microsoft YaHei", bold=True, color="202938")
    body_font = Font(name="Microsoft YaHei", color="202938")
    border = Border(
        left=Side(style="thin", color="D8DEE8"),
        right=Side(style="thin", color="D8DEE8"),
        top=Side(style="thin", color="D8DEE8"),
        bottom=Side(style="thin", color="D8DEE8"),
    )

    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = border

    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.font = body_font
            cell.alignment = Alignment(vertical="center")
            cell.border = border

    widths = {
        "project": 22,
        "job_nm": 34,
        "pre_job": 34,
        "job_type": 12,
        "comment1": 26,
        "comment2": 26,
        "comment3": 26,
    }
    for idx, header in enumerate(headers, start=1):
        ws.column_dimensions[ws.cell(row=1, column=idx).column_letter].width = widths.get(header, 20)

    ws.freeze_panes = "A2"
    ws.sheet_view.showGridLines = False
    end_row = max(1, len(rows) + 1)
    end_col = ws.cell(row=1, column=len(headers)).column_letter
    table = Table(displayName=table_name, ref=f"A1:{end_col}{end_row}")
    table.tableStyleInfo = TableStyleInfo(
        name="TableStyleMedium2",
        showFirstColumn=False,
        showLastColumn=False,
        showRowStripes=True,
        showColumnStripes=False,
    )
    ws.add_table(table)
