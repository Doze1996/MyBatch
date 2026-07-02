from __future__ import annotations

import html
import math
import sqlite3
from collections import defaultdict, deque
from datetime import datetime

from .config import ACTIVE_BORDER_COLOR, DEFAULT_NODE_COLOR, NODE_BORDER_COLOR, TYPE_COLORS
from .db import rows_to_dicts

NODE_WIDTH = 230
NODE_HEIGHT = 96
X_GAP = 350
Y_GAP = 132
MARGIN_X = 80
MARGIN_Y = 80
EDGE_COLORS = [
    "#6F8FBF",
    "#7FA58A",
    "#B39A57",
    "#9A86B8",
    "#BE7F82",
    "#6FA6A3",
    "#A9896F",
    "#8793A8",
]


def load_edges(conn: sqlite3.Connection, project: str) -> list[dict]:
    return rows_to_dicts(
        conn.execute(
            """
            select project, job_nm, pre_job
            from job_seq
            where project = ?
              and job_nm <> ''
              and pre_job <> ''
            order by pre_job, job_nm
            """,
            (project,),
        )
    )


def load_nodes(conn: sqlite3.Connection, project: str) -> list[dict]:
    return rows_to_dicts(
        conn.execute(
            """
            select m.project, m.job_nm, m.job_type, m.comment1, m.comment2, m.comment3,
                   l.x, l.y, coalesce(l.pinned, 0) as pinned
            from job_metadata m
            left join job_layout l
              on l.project = m.project
             and l.job_nm = m.job_nm
            where m.project = ?
            order by m.job_nm
            """,
            (project,),
        )
    )


def topological_layers(nodes: list[str], edges: list[dict]) -> dict[str, int]:
    parents: dict[str, set[str]] = {node: set() for node in nodes}
    children: dict[str, set[str]] = {node: set() for node in nodes}
    indegree = {node: 0 for node in nodes}

    for edge in edges:
        source = edge["pre_job"]
        target = edge["job_nm"]
        if source not in parents or target not in parents or target in children[source]:
            continue
        children[source].add(target)
        parents[target].add(source)
        indegree[target] += 1

    queue = deque(sorted([node for node, degree in indegree.items() if degree == 0]))
    layer = {node: 0 for node in nodes}
    seen = 0
    while queue:
        node = queue.popleft()
        seen += 1
        for child in sorted(children[node]):
            layer[child] = max(layer[child], layer[node] + 1)
            indegree[child] -= 1
            if indegree[child] == 0:
                queue.append(child)

    if seen != len(nodes):
        return {node: 0 for node in nodes}
    return layer


def ordered_layers(nodes: list[str], edges: list[dict]) -> dict[str, tuple[float, float]]:
    layer_by_node = topological_layers(nodes, edges)
    groups: dict[int, list[str]] = defaultdict(list)
    for node in nodes:
        groups[layer_by_node[node]].append(node)

    order: dict[str, float] = {}
    for layer in sorted(groups):
        for index, node in enumerate(sorted(groups[layer])):
            order[node] = float(index)

    parents: dict[str, set[str]] = defaultdict(set)
    children: dict[str, set[str]] = defaultdict(set)
    for edge in edges:
        source = edge["pre_job"]
        target = edge["job_nm"]
        if source in layer_by_node and target in layer_by_node:
            parents[target].add(source)
            children[source].add(target)

    def barycenter(neighbors: set[str], fallback: float) -> float:
        values = [order[n] for n in neighbors if n in order]
        if not values:
            return fallback
        return sum(values) / len(values)

    for _ in range(8):
        for layer in sorted(groups):
            groups[layer].sort(key=lambda n: (barycenter(parents[n], order[n]), n))
            for index, node in enumerate(groups[layer]):
                order[node] = float(index)
        for layer in sorted(groups, reverse=True):
            groups[layer].sort(key=lambda n: (barycenter(children[n], order[n]), n))
            for index, node in enumerate(groups[layer]):
                order[node] = float(index)

    positions: dict[str, tuple[float, float]] = {}
    for layer in sorted(groups):
        for index, node in enumerate(groups[layer]):
            positions[node] = (MARGIN_X + layer * X_GAP, MARGIN_Y + index * Y_GAP)
    return positions


def recompute_layout(conn: sqlite3.Connection, project: str, clear_pinned: bool) -> None:
    nodes = [row["job_nm"] for row in load_nodes(conn, project)]
    edges = load_edges(conn, project)
    positions = ordered_layers(nodes, edges)

    pinned = set()
    if not clear_pinned:
        pinned = {
            row["job_nm"]
            for row in conn.execute(
                "select job_nm from job_layout where project = ? and pinned = 1",
                (project,),
            )
        }

    if clear_pinned:
        conn.execute("delete from job_layout where project = ?", (project,))

    for job_nm, (x, y) in positions.items():
        if job_nm in pinned:
            continue
        conn.execute(
            """
            insert into job_layout (project, job_nm, x, y, pinned, updated_at)
            values (?, ?, ?, ?, 0, current_timestamp)
            on conflict(project, job_nm) do update set
                x = excluded.x,
                y = excluded.y,
                updated_at = current_timestamp
            where job_layout.pinned = 0
            """,
            (project, job_nm, x, y),
        )


def validate_project(conn: sqlite3.Connection, project: str) -> None:
    conn.execute("delete from validation_issue where project = ?", (project,))

    jobs = {
        row["job_nm"]
        for row in conn.execute("select job_nm from job_metadata where project = ?", (project,))
    }
    edges = load_edges(conn, project)

    for edge in edges:
        job_nm = edge["job_nm"]
        pre_job = edge["pre_job"]
        if job_nm == pre_job:
            add_issue(conn, project, "self_dependency", job_nm, pre_job, "任务不能依赖自身")
        if job_nm not in jobs:
            add_issue(conn, project, "missing_metadata", job_nm, pre_job, "当前任务缺少配置")
        if pre_job not in jobs:
            add_issue(conn, project, "missing_metadata", job_nm, pre_job, "前置任务缺少配置")

    for row in conn.execute(
        "select job_nm, job_type from job_metadata where project = ?",
        (project,),
    ):
        if int(row["job_type"]) not in TYPE_COLORS:
            add_issue(conn, project, "invalid_job_type", row["job_nm"], "", "任务类型应为 1-5")

    cycle_nodes = find_cycle_nodes(jobs, edges)
    for node in sorted(cycle_nodes):
        add_issue(conn, project, "cycle", node, "", "任务依赖存在循环")


def add_issue(
    conn: sqlite3.Connection,
    project: str,
    issue_type: str,
    job_nm: str,
    pre_job: str,
    message: str,
) -> None:
    conn.execute(
        """
        insert into validation_issue (project, issue_type, job_nm, pre_job, message)
        values (?, ?, ?, ?, ?)
        """,
        (project, issue_type, job_nm, pre_job, message),
    )


def find_cycle_nodes(nodes: set[str], edges: list[dict]) -> set[str]:
    children: dict[str, set[str]] = {node: set() for node in nodes}
    indegree = {node: 0 for node in nodes}
    for edge in edges:
        source = edge["pre_job"]
        target = edge["job_nm"]
        if source in nodes and target in nodes and target not in children[source]:
            children[source].add(target)
            indegree[target] += 1
    queue = deque([node for node, degree in indegree.items() if degree == 0])
    visited = set()
    while queue:
        node = queue.popleft()
        visited.add(node)
        for child in children[node]:
            indegree[child] -= 1
            if indegree[child] == 0:
                queue.append(child)
    return nodes - visited


def project_graph(conn: sqlite3.Connection, project: str) -> dict:
    nodes = load_nodes(conn, project)
    edges = load_edges(conn, project)
    issues = rows_to_dicts(
        conn.execute(
            """
            select issue_type, job_nm, pre_job, message
            from validation_issue
            where project = ?
            order by issue_type, job_nm, pre_job
            """,
            (project,),
        )
    )
    node_payload = []
    for node in nodes:
        job_type = int(node["job_type"])
        node_payload.append(
            {
                "id": node["job_nm"],
                "job_nm": node["job_nm"],
                "job_type": job_type,
                "comment1": node["comment1"],
                "comment2": node["comment2"],
                "comment3": node["comment3"],
                "x": float(node["x"] or 0),
                "y": float(node["y"] or 0),
                "pinned": bool(node["pinned"]),
                "color": TYPE_COLORS.get(job_type, DEFAULT_NODE_COLOR),
            }
        )

    return {
        "project": project,
        "nodes": node_payload,
        "edges": [
            {"source": edge["pre_job"], "target": edge["job_nm"]}
            for edge in edges
            if edge["pre_job"] and edge["job_nm"]
        ],
        "issues": issues,
        "stats": {
            "node_count": len(node_payload),
            "edge_count": len(edges),
            "issue_count": len(issues),
        },
    }


def save_position(conn: sqlite3.Connection, project: str, job_nm: str, x: float, y: float) -> None:
    conn.execute(
        """
        insert into job_layout (project, job_nm, x, y, pinned, updated_at)
        values (?, ?, ?, ?, 1, current_timestamp)
        on conflict(project, job_nm) do update set
            x = excluded.x,
            y = excluded.y,
            pinned = 1,
            updated_at = current_timestamp
        """,
        (project, job_nm, x, y),
    )


def export_svg(conn: sqlite3.Connection, project: str) -> str:
    graph = project_graph(conn, project)
    nodes = graph["nodes"]
    edges = graph["edges"]
    if not nodes:
        width = 800
        height = 500
    else:
        width = math.ceil(max(node["x"] for node in nodes) + NODE_WIDTH + MARGIN_X)
        height = math.ceil(max(node["y"] for node in nodes) + NODE_HEIGHT + MARGIN_Y)

    node_by_id = {node["id"]: node for node in nodes}
    svg_parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        "<defs>",
        '<marker id="arrow" markerWidth="10" markerHeight="10" refX="9" refY="3" orient="auto" markerUnits="strokeWidth">',
        '<path d="M0,0 L0,6 L9,3 z" fill="context-stroke" />',
        "</marker>",
        "</defs>",
        '<rect width="100%" height="100%" fill="#F7F8FA" />',
    ]
    edge_meta = edge_render_meta(edges)
    for edge in edges:
        source = node_by_id.get(edge["source"])
        target = node_by_id.get(edge["target"])
        if not source or not target:
            continue
        svg_parts.append(edge_path(source, target, edge_meta[(edge["source"], edge["target"])]))
    for node in nodes:
        svg_parts.append(node_svg(node))
    svg_parts.append("</svg>")
    return "\n".join(svg_parts)


def edge_render_meta(edges: list[dict]) -> dict[tuple[str, str], dict]:
    outgoing: dict[str, list[str]] = defaultdict(list)
    incoming: dict[str, list[str]] = defaultdict(list)
    for edge in edges:
        outgoing[edge["source"]].append(edge["target"])
        incoming[edge["target"]].append(edge["source"])
    for targets in outgoing.values():
        targets.sort()
    for sources in incoming.values():
        sources.sort()

    meta: dict[tuple[str, str], dict] = {}
    for index, edge in enumerate(edges):
        source = edge["source"]
        target = edge["target"]
        out_list = outgoing[source]
        in_list = incoming[target]
        source_offset = (out_list.index(target) - (len(out_list) - 1) / 2) * 8
        target_offset = (in_list.index(source) - (len(in_list) - 1) / 2) * 8
        meta[(source, target)] = {
            "source_offset": max(-30, min(30, source_offset)),
            "target_offset": max(-30, min(30, target_offset)),
            "color": EDGE_COLORS[index % len(EDGE_COLORS)],
        }
    return meta


def edge_path(source: dict, target: dict, meta: dict) -> str:
    x1 = source["x"] + NODE_WIDTH
    y1 = source["y"] + NODE_HEIGHT / 2 + meta["source_offset"]
    x2 = target["x"]
    y2 = target["y"] + NODE_HEIGHT / 2 + meta["target_offset"]
    distance = max(60, abs(x2 - x1) * 0.5)
    c1 = x1 + distance
    c2 = x2 - distance
    d = f"M{x1:.1f},{y1:.1f} C{c1:.1f},{y1:.1f} {c2:.1f},{y2:.1f} {x2:.1f},{y2:.1f}"
    return (
        f'<path d="{d}" fill="none" stroke="{meta["color"]}" stroke-width="1.7" '
        f'stroke-opacity="0.88" marker-end="url(#arrow)" />'
    )


def node_svg(node: dict) -> str:
    x = node["x"]
    y = node["y"]
    lines = [node["job_nm"], node["comment1"], node["comment2"], node["comment3"]]
    visible = [line for line in lines if line]
    y_start = y + 32
    text_parts = []
    for index, line in enumerate(visible[:4]):
        size = 15 if index == 0 else 12
        weight = "700" if index == 0 else "400"
        text_parts.append(
            f'<text x="{x + NODE_WIDTH / 2:.1f}" y="{y_start + index * 18:.1f}" '
            f'text-anchor="middle" font-size="{size}" font-weight="{weight}" '
            f'font-family="Microsoft YaHei, Arial" fill="#202938">{html.escape(str(line))}</text>'
        )
    return (
        f'<g><rect x="{x:.1f}" y="{y:.1f}" width="{NODE_WIDTH}" height="{NODE_HEIGHT}" '
        f'rx="8" fill="{node["color"]}" stroke="{NODE_BORDER_COLOR}" stroke-width="1.2" />'
        + "".join(text_parts)
        + "</g>"
    )


def timestamp_name(project: str) -> str:
    safe = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in project)
    return f"{safe}_full_graph_{datetime.now().strftime('%Y%m%d_%H%M%S')}.svg"
