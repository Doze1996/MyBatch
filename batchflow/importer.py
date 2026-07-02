from __future__ import annotations

import csv
import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

from .db import connect
from .graph import recompute_layout, validate_project


@dataclass(frozen=True)
class ImportResult:
    project: str
    project_count: int
    job_count: int
    edge_count: int


def stable_job_type(job_nm: str) -> int:
    digest = hashlib.sha1(job_nm.encode("utf-8")).hexdigest()
    return int(digest[:8], 16) % 5 + 1


def normalize_header(value: Any) -> str:
    return str(value or "").strip().lower()


def read_csv_edges(path: Path, project: str) -> tuple[list[dict], list[dict]]:
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        headers = {normalize_header(h): h for h in (reader.fieldnames or [])}
        if {"source", "target"}.issubset(headers):
            source_col = headers["source"]
            target_col = headers["target"]
        elif {"pre_job", "job_nm"}.issubset(headers):
            source_col = headers["pre_job"]
            target_col = headers["job_nm"]
        elif {"前置任务名", "任务名"}.issubset(headers):
            source_col = headers["前置任务名"]
            target_col = headers["任务名"]
        else:
            raise ValueError("CSV must contain Source/Target or job_nm/pre_job columns.")

        edges: list[dict] = []
        jobs: set[str] = set()
        for row in reader:
            source = str(row.get(source_col, "") or "").strip()
            target = str(row.get(target_col, "") or "").strip()
            if not source and not target:
                continue
            if source:
                jobs.add(source)
            if target:
                jobs.add(target)
            edges.append({"project": project, "job_nm": target, "pre_job": source})

    metadata = [
        {
            "project": project,
            "job_nm": job,
            "job_type": stable_job_type(job),
            "comment1": "",
            "comment2": "",
            "comment3": "",
        }
        for job in sorted(jobs)
    ]
    return metadata, edges


def sheet_rows(workbook_path: Path, sheet_name: str) -> list[dict]:
    wb = load_workbook(workbook_path, read_only=True, data_only=True)
    if sheet_name not in wb.sheetnames:
        raise ValueError(f"Excel sheet not found: {sheet_name}")
    ws = wb[sheet_name]
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return []
    headers = [str(v or "").strip() for v in rows[0]]
    result: list[dict] = []
    for values in rows[1:]:
        row = {headers[i]: values[i] if i < len(values) else "" for i in range(len(headers))}
        if any(str(v or "").strip() for v in row.values()):
            result.append(row)
    wb.close()
    return result


def read_excel(path: Path, fallback_project: str) -> tuple[list[dict], list[dict]]:
    metadata_rows = sheet_rows(path, "job_metadata")
    seq_rows = sheet_rows(path, "job_seq")

    metadata: list[dict] = []
    for row in metadata_rows:
        project = str(row.get("project") or fallback_project).strip()
        job_nm = str(row.get("job_nm") or "").strip()
        if not job_nm:
            continue
        raw_type = row.get("job_type")
        try:
            job_type = int(raw_type)
        except (TypeError, ValueError):
            job_type = stable_job_type(job_nm)
        metadata.append(
            {
                "project": project,
                "job_nm": job_nm,
                "job_type": job_type,
                "comment1": str(row.get("comment1") or "").strip(),
                "comment2": str(row.get("comment2") or "").strip(),
                "comment3": str(row.get("comment3") or "").strip(),
            }
        )

    edges: list[dict] = []
    for row in seq_rows:
        project = str(row.get("project") or fallback_project).strip()
        job_nm = str(row.get("job_nm") or "").strip()
        pre_job = str(row.get("pre_job") or "").strip()
        if not job_nm and not pre_job:
            continue
        edges.append({"project": project, "job_nm": job_nm, "pre_job": pre_job})

    return metadata, edges


def import_file(file_path: str | Path, project: str, db_path: str | Path) -> ImportResult:
    path = Path(file_path)
    ext = path.suffix.lower()
    if ext == ".csv":
        metadata, edges = read_csv_edges(path, project)
    elif ext in {".xlsx", ".xlsm"}:
        metadata, edges = read_excel(path, project)
    else:
        raise ValueError("Only .csv, .xlsx, and .xlsm files are supported.")

    projects = sorted({row["project"] for row in metadata} | {row["project"] for row in edges})
    conn = connect(db_path)
    try:
        with conn:
            for item in projects:
                conn.execute("delete from job_metadata where project = ?", (item,))
                conn.execute("delete from job_seq where project = ?", (item,))
                conn.execute("delete from validation_issue where project = ?", (item,))

            conn.executemany(
                """
                insert or replace into job_metadata
                    (project, job_nm, job_type, comment1, comment2, comment3)
                values
                    (:project, :job_nm, :job_type, :comment1, :comment2, :comment3)
                """,
                metadata,
            )
            conn.executemany(
                """
                insert or ignore into job_seq (project, job_nm, pre_job)
                values (:project, :job_nm, :pre_job)
                """,
                edges,
            )

            for item in projects:
                conn.execute(
                    """
                    delete from job_layout
                    where project = ?
                      and job_nm not in (
                          select job_nm from job_metadata where project = ?
                      )
                    """,
                    (item, item),
                )
                validate_project(conn, item)
                recompute_layout(conn, item, clear_pinned=False)

            conn.execute(
                """
                insert into import_history
                    (file_path, project_count, job_count, edge_count, status)
                values (?, ?, ?, ?, ?)
                """,
                (str(path), len(projects), len(metadata), len(edges), "success"),
            )
    finally:
        conn.close()

    selected_project = project
    if len(projects) == 1:
        selected_project = projects[0]
    elif project not in projects and projects:
        selected_project = projects[0]

    return ImportResult(
        project=selected_project,
        project_count=len(projects),
        job_count=len(metadata),
        edge_count=len(edges),
    )
