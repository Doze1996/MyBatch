from __future__ import annotations

import argparse
import sys

from batchflow.api import create_app
from batchflow.config import DEFAULT_DB_PATH
from batchflow.desktop import run_desktop
from batchflow.importer import import_file
from batchflow.server import LocalServer


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Batch task flow viewer")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--db", default=str(DEFAULT_DB_PATH))
    parser.add_argument("--web-only", action="store_true")
    parser.add_argument("--import-file", default="")
    parser.add_argument("--project", default="test")
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    if args.import_file:
        result = import_file(args.import_file, args.project, args.db)
        print(
            f"Imported {result.job_count} jobs and {result.edge_count} dependencies "
            f"for project {result.project_name}."
        )
        for warning in result.warnings:
            print(f"Warning: {warning['message']}")
        return 0

    app = create_app(args.db)
    server = LocalServer(app, args.host, args.port)
    server.start()

    url = server.url
    if args.web_only:
        print(f"BatchFlowViewer is running at {url}")
        try:
            server.wait()
        except KeyboardInterrupt:
            server.stop()
        return 0

    run_desktop(url, server.stop)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
