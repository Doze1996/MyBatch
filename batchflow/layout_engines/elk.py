from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from collections import defaultdict

NODE_HEIGHT = 96
COMPONENT_GAP = 220


class LayoutEngineError(RuntimeError):
    pass


def compute_elk_layout(nodes: list[dict], edges: list[dict], direction: str = "lr") -> dict[str, tuple[float, float]]:
    node_exe = shutil.which("node")
    if not node_exe:
        raise LayoutEngineError("ELK layout requires Node.js runtime")

    script = Path(__file__).with_name("elk_layout.cjs")
    payload = {"components": split_components(nodes, edges), "direction": "DOWN" if direction == "tb" else "RIGHT"}
    startupinfo = None
    creationflags = 0
    if hasattr(subprocess, "STARTUPINFO"):
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startupinfo.wShowWindow = 0
    if hasattr(subprocess, "CREATE_NO_WINDOW"):
        creationflags = subprocess.CREATE_NO_WINDOW
    try:
        result = subprocess.run(
            [node_exe, str(script)],
            input=json.dumps(payload, ensure_ascii=False),
            text=True,
            capture_output=True,
            check=False,
            timeout=180,
            startupinfo=startupinfo,
            creationflags=creationflags,
        )
    except subprocess.TimeoutExpired as exc:
        raise LayoutEngineError("ELK layout timed out") from exc

    if result.returncode != 0:
        message = result.stderr.strip() or result.stdout.strip() or "ELK layout failed"
        raise LayoutEngineError(message)

    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise LayoutEngineError("ELK layout returned invalid JSON") from exc

    return pack_components(data.get("components") or [])


def split_components(nodes: list[dict], edges: list[dict]) -> list[dict]:
    node_by_id = {str(node["id"]): node for node in nodes}
    neighbors: dict[str, set[str]] = {node_id: set() for node_id in node_by_id}
    valid_edges = []
    for edge in edges:
        source = str(edge["source"])
        target = str(edge["target"])
        if source not in node_by_id or target not in node_by_id:
            continue
        valid_edges.append({"source": source, "target": target})
        neighbors[source].add(target)
        neighbors[target].add(source)

    edge_by_component: dict[int, list[dict]] = defaultdict(list)
    components: list[list[str]] = []
    component_index: dict[str, int] = {}
    seen: set[str] = set()
    for node_id in sorted(node_by_id):
        if node_id in seen:
            continue
        stack = [node_id]
        seen.add(node_id)
        component = []
        while stack:
            current = stack.pop()
            component.append(current)
            for neighbor in sorted(neighbors[current]):
                if neighbor not in seen:
                    seen.add(neighbor)
                    stack.append(neighbor)
        component.sort()
        index = len(components)
        components.append(component)
        for item in component:
            component_index[item] = index

    for edge in valid_edges:
        edge_by_component[component_index[edge["source"]]].append(edge)

    ordered = sorted(
        enumerate(components),
        key=lambda item: (-len(item[1]), item[1][0]),
    )
    return [
        {
            "rank": rank,
            "nodes": [node_by_id[node_id] for node_id in component],
            "edges": edge_by_component[index],
        }
        for rank, (index, component) in enumerate(ordered)
    ]


def pack_components(components: list[dict]) -> dict[str, tuple[float, float]]:
    if not components:
        return {}
    positions: dict[str, tuple[float, float]] = {}
    primary = components[0]
    for node_id, position in (primary.get("positions") or {}).items():
        positions[node_id] = (float(position["x"]), float(position["y"]))

    islands = components[1:]
    if not islands:
        return positions

    primary_width = max(float(primary.get("width") or 0), 1.0)
    primary_height = max(float(primary.get("height") or 0), NODE_HEIGHT)
    available_width = max(primary_width, 1200.0)
    base_y = primary_height + COMPONENT_GAP

    rows: list[dict] = []
    current = {"components": [], "width": 0.0, "height": 0.0}
    for component in islands:
        width = max(float(component.get("width") or 0), 1.0)
        height = max(float(component.get("height") or 0), NODE_HEIGHT)
        extra_gap = COMPONENT_GAP if current["components"] else 0
        if current["components"] and current["width"] + extra_gap + width > available_width:
            rows.append(current)
            current = {"components": [], "width": 0.0, "height": 0.0}
            extra_gap = 0
        current["components"].append(component)
        current["width"] += extra_gap + width
        current["height"] = max(current["height"], height)
    if current["components"]:
        rows.append(current)

    y = base_y
    for row in rows:
        x = 0.0
        for component in row["components"]:
            for node_id, position in (component.get("positions") or {}).items():
                positions[node_id] = (x + float(position["x"]), y + float(position["y"]))
            x += max(float(component.get("width") or 0), 1.0) + COMPONENT_GAP
        y += row["height"] + COMPONENT_GAP
    return positions
