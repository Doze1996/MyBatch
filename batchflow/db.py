from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Iterable


SCHEMA = """
pragma foreign_keys = on;

create table if not exists project (
    id integer primary key autoincrement,
    name text not null unique,
    created_at text not null default current_timestamp,
    updated_at text not null default current_timestamp
);

create table if not exists job_metadata (
    project_id integer not null references project(id) on delete cascade,
    job_nm text not null,
    job_type text not null default '',
    comment1 text not null default '',
    comment2 text not null default '',
    comment3 text not null default '',
    primary key (project_id, job_nm)
);

create table if not exists job_seq (
    project_id integer not null references project(id) on delete cascade,
    job_nm text not null,
    pre_job text not null,
    primary key (project_id, job_nm, pre_job)
);

create table if not exists job_seq_analysis (
    project_id integer not null references project(id) on delete cascade,
    job_nm text not null,
    pre_job text not null,
    is_redundant integer not null default 0,
    reason text not null default '',
    updated_at text not null default current_timestamp,
    primary key (project_id, job_nm, pre_job)
);

create table if not exists job_layout (
    project_id integer not null references project(id) on delete cascade,
    job_nm text not null,
    x real not null,
    y real not null,
    pinned integer not null default 0,
    updated_at text not null default current_timestamp,
    primary key (project_id, job_nm)
);

create table if not exists job_type_color (
    project_id integer not null references project(id) on delete cascade,
    job_type text not null,
    color text not null,
    type_comment text not null default '',
    visible integer not null default 1,
    updated_at text not null default current_timestamp,
    primary key (project_id, job_type)
);

create table if not exists validation_issue (
    id integer primary key autoincrement,
    project_id integer not null references project(id) on delete cascade,
    issue_type text not null,
    severity text not null default 'error',
    job_nm text not null default '',
    pre_job text not null default '',
    message text not null
);

create table if not exists import_history (
    id integer primary key autoincrement,
    project_id integer references project(id) on delete set null,
    file_path text not null,
    imported_at text not null default current_timestamp,
    job_count integer not null,
    edge_count integer not null,
    warning_count integer not null default 0,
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
    conn.execute("pragma foreign_keys = on")
    migrate_legacy_schema(conn)
    conn.executescript(SCHEMA)
    migrate_current_schema(conn)
    ensure_default_project(conn)
    return conn


def migrate_legacy_schema(conn: sqlite3.Connection) -> None:
    if not table_exists(conn, "job_metadata"):
        return
    columns = table_columns(conn, "job_metadata")
    if "project_id" in columns or "project" not in columns:
        return

    with conn:
        conn.execute("alter table job_metadata rename to job_metadata_legacy")
        if table_exists(conn, "job_seq"):
            conn.execute("alter table job_seq rename to job_seq_legacy")
        if table_exists(conn, "job_layout"):
            conn.execute("alter table job_layout rename to job_layout_legacy")
        if table_exists(conn, "validation_issue"):
            conn.execute("alter table validation_issue rename to validation_issue_legacy")
        if table_exists(conn, "import_history"):
            conn.execute("alter table import_history rename to import_history_legacy")

        conn.executescript(SCHEMA)

        project_names = {
            row["project"]
            for row in conn.execute("select distinct project from job_metadata_legacy")
            if row["project"]
        }
        if table_exists(conn, "job_seq_legacy"):
            project_names.update(
                row["project"]
                for row in conn.execute("select distinct project from job_seq_legacy")
                if row["project"]
            )
        for name in sorted(project_names or {"test"}):
            conn.execute("insert or ignore into project (name) values (?)", (name,))

        conn.execute(
            """
            insert or ignore into job_metadata
                (project_id, job_nm, job_type, comment1, comment2, comment3)
            select p.id, m.job_nm, cast(m.job_type as text), m.comment1, m.comment2, m.comment3
            from job_metadata_legacy m
            join project p on p.name = m.project
            """
        )
        if table_exists(conn, "job_seq_legacy"):
            conn.execute(
                """
                insert or ignore into job_seq (project_id, job_nm, pre_job)
                select p.id, s.job_nm, s.pre_job
                from job_seq_legacy s
                join project p on p.name = s.project
                """
            )
        if table_exists(conn, "job_layout_legacy"):
            conn.execute(
                """
                insert or ignore into job_layout (project_id, job_nm, x, y, pinned, updated_at)
                select p.id, l.job_nm, l.x, l.y, l.pinned, l.updated_at
                from job_layout_legacy l
                join project p on p.name = l.project
                """
            )


def table_exists(conn: sqlite3.Connection, name: str) -> bool:
    return (
        conn.execute("select 1 from sqlite_master where type = 'table' and name = ?", (name,)).fetchone()
        is not None
    )


def table_columns(conn: sqlite3.Connection, name: str) -> set[str]:
    return {row["name"] for row in conn.execute(f"pragma table_info({name})")}


def migrate_current_schema(conn: sqlite3.Connection) -> None:
    columns = table_columns(conn, "job_type_color") if table_exists(conn, "job_type_color") else set()
    with conn:
        if "type_comment" not in columns:
            conn.execute("alter table job_type_color add column type_comment text not null default ''")
        if "visible" not in columns:
            conn.execute("alter table job_type_color add column visible integer not null default 1")


def ensure_default_project(conn: sqlite3.Connection) -> None:
    with conn:
        count = conn.execute("select count(*) as count from project").fetchone()["count"]
        if count == 0:
            conn.execute("insert into project (name) values (?)", ("test",))


def get_project(conn: sqlite3.Connection, project_id: int) -> sqlite3.Row:
    row = conn.execute("select id, name from project where id = ?", (project_id,)).fetchone()
    if row is None:
        raise ValueError("项目不存在")
    return row


def rows_to_dicts(rows: Iterable[sqlite3.Row]) -> list[dict]:
    return [dict(row) for row in rows]
