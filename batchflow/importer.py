from __future__ import annotations

import csv
import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

from .db import connect
from .graph import (
    GraphValidationError,
    add_issue,
    analyze_redundant_edges,
    recompute_layout,
    sync_type_colors,
    validate_project,
)


@dataclass(frozen=True)
class ImportResult:
    project_id: int
    project_name: str
    job_count: int
    edge_count: int
    warnings: list[dict]


class ImportFormatError(ValueError):
    def __init__(self, errors: list[dict]) -> None:
        super().__init__("导入失败，文件格式不符合要求")
        self.errors = errors


def stable_job_type(job_nm: str) -> str:
    digest = hashlib.sha1(job_nm.encode("utf-8")).hexdigest()
    return str(int(digest[:8], 16) % 5 + 1)


def normalize_header(value: Any) -> str:
    return str(value or "").strip().lower()


def sheet_rows(workbook_path: Path, sheet_name: str) -> tuple[list[str], list[dict]]:
    wb = load_workbook(workbook_path, read_only=True, data_only=True)
    try:
        if sheet_name not in wb.sheetnames:
            raise ImportFormatError(
                [{"issue_type": "missing_sheet", "message": f"缺少 Sheet：{sheet_name}"}]
            )
        ws = wb[sheet_name]
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            return [], []
        headers = [str(v or "").strip() for v in rows[0]]
        result: list[dict] = []
        for row_index, values in enumerate(rows[1:], start=2):
            row = {headers[i]: values[i] if i < len(values) else "" for i in range(len(headers))}
            row["_row"] = row_index
            if any(str(v or "").strip() for key, v in row.items() if key != "_row"):
                result.append(row)
        return headers, result
    finally:
        wb.close()


def require_columns(sheet_name: str, headers: list[str], required: set[str]) -> list[dict]:
    normalized = {normalize_header(header) for header in headers}
    missing = sorted(required - normalized)
    return [
        {
            "issue_type": "missing_column",
            "message": f"{sheet_name} 缺少字段：{column}",
            "sheet": sheet_name,
            "column": column,
        }
        for column in missing
    ]


def value(row: dict, key: str) -> str:
    for actual_key in row:
        if normalize_header(actual_key) == key:
            return str(row.get(actual_key) or "").strip()
    return ""


def read_excel_config(path: Path) -> tuple[list[dict], list[dict], list[dict]]:
    metadata_headers, metadata_rows = sheet_rows(path, "job_metadata")
    seq_headers, seq_rows = sheet_rows(path, "job_seq")

    errors: list[dict] = []
    warnings: list[dict] = []
    errors.extend(
        require_columns(
            "job_metadata",
            metadata_headers,
            {"job_nm", "job_type", "comment1", "comment2", "comment3"},
        )
    )
    errors.extend(require_columns("job_seq", seq_headers, {"job_nm", "pre_job"}))
    if errors:
        raise ImportFormatError(errors)

    metadata: list[dict] = []
    seen_jobs: set[str] = set()
    duplicate_jobs = 0
    for row in metadata_rows:
        job_nm = value(row, "job_nm")
        if not job_nm:
            errors.append(
                {
                    "issue_type": "empty_job_nm",
                    "message": f"job_metadata 第 {row['_row']} 行任务名为空",
                    "sheet": "job_metadata",
                    "row": row["_row"],
                }
            )
            continue
        if job_nm in seen_jobs:
            duplicate_jobs += 1
            continue
        seen_jobs.add(job_nm)
        metadata.append(
            {
                "job_nm": job_nm,
                "job_type": value(row, "job_type"),
                "comment1": value(row, "comment1"),
                "comment2": value(row, "comment2"),
                "comment3": value(row, "comment3"),
            }
        )

    edges: list[dict] = []
    seen_edges: set[tuple[str, str]] = set()
    duplicate_edges = 0
    for row in seq_rows:
        job_nm = value(row, "job_nm")
        pre_job = value(row, "pre_job")
        if not job_nm or not pre_job:
            errors.append(
                {
                    "issue_type": "empty_dependency",
                    "message": f"job_seq 第 {row['_row']} 行当前任务或前置任务为空",
                    "sheet": "job_seq",
                    "row": row["_row"],
                }
            )
            continue
        edge_key = (job_nm, pre_job)
        if edge_key in seen_edges:
            duplicate_edges += 1
            continue
        seen_edges.add(edge_key)
        edges.append({"job_nm": job_nm, "pre_job": pre_job})

    if duplicate_jobs:
        warnings.append(
            {
                "issue_type": "duplicate_job",
                "message": f"发现 {duplicate_jobs} 条重复任务，已保留第一次出现的配置",
                "count": duplicate_jobs,
            }
        )
    if duplicate_edges:
        warnings.append(
            {
                "issue_type": "duplicate_edge",
                "message": f"发现 {duplicate_edges} 条重复关系，已自动去重",
                "count": duplicate_edges,
            }
        )

    if errors:
        raise ImportFormatError(errors)
    return metadata, edges, warnings


def read_csv_edges(path: Path, project_name: str) -> tuple[list[dict], list[dict]]:
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        headers = {normalize_header(h): h for h in (reader.fieldnames or [])}
        if {"source", "target"}.issubset(headers):
            source_col = headers["source"]
            target_col = headers["target"]
        elif {"pre_job", "job_nm"}.issubset(headers):
            source_col = headers["pre_job"]
            target_col = headers["job_nm"]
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
            edges.append({"job_nm": target, "pre_job": source})

    metadata = [
        {
            "job_nm": job,
            "job_type": stable_job_type(job),
            "comment1": "",
            "comment2": "",
            "comment3": "",
        }
        for job in sorted(jobs)
    ]
    return metadata, edges


def import_excel_to_project(file_path: str | Path, project_id: int, db_path: str | Path) -> ImportResult:
    path = Path(file_path)
    metadata, edges, warnings = read_excel_config(path)
    conn = connect(db_path)
    try:
        with conn:
            project = conn.execute("select id, name from project where id = ?", (project_id,)).fetchone()
            if project is None:
                raise ValueError("项目不存在")

            conn.execute("delete from job_metadata where project_id = ?", (project_id,))
            conn.execute("delete from job_seq where project_id = ?", (project_id,))
            conn.execute("delete from job_seq_analysis where project_id = ?", (project_id,))
            conn.execute("delete from validation_issue where project_id = ?", (project_id,))

            for row in metadata:
                conn.execute(
                    """
                    insert into job_metadata
                        (project_id, job_nm, job_type, comment1, comment2, comment3)
                    values (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        project_id,
                        row["job_nm"],
                        row["job_type"],
                        row["comment1"],
                        row["comment2"],
                        row["comment3"],
                    ),
                )
            for row in edges:
                conn.execute(
                    """
                    insert into job_seq (project_id, job_nm, pre_job)
                    values (?, ?, ?)
                    """,
                    (project_id, row["job_nm"], row["pre_job"]),
                )

            errors = validate_project(conn, project_id)
            if errors:
                raise GraphValidationError(errors)
            redundant_warnings = analyze_redundant_edges(conn, project_id)
            if redundant_warnings:
                warnings.append(
                    {
                        "issue_type": "redundant_dependency",
                        "message": f"发现 {len(redundant_warnings)} 条冗余依赖，默认已在流程图中隐藏",
                        "count": len(redundant_warnings),
                    }
                )
            for warning in warnings:
                if warning["issue_type"] != "redundant_dependency":
                    add_issue(
                        conn,
                        project_id,
                        warning["issue_type"],
                        "warning",
                        warning.get("job_nm", ""),
                        warning.get("pre_job", ""),
                        warning["message"],
                    )
            sync_type_colors(conn, project_id)
            recompute_layout(conn, project_id, clear_pinned=False)
            conn.execute(
                """
                delete from job_layout
                where project_id = ?
                  and job_nm not in (
                      select job_nm from job_metadata where project_id = ?
                  )
                """,
                (project_id, project_id),
            )
            conn.execute(
                """
                insert into import_history
                    (project_id, file_path, job_count, edge_count, warning_count, status)
                values (?, ?, ?, ?, ?, ?)
                """,
                (project_id, str(path), len(metadata), len(edges), len(warnings), "success"),
            )
    finally:
        conn.close()

    return ImportResult(
        project_id=project_id,
        project_name=project["name"],
        job_count=len(metadata),
        edge_count=len(edges),
        warnings=warnings,
    )


def import_file(file_path: str | Path, project_name: str, db_path: str | Path) -> ImportResult:
    path = Path(file_path)
    conn = connect(db_path)
    try:
        with conn:
            conn.execute("insert or ignore into project (name) values (?)", (project_name,))
            project_id = conn.execute("select id from project where name = ?", (project_name,)).fetchone()["id"]
    finally:
        conn.close()

    if path.suffix.lower() in {".xlsx", ".xlsm"}:
        return import_excel_to_project(path, project_id, db_path)
    if path.suffix.lower() == ".csv":
        metadata, edges = read_csv_edges(path, project_name)
        return import_generated_to_project(path, project_id, db_path, metadata, edges)
    raise ValueError("Only .csv, .xlsx, and .xlsm files are supported.")


def import_generated_to_project(
    path: Path,
    project_id: int,
    db_path: str | Path,
    metadata: list[dict],
    edges: list[dict],
) -> ImportResult:
    conn = connect(db_path)
    warnings: list[dict] = []
    try:
        with conn:
            project = conn.execute("select id, name from project where id = ?", (project_id,)).fetchone()
            conn.execute("delete from job_metadata where project_id = ?", (project_id,))
            conn.execute("delete from job_seq where project_id = ?", (project_id,))
            conn.execute("delete from job_seq_analysis where project_id = ?", (project_id,))
            conn.execute("delete from validation_issue where project_id = ?", (project_id,))
            for row in metadata:
                conn.execute(
                    """
                    insert into job_metadata
                        (project_id, job_nm, job_type, comment1, comment2, comment3)
                    values (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        project_id,
                        row["job_nm"],
                        row["job_type"],
                        row["comment1"],
                        row["comment2"],
                        row["comment3"],
                    ),
                )
            for row in edges:
                conn.execute(
                    "insert or ignore into job_seq (project_id, job_nm, pre_job) values (?, ?, ?)",
                    (project_id, row["job_nm"], row["pre_job"]),
                )
            errors = validate_project(conn, project_id)
            if errors:
                raise GraphValidationError(errors)
            redundant_warnings = analyze_redundant_edges(conn, project_id)
            if redundant_warnings:
                warnings.append(
                    {
                        "issue_type": "redundant_dependency",
                        "message": f"发现 {len(redundant_warnings)} 条冗余依赖，默认已在流程图中隐藏",
                        "count": len(redundant_warnings),
                    }
                )
            sync_type_colors(conn, project_id)
            recompute_layout(conn, project_id, clear_pinned=False)
    finally:
        conn.close()
    return ImportResult(project_id, project["name"], len(metadata), len(edges), warnings)
