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
    1: "#DCEBFA",
    2: "#DFF3E4",
    3: "#F7EBCB",
    4: "#E8E1F5",
    5: "#F4DCDC",
}

DEFAULT_NODE_COLOR = "#E8E8E8"
NODE_BORDER_COLOR = "#B8C0CC"
ACTIVE_BORDER_COLOR = "#3B82F6"
