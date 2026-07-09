from __future__ import annotations

from .elk import compute_elk_layout

LAYOUT_ENGINE = "elk"


def compute_layout(nodes: list[dict], edges: list[dict], direction: str = "lr") -> dict[str, tuple[float, float]]:
    if LAYOUT_ENGINE == "elk":
        return compute_elk_layout(nodes, edges, direction=direction)
    raise ValueError(f"Unsupported layout engine: {LAYOUT_ENGINE}")
