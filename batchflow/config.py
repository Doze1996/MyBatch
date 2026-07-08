from __future__ import annotations

import os
from pathlib import Path


APP_NAME = "BatchFlowViewer"


def app_data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    if base:
        root = Path(base)
    else:
        root = Path.home() / ".local" / "share"
    path = root / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


DEFAULT_DB_PATH = app_data_dir() / "batchflow.db"

TYPE_COLORS = {
    "1": "#DCEBFA",
    "2": "#DFF3E4",
    "3": "#F7EBCB",
    "4": "#E8E1F5",
    "5": "#F4DCDC",
}

DEFAULT_TYPE_PALETTE = [
    "#DCEBFA",
    "#DFF3E4",
    "#F7EBCB",
    "#E8E1F5",
    "#F4DCDC",
    "#D8F0EF",
    "#EDE3D3",
    "#E2E7F0",
    "#F1DCE8",
    "#DDEDD6",
    "#F3E3C4",
    "#DADFF4",
    "#D8ECE4",
    "#F2DCD5",
    "#E6E0D4",
    "#D7E7F2",
    "#E9DDF0",
    "#D9EEDC",
    "#F1E8D0",
    "#DFE3E8",
]

DEFAULT_NODE_COLOR = "#E8E8E8"
NODE_BORDER_COLOR = "#B8C0CC"
ACTIVE_BORDER_COLOR = "#3B82F6"
