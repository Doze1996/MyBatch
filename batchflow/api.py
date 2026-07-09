from __future__ import annotations

import io
import sys
import tempfile
from pathlib import Path

from flask import Flask, jsonify, request, send_file

from .db import connect, get_project, rows_to_dicts
from .excel_exporter import excel_export_name, export_project_excel
from .graph import (
    GraphValidationError,
    analyze_redundant_edges,
    export_svg,
    project_graph,
    recompute_layout,
    save_position,
    sync_type_colors,
    timestamp_name,
    validate_project,
)
from .importer import ImportFormatError, import_excel_to_project
from .layout_engines.elk import LayoutEngineError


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
                    select p.id,
                           p.name,
                           count(m.job_nm) as job_count
                    from project p
                    left join job_metadata m on m.project_id = p.id
                    group by p.id, p.name
                    order by p.name
                    """
                )
            )
            return jsonify({"projects": rows})
        finally:
            conn.close()

    @app.post("/api/projects")
    def create_project():
        payload = request.get_json(force=True)
        name = str(payload.get("name") or "").strip()
        if not name:
            return jsonify({"error": "项目名不能为空"}), 400
        conn = connect(app.config["DB_PATH"])
        try:
            with conn:
                try:
                    cursor = conn.execute("insert into project (name) values (?)", (name,))
                except Exception:
                    return jsonify({"error": "项目名已存在"}), 400
            return jsonify({"project": {"id": cursor.lastrowid, "name": name, "job_count": 0}})
        finally:
            conn.close()

    @app.patch("/api/projects/<int:project_id>")
    def rename_project(project_id: int):
        payload = request.get_json(force=True)
        name = str(payload.get("name") or "").strip()
        if not name:
            return jsonify({"error": "项目名不能为空"}), 400
        conn = connect(app.config["DB_PATH"])
        try:
            with conn:
                get_project(conn, project_id)
                try:
                    conn.execute(
                        "update project set name = ?, updated_at = current_timestamp where id = ?",
                        (name, project_id),
                    )
                except Exception:
                    return jsonify({"error": "项目名已存在"}), 400
            return jsonify({"project": {"id": project_id, "name": name}})
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 404
        finally:
            conn.close()

    @app.delete("/api/projects/<int:project_id>")
    def delete_project(project_id: int):
        conn = connect(app.config["DB_PATH"])
        try:
            with conn:
                get_project(conn, project_id)
                count = conn.execute("select count(*) as count from project").fetchone()["count"]
                if count <= 1:
                    return jsonify({"error": "至少保留一个项目"}), 400
                conn.execute("delete from project where id = ?", (project_id,))
            return jsonify({"ok": True})
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 404
        finally:
            conn.close()

    @app.get("/api/projects/<int:project_id>/graph")
    def graph(project_id: int):
        conn = connect(app.config["DB_PATH"])
        try:
            include_redundant = request.args.get("include_redundant") == "1"
            with conn:
                get_project(conn, project_id)
                sync_type_colors(conn, project_id)
                analyze_redundant_edges(conn, project_id)
                graph_payload = project_graph(conn, project_id, include_redundant=include_redundant)
            return jsonify(graph_payload)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 404
        finally:
            conn.close()

    @app.post("/api/projects/<int:project_id>/import")
    def import_endpoint(project_id: int):
        uploaded = request.files.get("file")
        if not uploaded or not uploaded.filename:
            return jsonify({"error": "请选择要导入的 Excel 文件"}), 400
        suffix = Path(uploaded.filename).suffix.lower()
        if suffix not in {".xlsx", ".xlsm"}:
            return jsonify({"error": "只支持导入 Excel 文件"}), 400

        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            uploaded.save(tmp.name)
            tmp_path = tmp.name
        try:
            result = import_excel_to_project(tmp_path, project_id, app.config["DB_PATH"])
            return jsonify(
                {
                    "project": {"id": result.project_id, "name": result.project_name},
                    "job_count": result.job_count,
                    "edge_count": result.edge_count,
                    "warnings": result.warnings,
                }
            )
        except ImportFormatError as exc:
            return jsonify({"error": str(exc), "errors": exc.errors}), 400
        except GraphValidationError as exc:
            return jsonify({"error": str(exc), "errors": exc.errors}), 400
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

    @app.get("/api/projects/<int:project_id>/types")
    def project_types(project_id: int):
        conn = connect(app.config["DB_PATH"])
        try:
            get_project(conn, project_id)
            sync_type_colors(conn, project_id)
            rows = rows_to_dicts(
                conn.execute(
                    """
                    select c.job_type,
                           c.color,
                           c.type_comment,
                           c.visible,
                           count(m.job_nm) as job_count
                    from job_type_color c
                    left join job_metadata m
                      on m.project_id = c.project_id
                     and m.job_type = c.job_type
                    where c.project_id = ?
                    group by c.job_type, c.color, c.type_comment, c.visible
                    order by c.job_type
                    """,
                    (project_id,),
                )
            )
            return jsonify({"types": rows})
        finally:
            conn.close()

    @app.put("/api/projects/<int:project_id>/types")
    def update_project_types(project_id: int):
        payload = request.get_json(force=True)
        colors = payload.get("colors") or []
        conn = connect(app.config["DB_PATH"])
        try:
            with conn:
                get_project(conn, project_id)
                for item in colors:
                    job_type = str(item.get("job_type") or "").strip()
                    color = str(item.get("color") or "").strip()
                    type_comment = str(item.get("type_comment") or "").strip()
                    visible = 1 if item.get("visible", True) else 0
                    if not job_type or not color:
                        continue
                    conn.execute(
                        """
                        insert into job_type_color (project_id, job_type, color, type_comment, visible, updated_at)
                        values (?, ?, ?, ?, ?, current_timestamp)
                        on conflict(project_id, job_type) do update set
                            color = excluded.color,
                            type_comment = excluded.type_comment,
                            visible = excluded.visible,
                            updated_at = current_timestamp
                        """,
                        (project_id, job_type, color, type_comment, visible),
                    )
            return jsonify({"ok": True})
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 404
        finally:
            conn.close()

    @app.post("/api/projects/<int:project_id>/layout/save-batch")
    def save_layout_batch(project_id: int):
        payload = request.get_json(force=True)
        positions = payload.get("positions") or []
        conn = connect(app.config["DB_PATH"])
        try:
            with conn:
                get_project(conn, project_id)
                for item in positions:
                    job_nm = str(item.get("job_nm") or "").strip()
                    if not job_nm:
                        continue
                    x = float(item.get("x"))
                    y = float(item.get("y"))
                    if abs(x) > 500000 or abs(y) > 500000:
                        return jsonify({"error": "节点坐标异常，请放弃调整后重新拖动"}), 400
                    save_position(conn, project_id, job_nm, x, y)
            return jsonify({"ok": True, "saved": len(positions)})
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 404
        finally:
            conn.close()

    @app.post("/api/projects/<int:project_id>/layout/recompute")
    def recompute(project_id: int):
        payload = request.get_json(force=True)
        clear_pinned = bool(payload.get("clear_pinned", False))
        layout_direction = "tb" if payload.get("layout_direction") == "tb" else "lr"
        merge_equivalent = bool(payload.get("merge_equivalent", False))
        conn = connect(app.config["DB_PATH"])
        try:
            with conn:
                get_project(conn, project_id)
                errors = validate_project(conn, project_id)
                if errors:
                    raise GraphValidationError(errors)
                recompute_layout(
                    conn,
                    project_id,
                    clear_pinned=clear_pinned,
                    layout_direction=layout_direction,
                    merge_equivalent=merge_equivalent,
                )
            return jsonify({"ok": True})
        except GraphValidationError as exc:
            return jsonify({"error": str(exc), "errors": exc.errors}), 400
        except LayoutEngineError as exc:
            return jsonify({"error": f"布局计算失败：{exc}"}), 500
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 404
        finally:
            conn.close()

    @app.get("/api/projects/<int:project_id>/export/full.svg")
    def export_project(project_id: int):
        conn = connect(app.config["DB_PATH"])
        try:
            include_redundant = request.args.get("include_redundant") == "1"
            with conn:
                project = get_project(conn, project_id)
                analyze_redundant_edges(conn, project_id)
                svg = export_svg(conn, project_id, include_redundant=include_redundant)
                name = project["name"]
        finally:
            conn.close()
        return send_file(
            io.BytesIO(svg.encode("utf-8")),
            as_attachment=True,
            download_name=timestamp_name(name),
            mimetype="image/svg+xml",
        )

    @app.get("/api/projects/<int:project_id>/export/config.xlsx")
    def export_project_excel_endpoint(project_id: int):
        conn = connect(app.config["DB_PATH"])
        try:
            project = get_project(conn, project_id)
            payload = export_project_excel(conn, project_id)
            name = project["name"]
        finally:
            conn.close()
        return send_file(
            io.BytesIO(payload),
            as_attachment=True,
            download_name=excel_export_name(name),
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    return app
