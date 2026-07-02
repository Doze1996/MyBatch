from __future__ import annotations

from pathlib import Path
from typing import Callable
from urllib.parse import quote
from urllib.request import urlopen


class SaveApi:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.window = None

    def save_template(self) -> dict:
        return self._save_from_endpoint(
            "/api/template/job-config.xlsx",
            "job_config_template.xlsx",
            ("Excel 文件 (*.xlsx)",),
        )

    def save_project_excel(self, project: str) -> dict:
        safe_project = self._safe_name(project)
        encoded_project = quote(project, safe="")
        return self._save_from_endpoint(
            f"/api/export/{encoded_project}/config.xlsx",
            f"{safe_project}_job_config.xlsx",
            ("Excel 文件 (*.xlsx)",),
        )

    def save_project_svg(self, project: str) -> dict:
        safe_project = self._safe_name(project)
        encoded_project = quote(project, safe="")
        return self._save_from_endpoint(
            f"/api/export/{encoded_project}/full.svg",
            f"{safe_project}_full_graph.svg",
            ("SVG 文件 (*.svg)",),
        )

    def _save_from_endpoint(self, endpoint: str, default_name: str, file_types: tuple[str, ...]) -> dict:
        if self.window is None:
            return {"ok": False, "message": "窗口尚未就绪"}

        import webview

        paths = self.window.create_file_dialog(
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


def run_desktop(url: str, stop_server: Callable[[], None]) -> None:
    import webview

    title = "\u6279\u5904\u7406\u4efb\u52a1\u6d41\u7a0b\u56fe"
    save_api = SaveApi(url)
    window = webview.create_window(
        title,
        url,
        js_api=save_api,
        width=1280,
        height=820,
        min_size=(960, 640),
    )
    save_api.window = window

    def on_closing() -> bool:
        stop_server()
        return True

    window.events.closing += on_closing
    webview.start()
    stop_server()
