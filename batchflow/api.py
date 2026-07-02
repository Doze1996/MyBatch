from __future__ import annotations

import io
import sys
import tempfile
from pathlib import Path

from flask import Flask, jsonify, request, send_file

from .db import connect, rows_to_dicts
from .graph import export_svg, project_graph, recompute_layout, save_position, timestamp_name
from .importer import import_file
from .excel_exporter import export_project_excel, excel_export_name


def create_app(db_path: str) -> Flask:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        root = Path(sys._MEIPASS)
    else:
        root = Path(__file__).resolve().parent.parent
    web_root = root / "web"
    app = Flask(__name__, static_folder=str(web_root), static_url_path="")
    app.config["DB_PATH"] = db_path

    @app.get("/")
    def index():
        return app.send_static_file("index.html")

    @app.get("/api/projects")
    def projects():
        conn = connect(app.config["DB_PATH"])
        try:
            rows = rows_to_dicts(
                conn.execute(
                    """
                    select project,
                           count(*) as job_count
                    from job_metadata
                    group by project
                    order by project
                    """
                )
            )
            return jsonify({"projects": rows})
        finally:
            conn.close()

    @app.get("/api/projects/<project>/graph")
    def graph(project: str):
        conn = connect(app.config["DB_PATH"])
        try:
            return jsonify(project_graph(conn, project))
        finally:
            conn.close()

    @app.post("/api/import")
    def import_endpoint():
        uploaded = request.files.get("file")
        project = request.form.get("project", "test").strip() or "test"
        if not uploaded or not uploaded.filename:
            return jsonify({"error": "请选择要导入的文件"}), 400
        suffix = Path(uploaded.filename).suffix.lower()
        if suffix not in {".xlsx", ".xlsm"}:
            return jsonify({"error": "数据管理页只支持导入 Excel 文件"}), 400

        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            uploaded.save(tmp.name)
            tmp_path = tmp.name
        try:
            result = import_file(tmp_path, project, app.config["DB_PATH"])
            return jsonify(
                {
                    "project": result.project,
                    "project_count": result.project_count,
                    "job_count": result.job_count,
                    "edge_count": result.edge_count,
                }
            )
        except Exception as exc:
            return jsonify({"error": str(exc)}), 400
        finally:
            Path(tmp_path).unlink(missing_ok=True)

    @app.get("/api/template/job-config.xlsx")
    def download_template():
        template_path = root / "templates" / "job_config_template.xlsx"
        if not template_path.exists():
            return jsonify({"error": "模板文件不存在"}), 404
        return send_file(
            template_path,
            as_attachment=True,
            download_name="job_config_template.xlsx",
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    @app.post("/api/layout/save")
    def save_layout():
        payload = request.get_json(force=True)
        project = str(payload.get("project") or "").strip()
        job_nm = str(payload.get("job_nm") or "").strip()
        x = float(payload.get("x"))
        y = float(payload.get("y"))
        if not project or not job_nm:
            return jsonify({"error": "project and job_nm are required"}), 400
        conn = connect(app.config["DB_PATH"])
        try:
            with conn:
                save_position(conn, project, job_nm, x, y)
            return jsonify({"ok": True})
        finally:
            conn.close()

    @app.post("/api/layout/save-batch")
    def save_layout_batch():
        payload = request.get_json(force=True)
        project = str(payload.get("project") or "").strip()
        positions = payload.get("positions") or []
        if not project:
            return jsonify({"error": "project is required"}), 400
        conn = connect(app.config["DB_PATH"])
        try:
            with conn:
                for item in positions:
                    job_nm = str(item.get("job_nm") or "").strip()
                    if not job_nm:
                        continue
                    save_position(conn, project, job_nm, float(item.get("x")), float(item.get("y")))
            return jsonify({"ok": True, "saved": len(positions)})
        finally:
            conn.close()

    @app.post("/api/layout/recompute")
    def recompute():
        payload = request.get_json(force=True)
        project = str(payload.get("project") or "").strip()
        clear_pinned = bool(payload.get("clear_pinned", False))
        if not project:
            return jsonify({"error": "project is required"}), 400
        conn = connect(app.config["DB_PATH"])
        try:
            with conn:
                recompute_layout(conn, project, clear_pinned=clear_pinned)
            return jsonify({"ok": True})
        finally:
            conn.close()

    @app.get("/api/export/<project>/full.svg")
    def export_project(project: str):
        conn = connect(app.config["DB_PATH"])
        try:
            svg = export_svg(conn, project)
        finally:
            conn.close()
        return send_file(
            io.BytesIO(svg.encode("utf-8")),
            as_attachment=True,
            download_name=timestamp_name(project),
            mimetype="image/svg+xml",
        )

    @app.get("/api/export/<project>/config.xlsx")
    def export_project_excel_endpoint(project: str):
        conn = connect(app.config["DB_PATH"])
        try:
            payload = export_project_excel(conn, project)
        finally:
            conn.close()
        return send_file(
            io.BytesIO(payload),
            as_attachment=True,
            download_name=excel_export_name(project),
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    return app
