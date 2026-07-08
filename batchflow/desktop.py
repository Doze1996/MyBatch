from __future__ import annotations

import ctypes
import sys
import time
from pathlib import Path
from typing import Callable
from urllib.request import urlopen


class SaveApi:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")
        self._window = None

    def _bind_window(self, window) -> None:
        self._window = window

    def save_template(self) -> dict:
        return self._save_from_endpoint(
            "/api/template/job-config.xlsx",
            "job_config_template.xlsx",
            ("Excel 文件 (*.xlsx)",),
        )

    def save_project_excel(self, project_id: int, project_name: str) -> dict:
        safe_project = self._safe_name(project_name)
        return self._save_from_endpoint(
            f"/api/projects/{int(project_id)}/export/config.xlsx",
            f"{safe_project}_job_config.xlsx",
            ("Excel 文件 (*.xlsx)",),
        )

    def save_project_svg(self, project_id: int, project_name: str, include_redundant: bool = False) -> dict:
        safe_project = self._safe_name(project_name)
        redundant_query = "?include_redundant=1" if include_redundant else ""
        return self._save_from_endpoint(
            f"/api/projects/{int(project_id)}/export/full.svg{redundant_query}",
            f"{safe_project}_full_graph.svg",
            ("SVG 文件 (*.svg)",),
        )

    def _save_from_endpoint(self, endpoint: str, default_name: str, file_types: tuple[str, ...]) -> dict:
        if self._window is None:
            return {"ok": False, "message": "窗口尚未就绪"}

        import webview

        paths = self._window.create_file_dialog(
            dialog_type=webview.FileDialog.SAVE,
            save_filename=default_name,
            file_types=file_types,
        )
        if not paths:
            return {"ok": False, "cancelled": True}

        if isinstance(paths, (list, tuple)):
            target = Path(paths[0])
        else:
            target = Path(paths)

        url = f"{self.base_url}{endpoint}"
        try:
            data = urlopen(url, timeout=60).read()
            target.write_bytes(data)
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

        return {"ok": True, "path": str(target)}

    @staticmethod
    def _safe_name(value: str) -> str:
        return "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in value) or "project"


def resource_path(*parts: str) -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        root = Path(sys._MEIPASS)
    else:
        root = Path(__file__).resolve().parent.parent
    return root.joinpath(*parts)


def set_windows_app_id() -> None:
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("local.batchflow.viewer")
    except Exception:
        pass


def run_desktop(url: str, stop_server: Callable[[], None]) -> None:
    set_windows_app_id()

    import webview

    title = "\u6279\u5904\u7406\u4efb\u52a1\u6d41\u7a0b\u56fe"
    icon_path = resource_path("web", "assets", "app-icon.ico")
    icon = str(icon_path) if icon_path.exists() else None
    save_api = SaveApi(url)
    window = webview.create_window(
        title,
        html=startup_html(),
        js_api=save_api,
        width=1280,
        height=820,
        min_size=(960, 640),
    )
    save_api._bind_window(window)

    def on_closing() -> bool:
        stop_server()
        return True

    window.events.closing += on_closing

    def load_app() -> None:
        time.sleep(0.2)
        window.load_url(url)

    webview.start(load_app, icon=icon)
    stop_server()


def startup_html() -> str:
    return """
<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <style>
    html, body {
      width: 100%;
      height: 100%;
      margin: 0;
      font-family: "Microsoft YaHei", "Segoe UI", Arial, sans-serif;
      background: #f3f5f8;
      color: #202938;
    }
    body {
      display: grid;
      place-items: center;
    }
    .box {
      width: 280px;
      padding: 18px;
      border: 1px solid #d8dee8;
      border-radius: 8px;
      background: #fff;
      box-shadow: 0 10px 28px rgba(24, 35, 52, 0.08);
      text-align: center;
    }
    .title {
      font-size: 15px;
      font-weight: 700;
    }
    .text {
      margin-top: 8px;
      color: #687386;
      font-size: 13px;
    }
  </style>
</head>
<body>
  <div class="box">
    <div class="title">批处理任务流程图</div>
    <div class="text">正在启动</div>
  </div>
</body>
</html>
"""
