from __future__ import annotations

import html
import math
import sqlite3
from collections import defaultdict, deque
from datetime import datetime

from .config import DEFAULT_NODE_COLOR, DEFAULT_TYPE_PALETTE, NODE_BORDER_COLOR
from .db import rows_to_dicts
from .layout_engines import compute_layout

NODE_WIDTH = 230
NODE_MIN_WIDTH = 230
NODE_MAX_WIDTH = 520
NODE_HEIGHT = 96
X_GAP = 350
Y_GAP = 132
COMPONENT_GAP = 220
MARGIN_X = 80
MARGIN_Y = 80
ROOT_FANOUT_ALIGN_THRESHOLD = 8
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
TYPE_COLUMN_CAPACITY = 72
SOURCE_COLUMN_WINDOW = 10


class GraphValidationError(ValueError):
    def __init__(self, errors: list[dict]) -> None:
        super().__init__("导入失败，任务关系存在严重问题")
        self.errors = errors


def load_edges(conn: sqlite3.Connection, project_id: int) -> list[dict]:
    return rows_to_dicts(
        conn.execute(
            """
            select project_id, job_nm, pre_job
            from job_seq
            where project_id = ?
              and job_nm <> ''
              and pre_job <> ''
            order by pre_job, job_nm
            """,
            (project_id,),
        )
    )


def load_graph_edges(conn: sqlite3.Connection, project_id: int, include_redundant: bool = False) -> list[dict]:
    if include_redundant:
        return rows_to_dicts(
            conn.execute(
                """
                select s.project_id,
                       s.job_nm,
                       s.pre_job,
                       coalesce(a.is_redundant, 0) as is_redundant,
                       coalesce(a.reason, '') as reason
                from job_seq s
                left join job_seq_analysis a
                  on a.project_id = s.project_id
                 and a.job_nm = s.job_nm
                 and a.pre_job = s.pre_job
                where s.project_id = ?
                  and s.job_nm <> ''
                  and s.pre_job <> ''
                order by s.pre_job, s.job_nm
                """,
                (project_id,),
            )
        )
    return rows_to_dicts(
        conn.execute(
            """
            select s.project_id,
                   s.job_nm,
                   s.pre_job,
                   coalesce(a.is_redundant, 0) as is_redundant,
                   coalesce(a.reason, '') as reason
            from job_seq s
            left join job_seq_analysis a
              on a.project_id = s.project_id
             and a.job_nm = s.job_nm
             and a.pre_job = s.pre_job
            where s.project_id = ?
              and s.job_nm <> ''
              and s.pre_job <> ''
              and coalesce(a.is_redundant, 0) = 0
            order by s.pre_job, s.job_nm
            """,
            (project_id,),
        )
    )


def load_nodes(conn: sqlite3.Connection, project_id: int) -> list[dict]:
    return rows_to_dicts(
        conn.execute(
            """
            select m.project_id, m.job_nm, m.job_type, m.comment1, m.comment2, m.comment3,
                   l.x, l.y, coalesce(l.pinned, 0) as pinned,
                   c.color,
                   coalesce(c.type_comment, '') as type_comment,
                   coalesce(c.visible, 1) as visible
            from job_metadata m
            left join job_layout l
              on l.project_id = m.project_id
             and l.job_nm = m.job_nm
            left join job_type_color c
              on c.project_id = m.project_id
             and c.job_type = m.job_type
            where m.project_id = ?
            order by m.job_nm
            """,
            (project_id,),
        )
    )


def topological_layers(nodes: list[str], edges: list[dict]) -> dict[str, int]:
    children: dict[str, set[str]] = {node: set() for node in nodes}
    indegree = {node: 0 for node in nodes}

    for edge in edges:
        source = edge["pre_job"]
        target = edge["job_nm"]
        if source not in children or target not in indegree or target in children[source]:
            continue
        children[source].add(target)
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
        raise GraphValidationError(
            [{"issue_type": "cycle", "message": "任务依赖存在循环", "job_nm": "", "pre_job": ""}]
        )
    return layer


def assign_type_aware_columns(nodes: list[str], edges: list[dict], node_types: dict[str, str]) -> dict[str, int]:
    min_layer = topological_layers(nodes, edges)
    parents: dict[str, set[str]] = {node: set() for node in nodes}
    children: dict[str, set[str]] = {node: set() for node in nodes}
    indegree = {node: 0 for node in nodes}
    for edge in edges:
        source = edge["pre_job"]
        target = edge["job_nm"]
        if source in children and target in indegree and target not in children[source]:
            children[source].add(target)
            parents[target].add(source)
            indegree[target] += 1

    type_bands = type_column_bands(nodes, edges, min_layer, node_types)
    type_rank = {job_type: index for index, job_type in enumerate(type_bands)}
    queue = deque(
        sorted(
            [node for node, degree in indegree.items() if degree == 0],
            key=lambda n: (min_layer[n], type_rank.get(node_types.get(n, ""), len(type_rank)), n),
        )
    )
    column_counts: dict[int, int] = defaultdict(int)
    assigned: dict[str, int] = {}

    while queue:
        node = queue.popleft()
        minimum = max([assigned[parent] + 1 for parent in parents[node]], default=min_layer[node])
        job_type = node_types.get(node, "")
        band = (minimum, minimum + SOURCE_COLUMN_WINDOW - 1) if not parents[node] else type_bands.get(job_type, (minimum, minimum))
        band_start, band_end = band
        band_mid = (band_start + band_end) / 2
        preferred = min(max(band_mid, minimum), max(minimum, band_end))
        max_candidate = max(minimum + 4, band_end + 2, math.ceil(preferred) + 2)
        candidates = range(minimum, max_candidate + 1)

        def score(column: int) -> tuple[float, int]:
            if not job_type:
                band_distance = 0
            elif column < band_start:
                band_distance = band_start - column
            elif column > band_end:
                band_distance = column - band_end
            else:
                band_distance = 0
            in_band = band_start <= column <= band_end
            load_penalty = column_counts[column] * (0.72 if in_band else 0.38)
            band_penalty = band_distance * 8.0
            center_penalty = abs(column - preferred) * (0.28 if in_band else 0.9)
            drift_penalty = max(0, column - minimum) * 0.55
            source_penalty = column * 0.7 if not parents[node] else 0.0
            return (band_penalty + load_penalty + center_penalty + drift_penalty + source_penalty, column)

        column = min(candidates, key=score)
        assigned[node] = column
        column_counts[column] += 1

        for child in sorted(
            children[node],
            key=lambda n: (min_layer[n], type_rank.get(node_types.get(n, ""), len(type_rank)), n),
        ):
            indegree[child] -= 1
            if indegree[child] == 0:
                queue.append(child)

    if len(assigned) != len(nodes):
        raise GraphValidationError(
            [{"issue_type": "cycle", "message": "任务依赖存在循环", "job_nm": "", "pre_job": ""}]
        )
    changed = True
    while changed:
        changed = False
        for edge in edges:
            source = edge["pre_job"]
            target = edge["job_nm"]
            if source not in assigned or target not in assigned:
                continue
            required = assigned[source] + 1
            if assigned[target] < required:
                old = assigned[target]
                assigned[target] = required
                column_counts[old] = max(0, column_counts[old] - 1)
                column_counts[required] += 1
                changed = True
    for _ in range(4):
        moved = False
        for node in sorted(nodes, key=lambda n: (assigned[n], n), reverse=True):
            if not children[node] or not parents[node]:
                continue
            lower = max([assigned[parent] + 1 for parent in parents[node]], default=min_layer[node])
            upper = min(assigned[child] - 1 for child in children[node])
            if upper < lower:
                continue
            child_target = upper
            job_type = node_types.get(node, "")
            band_start, band_end = type_bands.get(job_type, (lower, lower))
            same_type_children = [assigned[child] - 1 for child in children[node] if node_types.get(child, "") == job_type]
            if same_type_children:
                child_target = min(same_type_children)
            start = max(assigned[node], lower)
            band_target = min(max(start, band_start), band_end)
            target_column = max(start, min(band_target, child_target - 1, band_end + 2))
            if target_column > upper:
                target_column = upper
            if target_column > assigned[node] and column_counts[target_column] <= column_counts[assigned[node]] + 24:
                old = assigned[node]
                assigned[node] = target_column
                column_counts[old] = max(0, column_counts[old] - 1)
                column_counts[target_column] += 1
                moved = True
        if not moved:
            break
    for node in sorted(nodes, key=lambda n: (assigned[n], n)):
        if parents[node] or not children[node]:
            continue
        upper = min(assigned[child] - 1 for child in children[node])
        if upper <= assigned[node] + 1:
            continue
        current = assigned[node]
        job_type = node_types.get(node, "")
        band_start, band_end = type_bands.get(job_type, (current, upper))
        candidates = range(current + 1, upper + 1)

        def source_shift_score(column: int) -> tuple[float, int]:
            if not job_type:
                band_distance = 0
            elif column < band_start:
                band_distance = band_start - column
            elif column > band_end:
                band_distance = column - band_end
            else:
                band_distance = 0
            child_distance = upper - column
            load_penalty = column_counts[column] * 0.22
            return (child_distance * 2.8 + band_distance * 0.5 + load_penalty, column)

        target_column = min(candidates, key=source_shift_score)
        if target_column > current:
            assigned[node] = target_column
            column_counts[current] = max(0, column_counts[current] - 1)
            column_counts[target_column] += 1
    return assigned


def type_column_bands(
    nodes: list[str],
    edges: list[dict],
    min_layer: dict[str, int],
    node_types: dict[str, str],
) -> dict[str, tuple[int, int]]:
    type_nodes: dict[str, list[str]] = defaultdict(list)
    for node in nodes:
        job_type = node_types.get(node, "")
        if job_type:
            type_nodes[job_type].append(node)

    if not type_nodes:
        return {}

    same_type_children: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for edge in edges:
        source = edge["pre_job"]
        target = edge["job_nm"]
        source_type = node_types.get(source, "")
        if source_type and source_type == node_types.get(target, ""):
            same_type_children[source_type][source].add(target)

    def same_type_depth(job_type: str) -> int:
        type_set = set(type_nodes[job_type])
        indegree = {node: 0 for node in type_set}
        for source, targets in same_type_children[job_type].items():
            for target in targets:
                if source in type_set and target in type_set:
                    indegree[target] += 1
        queue = deque(sorted([node for node, degree in indegree.items() if degree == 0]))
        depth = {node: 0 for node in type_set}
        while queue:
            node = queue.popleft()
            for child in sorted(same_type_children[job_type].get(node, ())):
                if child not in indegree:
                    continue
                depth[child] = max(depth[child], depth[node] + 1)
                indegree[child] -= 1
                if indegree[child] == 0:
                    queue.append(child)
        return max(depth.values(), default=0) + 1

    def type_sort_key(job_type: str) -> tuple[float, int, str]:
        layers = [min_layer[node] for node in type_nodes[job_type]]
        return (sum(layers) / len(layers), min(layers), job_type)

    bands: dict[str, tuple[int, int]] = {}
    for job_type in sorted(type_nodes, key=type_sort_key):
        nodes_of_type = type_nodes[job_type]
        width_by_count = math.ceil(len(nodes_of_type) / TYPE_COLUMN_CAPACITY)
        width_by_depth = same_type_depth(job_type)
        width = max(1, width_by_count, width_by_depth)
        avg_layer = sum(min_layer[node] for node in nodes_of_type) / len(nodes_of_type)
        start = max(0, int(math.floor(avg_layer - width / 2)))
        end = start + width - 1
        bands[job_type] = (start, end)
    return bands


def weak_component_ranks(nodes: list[str], edges: list[dict]) -> dict[str, int]:
    neighbors: dict[str, set[str]] = {node: set() for node in nodes}
    for edge in edges:
        source = edge["pre_job"]
        target = edge["job_nm"]
        if source in neighbors and target in neighbors:
            neighbors[source].add(target)
            neighbors[target].add(source)

    components: list[list[str]] = []
    seen: set[str] = set()
    for node in sorted(nodes):
        if node in seen:
            continue
        stack = [node]
        seen.add(node)
        component = []
        while stack:
            current = stack.pop()
            component.append(current)
            for neighbor in sorted(neighbors[current]):
                if neighbor not in seen:
                    seen.add(neighbor)
                    stack.append(neighbor)
        components.append(sorted(component))

    components.sort(key=lambda component: (-len(component), component[0]))
    ranks: dict[str, int] = {}
    for rank, component in enumerate(components):
        for node in component:
            ranks[node] = rank
    return ranks


def primary_component_nodes(nodes: list[str], edges: list[dict]) -> set[str]:
    if not nodes:
        return set()
    ranks = weak_component_ranks(nodes, edges)
    counts: dict[int, int] = defaultdict(int)
    for node in nodes:
        counts[ranks.get(node, 0)] += 1
    primary_rank = min(counts, key=lambda rank: (-counts[rank], rank))
    return {node for node in nodes if ranks.get(node, 0) == primary_rank}


def ordered_layers(
    nodes: list[str],
    edges: list[dict],
    node_types: dict[str, str] | None = None,
    align_nodes: set[str] | None = None,
) -> dict[str, tuple[float, float]]:
    node_types = node_types or {}
    layer_by_node = assign_type_aware_columns(nodes, edges, node_types)
    component_rank = weak_component_ranks(nodes, edges)
    type_rank = type_order_ranks(nodes, layer_by_node, node_types)
    groups: dict[int, list[str]] = defaultdict(list)
    for node in nodes:
        groups[layer_by_node[node]].append(node)

    order: dict[str, float] = {}
    for layer in sorted(groups):
        for index, node in enumerate(sorted(groups[layer], key=lambda n: (type_rank.get(node_types.get(n, ""), len(type_rank)), n))):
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
        return sum(values) / len(values) if values else fallback

    for _ in range(8):
        for layer in sorted(groups):
            groups[layer].sort(
                key=lambda n: (
                    component_rank.get(n, 0),
                    barycenter(parents[n], order[n]),
                    type_rank.get(node_types.get(n, ""), len(type_rank)),
                    n,
                )
            )
            for index, node in enumerate(groups[layer]):
                order[node] = float(index)
        for layer in sorted(groups, reverse=True):
            groups[layer].sort(
                key=lambda n: (
                    component_rank.get(n, 0),
                    barycenter(children[n], order[n]),
                    type_rank.get(node_types.get(n, ""), len(type_rank)),
                    n,
                )
            )
            for index, node in enumerate(groups[layer]):
                order[node] = float(index)

    for layer in sorted(groups):
        groups[layer].sort(
            key=lambda n: (
                component_rank.get(n, 0),
                order[n],
                type_rank.get(node_types.get(n, ""), len(type_rank)),
                n,
            )
        )

    max_width = max([node_width(node) for node in nodes], default=NODE_WIDTH)
    x_gap = max(X_GAP, max_width + 120)
    positions: dict[str, tuple[float, float]] = {}
    y_positions: dict[str, float] = {}

    def parent_target_y(node: str, fallback: float) -> float:
        parent_ys = [y_positions[parent] for parent in parents[node] if parent in y_positions]
        if parent_ys:
            return sum(parent_ys) / len(parent_ys)
        return fallback

    def neighbor_target_y(node: str, fallback: float) -> float:
        values = [y_positions[parent] for parent in parents[node] if parent in y_positions]
        values.extend(y_positions[child] for child in children[node] if child in y_positions)
        if values:
            return sum(values) / len(values)
        return fallback

    def assign_layer_nodes(layer_nodes: list[str], base_y: float, target_func) -> None:
        if not layer_nodes:
            return
        ordered_nodes = sorted(layer_nodes, key=lambda node: (order[node], node))
        preferred_slots = []
        for index, node in enumerate(ordered_nodes):
            fallback = y_positions.get(node, base_y + index * Y_GAP)
            target = target_func(node, fallback)
            preferred_slots.append(max(0, round((target - base_y) / Y_GAP)))

        start_slot = max(0, round(sum(slot - index for index, slot in enumerate(preferred_slots)) / len(ordered_nodes)))
        for index, node in enumerate(ordered_nodes):
            y_positions[node] = base_y + (start_slot + index) * Y_GAP

    for layer in sorted(groups):
        main_nodes = [node for node in groups[layer] if component_rank.get(node, 0) == 0]
        assign_layer_nodes(main_nodes, MARGIN_Y, parent_target_y)
        for node in main_nodes:
            y = y_positions[node]
            positions[node] = (MARGIN_X + layer * x_gap, y)
    main_layers = {
        layer: [node for node in groups[layer] if component_rank.get(node, 0) == 0]
        for layer in groups
    }
    for _ in range(4):
        for layer in sorted(main_layers, reverse=True):
            assign_layer_nodes(main_layers[layer], MARGIN_Y, neighbor_target_y)
        for layer in sorted(main_layers):
            assign_layer_nodes(main_layers[layer], MARGIN_Y, neighbor_target_y)
    main_nodes_all = [node for main_nodes in main_layers.values() for node in main_nodes]
    if main_nodes_all:
        min_main_y = min(y_positions[node] for node in main_nodes_all)
        if min_main_y > MARGIN_Y:
            offset_y = min_main_y - MARGIN_Y
            for node in main_nodes_all:
                y_positions[node] -= offset_y
    for layer, main_nodes in main_layers.items():
        for node in main_nodes:
            positions[node] = (MARGIN_X + layer * x_gap, y_positions[node])
    pack_island_components(nodes, edges, node_types, component_rank, positions, x_gap, align_nodes)
    return positions


def pack_island_components(
    nodes: list[str],
    edges: list[dict],
    node_types: dict[str, str],
    component_rank: dict[str, int],
    positions: dict[str, tuple[float, float]],
    x_gap: int,
    align_nodes: set[str] | None = None,
) -> None:
    islands: dict[int, list[str]] = defaultdict(list)
    for node in nodes:
        rank = component_rank.get(node, 0)
        if rank != 0:
            islands[rank].append(node)
    if not islands:
        return

    align_positions = [positions[node][0] for node in (align_nodes or set()) if node in positions]
    main_min_x = min(align_positions, default=min((x for x, _ in positions.values()), default=MARGIN_X))
    main_max_x = max((x for x, _ in positions.values()), default=MARGIN_X)
    main_width = main_max_x - main_min_x + x_gap
    available_width = max(main_width, x_gap * 8)
    base_y = max((y for _, y in positions.values()), default=MARGIN_Y) + NODE_HEIGHT + COMPONENT_GAP

    components = []
    for rank in sorted(islands):
        component_nodes = sorted(islands[rank])
        component_set = set(component_nodes)
        component_edges = [
            edge
            for edge in edges
            if edge["pre_job"] in component_set and edge["job_nm"] in component_set
        ]
        local_types = {node: node_types.get(node, "") for node in component_nodes}
        local_cols = assign_type_aware_columns(component_nodes, component_edges, local_types)
        min_col = min(local_cols.values(), default=0)
        local_cols = {node: col - min_col for node, col in local_cols.items()}
        local_groups: dict[int, list[str]] = defaultdict(list)
        for node in component_nodes:
            local_groups[local_cols[node]].append(node)
        for group_nodes in local_groups.values():
            group_nodes.sort(key=lambda node: (node_types.get(node, ""), node))

        component_node_width = max((node_width(node) for node in component_nodes), default=NODE_WIDTH)
        width = (max(local_groups, default=0) + 1) * x_gap + component_node_width
        height = max((len(group_nodes) for group_nodes in local_groups.values()), default=1) * Y_GAP
        components.append(
            {
                "rank": rank,
                "groups": local_groups,
                "width": width,
                "height": max(height, NODE_HEIGHT),
            }
        )

    rows: list[dict] = []
    current = {"components": [], "width": 0, "height": 0}
    for component in components:
        extra_gap = COMPONENT_GAP if current["components"] else 0
        if current["components"] and current["width"] + extra_gap + component["width"] > available_width:
            rows.append(current)
            current = {"components": [], "width": 0, "height": 0}
            extra_gap = 0
        current["components"].append(component)
        current["width"] += extra_gap + component["width"]
        current["height"] = max(current["height"], component["height"])
    if current["components"]:
        rows.append(current)

    y = base_y
    for row in rows:
        x = main_min_x
        for component in row["components"]:
            for col in sorted(component["groups"]):
                for index, node in enumerate(component["groups"][col]):
                    positions[node] = (x + col * x_gap, y + index * Y_GAP)
            x += component["width"] + COMPONENT_GAP
        y += row["height"] + COMPONENT_GAP


def type_order_ranks(nodes: list[str], layer_by_node: dict[str, int], node_types: dict[str, str]) -> dict[str, int]:
    columns_by_type: dict[str, list[int]] = defaultdict(list)
    for node in nodes:
        job_type = node_types.get(node, "")
        if job_type:
            columns_by_type[job_type].append(layer_by_node[node])
    ordered_types = sorted(
        columns_by_type,
        key=lambda job_type: (
            sum(columns_by_type[job_type]) / len(columns_by_type[job_type]),
            min(columns_by_type[job_type]),
            job_type,
        ),
    )
    return {job_type: index for index, job_type in enumerate(ordered_types)}


def recompute_layout(
    conn: sqlite3.Connection,
    project_id: int,
    clear_pinned: bool,
    layout_direction: str = "lr",
    merge_equivalent: bool = False,
) -> None:
    layout_direction = "tb" if layout_direction == "tb" else "lr"
    node_rows = load_nodes(conn, project_id)
    all_nodes = [row["job_nm"] for row in node_rows]
    node_types = {row["job_nm"]: row["job_type"] or "" for row in node_rows}
    visible_nodes = [row["job_nm"] for row in node_rows if int(row["visible"] or 0) == 1]
    layout_target_nodes = visible_nodes or all_nodes
    layout_target_set = set(layout_target_nodes)
    analyze_redundant_edges(conn, project_id)
    edges = load_graph_edges(conn, project_id, include_redundant=False)
    visible_edges = [
        edge
        for edge in edges
        if edge["pre_job"] in layout_target_set and edge["job_nm"] in layout_target_set
    ]
    layout_nodes, layout_edges, layout_groups = build_layout_model(
        node_rows,
        visible_edges,
        layout_target_set,
        node_types,
        merge_equivalent,
    )
    positions = compute_layout(layout_nodes, layout_edges, direction=layout_direction)
    align_root_fanout_sources(positions, layout_edges, layout_direction)
    positions = normalize_layout_positions(positions)
    positions = expand_layout_positions(positions, layout_groups)
    set_project_layout_direction(conn, project_id, layout_direction)

    pinned = set()
    if not clear_pinned:
        pinned = {
            row["job_nm"]
            for row in conn.execute(
                "select job_nm from job_layout where project_id = ? and pinned = 1",
                (project_id,),
            )
        }

    if clear_pinned and layout_target_nodes:
        placeholders = ",".join("?" for _ in layout_target_nodes)
        conn.execute(
            f"delete from job_layout where project_id = ? and job_nm in ({placeholders})",
            (project_id, *layout_target_nodes),
        )

    for job_nm, (x, y) in positions.items():
        if job_nm in pinned:
            continue
        conn.execute(
            """
            insert into job_layout (project_id, job_nm, x, y, pinned, updated_at)
            values (?, ?, ?, ?, 0, current_timestamp)
            on conflict(project_id, job_nm) do update set
                x = excluded.x,
                y = excluded.y,
                updated_at = current_timestamp
            where job_layout.pinned = 0
            """,
            (project_id, job_nm, x, y),
        )


def normalize_layout_positions(positions: dict[str, tuple[float, float]]) -> dict[str, tuple[float, float]]:
    if not positions:
        return {}
    min_x = min(x for x, _ in positions.values())
    min_y = min(y for _, y in positions.values())
    return {
        node_id: (round(x - min_x + MARGIN_X, 2), round(y - min_y + MARGIN_Y, 2))
        for node_id, (x, y) in positions.items()
    }


def align_root_fanout_sources(
    positions: dict[str, tuple[float, float]],
    layout_edges: list[dict],
    layout_direction: str,
) -> None:
    if not positions:
        return

    outgoing: dict[str, list[str]] = defaultdict(list)
    incoming: dict[str, int] = defaultdict(int)
    for edge in layout_edges:
        source = str(edge["source"])
        target = str(edge["target"])
        if source not in positions or target not in positions:
            continue
        outgoing[source].append(target)
        incoming[target] += 1

    for source, targets in outgoing.items():
        if incoming.get(source, 0) or len(targets) < ROOT_FANOUT_ALIGN_THRESHOLD:
            continue
        child_values = sorted(
            positions[target][0 if layout_direction == "tb" else 1]
            for target in targets
            if target in positions
        )
        if len(child_values) < ROOT_FANOUT_ALIGN_THRESHOLD:
            continue
        median_value = child_values[len(child_values) // 2]
        x, y = positions[source]
        positions[source] = (median_value, y) if layout_direction == "tb" else (x, median_value)


def layout_setting_key(project_id: int) -> str:
    return f"project:{project_id}:layout_direction"


def get_project_layout_direction(conn: sqlite3.Connection, project_id: int) -> str:
    row = conn.execute("select value from app_setting where key = ?", (layout_setting_key(project_id),)).fetchone()
    return "tb" if row and row["value"] == "tb" else "lr"


def set_project_layout_direction(conn: sqlite3.Connection, project_id: int, direction: str) -> None:
    value = "tb" if direction == "tb" else "lr"
    conn.execute(
        """
        insert into app_setting (key, value)
        values (?, ?)
        on conflict(key) do update set value = excluded.value
        """,
        (layout_setting_key(project_id), value),
    )


def build_layout_model(
    node_rows: list[sqlite3.Row],
    visible_edges: list[dict],
    layout_target_set: set[str],
    node_types: dict[str, str],
    merge_equivalent: bool,
) -> tuple[list[dict], list[dict], dict[str, list[str]]]:
    if not merge_equivalent:
        layout_nodes = [
            {
                "id": job_nm,
                "width": node_width(job_nm),
                "height": NODE_HEIGHT,
                "job_type": node_types.get(job_nm, ""),
            }
            for job_nm in sorted(layout_target_set, key=lambda name: (node_types.get(name, ""), name))
        ]
        layout_edges = [{"source": edge["pre_job"], "target": edge["job_nm"]} for edge in visible_edges]
        return layout_nodes, layout_edges, {job_nm: [job_nm] for job_nm in layout_target_set}

    parent_map: dict[str, set[str]] = {job_nm: set() for job_nm in layout_target_set}
    child_map: dict[str, set[str]] = {job_nm: set() for job_nm in layout_target_set}
    for edge in visible_edges:
        parent_map[edge["job_nm"]].add(edge["pre_job"])
        child_map[edge["pre_job"]].add(edge["job_nm"])

    groups: dict[tuple[tuple[str, ...], tuple[str, ...]], list[str]] = defaultdict(list)
    for job_nm in layout_target_set:
        key = (tuple(sorted(parent_map[job_nm])), tuple(sorted(child_map[job_nm])))
        groups[key].append(job_nm)

    layout_groups: dict[str, list[str]] = {}
    group_by_job: dict[str, str] = {}
    layout_nodes = []
    for group_jobs in sorted(groups.values(), key=lambda items: sorted(items)[0]):
        job_names = sorted(group_jobs)
        group_id = job_names[0]
        layout_groups[group_id] = job_names
        for job_nm in job_names:
            group_by_job[job_nm] = group_id
        group_types = {node_types.get(job_nm, "") for job_nm in job_names}
        layout_nodes.append(
            {
                "id": group_id,
                "width": max(node_width(job_nm) for job_nm in job_names),
                "height": max(NODE_HEIGHT, 30 + len(job_names) * 20),
                "job_type": next(iter(group_types)) if len(group_types) == 1 else "",
            }
        )

    edge_map: dict[tuple[str, str], dict] = {}
    for edge in visible_edges:
        source = group_by_job.get(edge["pre_job"])
        target = group_by_job.get(edge["job_nm"])
        if not source or not target or source == target:
            continue
        edge_map[(source, target)] = {"source": source, "target": target}

    return layout_nodes, sorted(edge_map.values(), key=lambda item: (item["source"], item["target"])), layout_groups


def expand_layout_positions(
    positions: dict[str, tuple[float, float]],
    layout_groups: dict[str, list[str]],
) -> dict[str, tuple[float, float]]:
    expanded: dict[str, tuple[float, float]] = {}
    for group_id, job_names in layout_groups.items():
        if group_id not in positions:
            continue
        x, y = positions[group_id]
        for index, job_nm in enumerate(job_names):
            expanded[job_nm] = (x, y + index * (NODE_HEIGHT + 12))
    return expanded


def validate_project(conn: sqlite3.Connection, project_id: int) -> list[dict]:
    conn.execute("delete from validation_issue where project_id = ? and severity = 'error'", (project_id,))

    jobs = {
        row["job_nm"]
        for row in conn.execute("select job_nm from job_metadata where project_id = ?", (project_id,))
    }
    edges = load_edges(conn, project_id)
    errors: list[dict] = []

    for edge in edges:
        job_nm = edge["job_nm"]
        pre_job = edge["pre_job"]
        if job_nm == pre_job:
            errors.append(
                {"issue_type": "self_dependency", "job_nm": job_nm, "pre_job": pre_job, "message": "任务不能依赖自身"}
            )
        if job_nm not in jobs:
            errors.append(
                {"issue_type": "missing_metadata", "job_nm": job_nm, "pre_job": pre_job, "message": "当前任务缺少任务配置"}
            )
        if pre_job not in jobs:
            errors.append(
                {"issue_type": "missing_metadata", "job_nm": job_nm, "pre_job": pre_job, "message": "前置任务缺少任务配置"}
            )

    cycle_nodes = find_cycle_nodes(jobs, edges)
    for node in sorted(cycle_nodes):
        errors.append({"issue_type": "cycle", "job_nm": node, "pre_job": "", "message": "任务依赖存在循环"})

    for error in errors:
        add_issue(conn, project_id, error["issue_type"], "error", error["job_nm"], error["pre_job"], error["message"])
    return errors


def analyze_redundant_edges(conn: sqlite3.Connection, project_id: int) -> list[dict]:
    conn.execute("delete from job_seq_analysis where project_id = ?", (project_id,))
    conn.execute(
        """
        delete from validation_issue
        where project_id = ?
          and issue_type = 'redundant_dependency'
        """,
        (project_id,),
    )

    jobs = {
        row["job_nm"]
        for row in conn.execute("select job_nm from job_metadata where project_id = ?", (project_id,))
    }
    edges = [
        edge
        for edge in load_edges(conn, project_id)
        if edge["pre_job"] in jobs and edge["job_nm"] in jobs and edge["pre_job"] != edge["job_nm"]
    ]
    redundant = find_redundant_edges(jobs, edges)
    warnings: list[dict] = []
    redundant_keys = {(edge["job_nm"], edge["pre_job"]) for edge in redundant}

    for edge in edges:
        key = (edge["job_nm"], edge["pre_job"])
        is_redundant = 1 if key in redundant_keys else 0
        reason = "存在其他路径可到达该任务" if is_redundant else ""
        conn.execute(
            """
            insert into job_seq_analysis (project_id, job_nm, pre_job, is_redundant, reason, updated_at)
            values (?, ?, ?, ?, ?, current_timestamp)
            """,
            (project_id, edge["job_nm"], edge["pre_job"], is_redundant, reason),
        )
        if is_redundant:
            message = f"{edge['pre_job']} -> {edge['job_nm']} 是冗余依赖，已存在其他间接路径"
            warning = {
                "issue_type": "redundant_dependency",
                "severity": "warning",
                "job_nm": edge["job_nm"],
                "pre_job": edge["pre_job"],
                "message": message,
            }
            warnings.append(warning)
            add_issue(conn, project_id, "redundant_dependency", "warning", edge["job_nm"], edge["pre_job"], message)
    return warnings


def find_redundant_edges(nodes: set[str], edges: list[dict]) -> list[dict]:
    children: dict[str, set[str]] = {node: set() for node in nodes}
    for edge in edges:
        source = edge["pre_job"]
        target = edge["job_nm"]
        if source in children and target in nodes:
            children[source].add(target)

    indegree = {node: 0 for node in nodes}
    for source in nodes:
        for target in children[source]:
            indegree[target] += 1
    queue = deque(sorted([node for node, degree in indegree.items() if degree == 0]))
    topo: list[str] = []
    while queue:
        node = queue.popleft()
        topo.append(node)
        for child in sorted(children[node]):
            indegree[child] -= 1
            if indegree[child] == 0:
                queue.append(child)

    descendants: dict[str, set[str]] = {node: set() for node in nodes}
    for node in reversed(topo):
        for child in children[node]:
            descendants[node].add(child)
            descendants[node].update(descendants[child])

    redundant: list[dict] = []
    for edge in edges:
        source = edge["pre_job"]
        target = edge["job_nm"]
        if any(target in descendants[other_child] for other_child in children[source] if other_child != target):
            redundant.append(edge)
    return redundant


def add_issue(
    conn: sqlite3.Connection,
    project_id: int,
    issue_type: str,
    severity: str,
    job_nm: str,
    pre_job: str,
    message: str,
) -> None:
    conn.execute(
        """
        insert into validation_issue (project_id, issue_type, severity, job_nm, pre_job, message)
        values (?, ?, ?, ?, ?, ?)
        """,
        (project_id, issue_type, severity, job_nm, pre_job, message),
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


def sync_type_colors(conn: sqlite3.Connection, project_id: int) -> None:
    job_types = [
        row["job_type"]
        for row in conn.execute(
            """
            select distinct job_type
            from job_metadata
            where project_id = ?
              and job_type <> ''
            order by job_type
            """,
            (project_id,),
        )
    ]
    for index, job_type in enumerate(job_types):
        conn.execute(
            """
            insert or ignore into job_type_color (project_id, job_type, color)
            values (?, ?, ?)
            """,
            (project_id, job_type, DEFAULT_TYPE_PALETTE[index % len(DEFAULT_TYPE_PALETTE)]),
        )
    conn.execute(
        """
        delete from job_type_color
        where project_id = ?
          and job_type not in (
              select distinct job_type
              from job_metadata
              where project_id = ?
                and job_type <> ''
          )
        """,
        (project_id, project_id),
    )


def project_graph(conn: sqlite3.Connection, project_id: int, include_redundant: bool = False) -> dict:
    project = conn.execute("select id, name from project where id = ?", (project_id,)).fetchone()
    layout_direction = get_project_layout_direction(conn, project_id)
    nodes = load_nodes(conn, project_id)
    edges = load_graph_edges(conn, project_id, include_redundant=include_redundant)
    redundant_edge_count = conn.execute(
        """
        select count(*) as count
        from job_seq_analysis
        where project_id = ?
          and is_redundant = 1
        """,
        (project_id,),
    ).fetchone()["count"]
    issues = rows_to_dicts(
        conn.execute(
            """
            select issue_type, severity, job_nm, pre_job, message
            from validation_issue
            where project_id = ?
            order by severity, issue_type, job_nm, pre_job
            """,
            (project_id,),
        )
    )
    visible_node_ids = {node["job_nm"] for node in nodes if int(node["visible"] or 0) == 1}
    visible_edges = [
        edge
        for edge in edges
        if edge["pre_job"] in visible_node_ids and edge["job_nm"] in visible_node_ids
    ]
    node_by_name = {node["job_nm"]: node for node in nodes if node["job_nm"] in visible_node_ids}
    parent_map: dict[str, set[str]] = {job_nm: set() for job_nm in visible_node_ids}
    child_map: dict[str, set[str]] = {job_nm: set() for job_nm in visible_node_ids}
    for edge in visible_edges:
        parent_map[edge["job_nm"]].add(edge["pre_job"])
        child_map[edge["pre_job"]].add(edge["job_nm"])

    raw_node_payload = []
    for node in nodes:
        if node["job_nm"] not in visible_node_ids:
            continue
        raw_node_payload.append(
            {
                "id": node["job_nm"],
                "job_nm": node["job_nm"],
                "job_names": [node["job_nm"]],
                "jobs": [
                    {
                        "job_nm": node["job_nm"],
                        "job_type": node["job_type"],
                        "comment1": node["comment1"],
                        "comment2": node["comment2"],
                        "comment3": node["comment3"],
                        "type_comment": node["type_comment"],
                    }
                ],
                "job_type": node["job_type"],
                "comment1": node["comment1"],
                "comment2": node["comment2"],
                "comment3": node["comment3"],
                "type_comment": node["type_comment"],
                "x": float(node["x"] or 0),
                "y": float(node["y"] or 0),
                "width": node_width(node["job_nm"]),
                "height": NODE_HEIGHT,
                "pinned": bool(node["pinned"]),
                "color": node["color"] or DEFAULT_NODE_COLOR,
            }
        )

    groups: dict[tuple[tuple[str, ...], tuple[str, ...]], list[dict]] = defaultdict(list)
    for node in nodes:
        if node["job_nm"] not in visible_node_ids:
            continue
        key = (tuple(sorted(parent_map[node["job_nm"]])), tuple(sorted(child_map[node["job_nm"]])))
        groups[key].append(node)

    node_payload = []
    group_by_job: dict[str, str] = {}
    for group_nodes in groups.values():
        group_nodes = sorted(group_nodes, key=lambda item: item["job_nm"])
        job_names = [node["job_nm"] for node in group_nodes]
        base_node = min(group_nodes, key=lambda item: (float(item["x"] or 0), float(item["y"] or 0), item["job_nm"]))
        group_id = base_node["job_nm"]
        for job_nm in job_names:
            group_by_job[job_nm] = group_id
        width = max(node_width(job_nm) for job_nm in job_names)
        height = max(NODE_HEIGHT, 30 + len(job_names) * 20)
        x = float(base_node["x"] or 0)
        y = float(base_node["y"] or 0)
        first = group_nodes[0]
        same_type = len({node["job_type"] for node in group_nodes}) == 1
        same_color = len({node["color"] or DEFAULT_NODE_COLOR for node in group_nodes}) == 1
        node_payload.append(
            {
                "id": group_id,
                "job_nm": group_id,
                "job_names": job_names,
                "jobs": [
                    {
                        "job_nm": node["job_nm"],
                        "job_type": node["job_type"],
                        "comment1": node["comment1"],
                        "comment2": node["comment2"],
                        "comment3": node["comment3"],
                        "type_comment": node["type_comment"],
                    }
                    for node in group_nodes
                ],
                "job_type": first["job_type"] if same_type else "多个类型",
                "comment1": first["comment1"] if len(group_nodes) == 1 else "",
                "comment2": first["comment2"] if len(group_nodes) == 1 else "",
                "comment3": first["comment3"] if len(group_nodes) == 1 else "",
                "type_comment": first["type_comment"] if same_type else "",
                "x": x,
                "y": y,
                "width": width,
                "height": height,
                "pinned": any(bool(node["pinned"]) for node in group_nodes),
                "color": (first["color"] or DEFAULT_NODE_COLOR) if same_color else DEFAULT_NODE_COLOR,
            }
        )

    grouped_edge_map: dict[tuple[str, str], dict] = {}
    for edge in visible_edges:
        if edge["pre_job"] not in group_by_job or edge["job_nm"] not in group_by_job:
            continue
        source = group_by_job[edge["pre_job"]]
        target = group_by_job[edge["job_nm"]]
        if source == target:
            continue
        key = (source, target)
        is_redundant = bool(edge.get("is_redundant"))
        if key not in grouped_edge_map:
            grouped_edge_map[key] = {"source": source, "target": target, "is_redundant": is_redundant}
        else:
            grouped_edge_map[key]["is_redundant"] = grouped_edge_map[key]["is_redundant"] and is_redundant
    grouped_edges = sorted(grouped_edge_map.values(), key=lambda item: (item["source"], item["target"]))

    return {
        "project": dict(project) if project else {"id": project_id, "name": ""},
        "layout_direction": layout_direction,
        "nodes": sorted(node_payload, key=lambda item: item["id"]),
        "edges": grouped_edges,
        "raw_nodes": sorted(raw_node_payload, key=lambda item: item["id"]),
        "raw_edges": [
            {"source": edge["pre_job"], "target": edge["job_nm"], "is_redundant": bool(edge.get("is_redundant"))}
            for edge in visible_edges
            if edge["pre_job"] and edge["job_nm"]
        ],
        "original_edges": [
            {"source": edge["pre_job"], "target": edge["job_nm"], "is_redundant": bool(edge.get("is_redundant"))}
            for edge in visible_edges
            if edge["pre_job"] and edge["job_nm"]
        ],
        "issues": issues,
        "stats": {
            "node_count": len(node_payload),
            "edge_count": len(grouped_edges),
            "original_node_count": len(visible_node_ids),
            "original_edge_count": len(visible_edges),
            "redundant_edge_count": redundant_edge_count,
            "show_redundant_edges": include_redundant,
            "total_node_count": len(nodes),
            "hidden_node_count": len(nodes) - len(visible_node_ids),
            "merged_node_count": len(visible_node_ids) - len(node_payload),
            "issue_count": len(issues),
        },
    }


def save_position(conn: sqlite3.Connection, project_id: int, job_nm: str, x: float, y: float) -> None:
    conn.execute(
        """
        insert into job_layout (project_id, job_nm, x, y, pinned, updated_at)
        values (?, ?, ?, ?, 1, current_timestamp)
        on conflict(project_id, job_nm) do update set
            x = excluded.x,
            y = excluded.y,
            pinned = 1,
            updated_at = current_timestamp
        """,
        (project_id, job_nm, x, y),
    )


def export_svg(conn: sqlite3.Connection, project_id: int, include_redundant: bool = False) -> str:
    graph = project_graph(conn, project_id, include_redundant=include_redundant)
    nodes = graph["nodes"]
    edges = graph["edges"]
    if not nodes:
        width = 800
        height = 500
    else:
        width = math.ceil(max(node["x"] + node["width"] for node in nodes) + MARGIN_X)
        height = math.ceil(max(node["y"] + node["height"] for node in nodes) + MARGIN_Y)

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
    edge_meta = edge_render_meta(edges, node_by_id)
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


def edge_render_meta(edges: list[dict], nodes: dict[str, dict] | None = None) -> dict[tuple[str, str], dict]:
    outgoing: dict[str, list[str]] = defaultdict(list)
    incoming: dict[str, list[str]] = defaultdict(list)
    for edge in edges:
        outgoing[edge["source"]].append(edge["target"])
        incoming[edge["target"]].append(edge["source"])

    def center_y(node_id: str) -> float:
        node = nodes.get(node_id) if nodes else None
        return float(node["y"] + node["height"] / 2) if node else 0.0

    def center_x(node_id: str) -> float:
        node = nodes.get(node_id) if nodes else None
        return float(node["x"] + node["width"] / 2) if node else 0.0

    for targets in outgoing.values():
        targets.sort(key=lambda node_id: (center_y(node_id), center_x(node_id), node_id))
    for sources in incoming.values():
        sources.sort(key=lambda node_id: (center_y(node_id), center_x(node_id), node_id))

    meta: dict[tuple[str, str], dict] = {}
    for index, edge in enumerate(edges):
        source = edge["source"]
        target = edge["target"]
        out_list = outgoing[source]
        in_list = incoming[target]
        source_rank = out_list.index(target) - (len(out_list) - 1) / 2
        target_rank = in_list.index(source) - (len(in_list) - 1) / 2
        meta[(source, target)] = {
            "source_offset": 0,
            "target_offset": 0,
            "route_offset": max(-110, min(110, source_rank * 14 + target_rank * 7)),
            "color": EDGE_COLORS[index % len(EDGE_COLORS)],
            "is_redundant": bool(edge.get("is_redundant")),
        }
    return meta


def edge_path(source: dict, target: dict, meta: dict) -> str:
    x1 = source["x"] + source["width"]
    y1 = source["y"] + source["height"] / 2
    x2 = target["x"]
    y2 = target["y"] + target["height"] / 2
    distance = max(60, abs(x2 - x1) * 0.5)
    c1 = x1 + distance
    c2 = x2 - distance
    d = f"M{x1:.1f},{y1:.1f} C{c1:.1f},{y1:.1f} {c2:.1f},{y2:.1f} {x2:.1f},{y2:.1f}"
    if meta.get("is_redundant"):
        return (
            f'<path d="{d}" fill="none" stroke="#A7AFBA" stroke-width="1.3" '
            f'stroke-opacity="0.56" stroke-dasharray="6 5" marker-end="url(#arrow)" />'
        )
    return (
        f'<path d="{d}" fill="none" stroke="{meta["color"]}" stroke-width="1.7" '
        f'stroke-opacity="0.88" marker-end="url(#arrow)" />'
    )


def node_svg(node: dict) -> str:
    x = node["x"]
    y = node["y"]
    width = node["width"]
    height = node["height"]
    job_names = node.get("job_names") or [node["job_nm"]]
    lines = job_names if len(job_names) > 1 else [node["job_nm"], node["comment1"], node["comment2"], node["comment3"]]
    visible = [line for line in lines if line]
    y_start = y + 30 if len(job_names) > 1 else y + 32
    text_parts = []
    display_lines = visible if len(job_names) > 1 else visible[:4]
    for index, line in enumerate(display_lines):
        size = 15 if len(job_names) > 1 or index == 0 else 12
        weight = "700" if len(job_names) > 1 or index == 0 else "400"
        text = str(line) if len(job_names) > 1 or index == 0 else truncate_by_width(str(line), width - 28, size)
        text_parts.append(
            f'<text x="{x + width / 2:.1f}" y="{y_start + index * (20 if len(job_names) > 1 else 18):.1f}" '
            f'text-anchor="middle" font-size="{size}" font-weight="{weight}" '
            f'font-family="Microsoft YaHei, Arial" fill="#202938">{html.escape(text)}</text>'
        )
    return (
        f'<g><rect x="{x:.1f}" y="{y:.1f}" width="{width}" height="{height}" '
        f'rx="8" fill="{node["color"]}" stroke="{NODE_BORDER_COLOR}" stroke-width="1.2" />'
        + "".join(text_parts)
        + "</g>"
    )


def timestamp_name(project_name: str) -> str:
    safe = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in project_name)
    return f"{safe}_full_graph_{datetime.now().strftime('%Y%m%d_%H%M%S')}.svg"


def truncate_by_width(value: str, max_width: float, font_size: int = 12) -> str:
    max_units = max(4, int(max_width / (font_size * 0.62)))
    units = 0.0
    result = []
    for char in value:
        next_units = 1.65 if ord(char) > 127 else 1.0
        if units + next_units > max_units:
            return "".join(result) + "..."
        result.append(char)
        units += next_units
    return value


def node_width(job_nm: str) -> int:
    units = 0
    for char in str(job_nm):
        units += 2 if ord(char) > 127 else 1
    return max(NODE_MIN_WIDTH, min(NODE_MAX_WIDTH, 72 + units * 8))
