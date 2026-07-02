from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Iterable


SCHEMA = """
pragma foreign_keys = on;

create table if not exists job_metadata (
    project text not null,
    job_nm text not null,
    job_type integer not null,
    comment1 text not null default '',
    comment2 text not null default '',
    comment3 text not null default '',
    primary key (project, job_nm)
);

create table if not exists job_seq (
    project text not null,
    job_nm text not null,
    pre_job text not null,
    primary key (project, job_nm, pre_job)
);

create table if not exists job_layout (
    project text not null,
    job_nm text not null,
    x real not null,
    y real not null,
    pinned integer not null default 0,
    updated_at text not null default current_timestamp,
    primary key (project, job_nm)
);

create table if not exists validation_issue (
    id integer primary key autoincrement,
    project text not null,
    issue_type text not null,
    job_nm text not null default '',
    pre_job text not null default '',
    message text not null
);

create table if not exists import_history (
    id integer primary key autoincrement,
    file_path text not null,
    imported_at text not null default current_timestamp,
    project_count integer not null,
    job_count integer not null,
    edge_count integer not null,
    status text not null
);

create table if not exists app_setting (
    key text primary key,
    value text not null
);
"""


def connect(db_path: str | Path) -> sqlite3.Connection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def rows_to_dicts(rows: Iterable[sqlite3.Row]) -> list[dict]:
    return [dict(row) for row in rows]
