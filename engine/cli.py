#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""JSON command line for the pricing workbench."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from export_book import export_workbooks  # noqa: E402
from library import demo_library, import_library_xlsx, write_library_template  # noqa: E402
from project_io import (  # noqa: E402
    dump_project, load_project, mutate, new_project, project_from_gbq7,
    public_project, save_gbq7,
)


def session_paths(session: Path):
    session.mkdir(parents=True, exist_ok=True)
    return session / "project.json", session / "library.json", session / "source.GBQ7"


def load_state(session: Path):
    project_path, library_path, source_path = session_paths(session)
    project = load_project(project_path) if project_path.exists() else None
    library = json.loads(library_path.read_text(encoding="utf-8")) if library_path.exists() else demo_library()
    return project, library, project_path, library_path, source_path


def reply(payload, code=0):
    sys.stdout.write(json.dumps(payload, ensure_ascii=False))
    return code


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("command")
    ap.add_argument("--session", required=True)
    ap.add_argument("--file")
    ap.add_argument("--name")
    ap.add_argument("--code")
    ap.add_argument("--action")
    ap.add_argument("--out")
    args = ap.parse_args(argv)
    session = Path(args.session)
    project, library, project_path, library_path, source_path = load_state(session)
    try:
        if args.command == "new":
            project = new_project(args.name or "新建工程", args.code or "GC-001")
            dump_project(project, project_path)
            library_path.write_text(json.dumps(library, ensure_ascii=False), encoding="utf-8")
            if source_path.exists():
                source_path.unlink()
            return reply({"ok": True, "project": public_project(project), "library": _lib_public(library)})
        if args.command == "open":
            src = Path(args.file)
            project = project_from_gbq7(src)
            source_path.write_bytes(src.read_bytes())
            dump_project(project, project_path)
            library_path.write_text(json.dumps(library, ensure_ascii=False), encoding="utf-8")
            return reply({"ok": True, "project": public_project(project), "library": _lib_public(library)})
        if args.command == "get":
            if not project:
                return reply({"ok": True, "project": None, "library": _lib_public(library)})
            return reply({"ok": True, "project": public_project(project), "library": _lib_public(library)})
        if args.command == "mutate":
            if not project:
                raise ValueError("请先新建或打开工程")
            action = json.loads(args.action or "{}")
            project = mutate(project, library, action)
            dump_project(project, project_path)
            return reply({"ok": True, "project": public_project(project), "library": _lib_public(library)})
        if args.command == "import-library":
            library = import_library_xlsx(args.file)
            library_path.write_text(json.dumps(library, ensure_ascii=False), encoding="utf-8")
            if project:
                project["libraryName"] = library["name"]
                dump_project(project, project_path)
            return reply({"ok": True, "project": public_project(project) if project else None, "library": _lib_public(library)})
        if args.command == "library-template":
            write_library_template(args.out)
            return reply({"ok": True, "path": args.out})
        if args.command == "export":
            if not project:
                raise ValueError("请先新建或打开工程")
            report, data = export_workbooks(project, Path(args.out))
            return reply({"ok": True, "report": str(report), "data": str(data)})
        if args.command == "save":
            if not project:
                raise ValueError("请先新建或打开工程")
            dest = Path(args.out)
            save_gbq7(project, dest, source_path if source_path.exists() else None)
            return reply({"ok": True, "path": str(dest)})
        raise ValueError("未知命令")
    except Exception as exc:  # noqa: BLE001
        return reply({"ok": False, "error": str(exc)}, 1)


def _lib_public(library):
    return {
        "name": library.get("name"),
        "demo": bool(library.get("demo")),
        "bills": library.get("bills") or [],
        "norms": library.get("norms") or [],
        "resources": library.get("resources") or [],
    }


if __name__ == "__main__":
    raise SystemExit(main())
