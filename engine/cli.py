#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""JSON command line for the pricing workbench."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _engine_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


_configure_stdio()
sys.path.insert(0, str(_engine_dir()))

from bill_import import project_from_bill_workbook  # noqa: E402
from export_book import export_workbooks  # noqa: E402
from library import demo_library, import_library_xlsx, write_library_template  # noqa: E402
from project_io import (  # noqa: E402
    dump_project, load_project, mutate, new_project, project_from_gbq7,
    public_project, reuse_pricing, save_gbq7,
)

HISTORY_LIMIT = 12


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
    ap.add_argument("--action-file")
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
            _clear_history(session)
            return reply(_with_history(session, {"ok": True, "project": public_project(project), "library": _lib_public(library)}))
        if args.command == "open":
            src = Path(args.file)
            project = project_from_gbq7(src)
            source_path.write_bytes(src.read_bytes())
            dump_project(project, project_path)
            library_path.write_text(json.dumps(library, ensure_ascii=False), encoding="utf-8")
            _clear_history(session)
            return reply(_with_history(session, {"ok": True, "project": public_project(project), "library": _lib_public(library)}))
        if args.command == "get":
            if not project:
                return reply(_with_history(session, {"ok": True, "project": None, "library": _lib_public(library)}))
            return reply(_with_history(session, {"ok": True, "project": public_project(project), "library": _lib_public(library)}))
        if args.command == "mutate":
            if not project:
                raise ValueError("请先新建或打开工程")
            if args.action_file:
                action_path = Path(args.action_file).resolve()
                if action_path.parent != session.resolve() or not action_path.is_file():
                    raise ValueError("操作文件无效")
                action = json.loads(action_path.read_text(encoding="utf-8"))
            else:
                action = json.loads(args.action or "{}")
            _push_undo(session, project_path)
            try:
                project = mutate(project, library, action)
            except Exception:
                _restore_failed(session, project_path)
                raise
            dump_project(project, project_path)
            return reply(_with_history(session, {"ok": True, "project": public_project(project), "library": _lib_public(library)}))
        if args.command in ("undo", "redo"):
            project = _restore(session, project_path, args.command)
            return reply(_with_history(session, {"ok": True, "project": public_project(project), "library": _lib_public(library)}))
        if args.command == "import-bills":
            project = project_from_bill_workbook(args.file)
            if source_path.exists():
                source_path.unlink()
            dump_project(project, project_path)
            library_path.write_text(json.dumps(library, ensure_ascii=False), encoding="utf-8")
            _clear_history(session)
            return reply(_with_history(session, {"ok": True, "project": public_project(project), "library": _lib_public(library)}))
        if args.command == "reuse-file":
            if not project:
                raise ValueError("请先新建或打开工程")
            _push_undo(session, project_path)
            try:
                source = project_from_gbq7(Path(args.file))
                project = reuse_pricing(project, source)
            except Exception:
                _restore_failed(session, project_path)
                raise
            dump_project(project, project_path)
            return reply(_with_history(session, {
                "ok": True, "project": public_project(project), "library": _lib_public(library),
                "reuseCount": project.get("reuseCount") or 0,
            }))
        if args.command == "import-library":
            library = import_library_xlsx(args.file)
            library_path.write_text(json.dumps(library, ensure_ascii=False), encoding="utf-8")
            if project:
                project["libraryName"] = library["name"]
                dump_project(project, project_path)
            return reply(_with_history(session, {"ok": True, "project": public_project(project) if project else None, "library": _lib_public(library)}))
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


def _history(session: Path):
    folder = session / "history"
    folder.mkdir(parents=True, exist_ok=True)
    state_path = folder / "state.json"
    if state_path.exists():
        state = json.loads(state_path.read_text(encoding="utf-8"))
    else:
        state = {"undo": [], "redo": [], "seq": 0}
    return folder, state_path, state


def _save_history(state_path, state):
    state_path.write_text(json.dumps(state), encoding="utf-8")


def _push_undo(session: Path, project_path: Path):
    if not project_path.exists():
        return
    folder, state_path, state = _history(session)
    state["seq"] = int(state.get("seq") or 0) + 1
    name = "h%d.json" % state["seq"]
    (folder / name).write_text(project_path.read_text(encoding="utf-8"), encoding="utf-8")
    state["undo"].append(name)
    dropped = state["undo"][:-HISTORY_LIMIT]
    state["undo"] = state["undo"][-HISTORY_LIMIT:]
    for old in dropped:
        (folder / old).unlink(missing_ok=True)
    for old in state["redo"]:
        (folder / old).unlink(missing_ok=True)
    state["redo"] = []
    _save_history(state_path, state)


def _clear_history(session: Path):
    folder, state_path, state = _history(session)
    for name in state["undo"] + state["redo"]:
        (folder / name).unlink(missing_ok=True)
    _save_history(state_path, {"undo": [], "redo": []})


def _restore(session: Path, project_path: Path, direction: str):
    folder, state_path, state = _history(session)
    stack = state[direction]
    if not stack:
        raise ValueError("没有可%s的操作" % ("撤销" if direction == "undo" else "重做"))
    other = "redo" if direction == "undo" else "undo"
    if project_path.exists():
        state["seq"] = int(state.get("seq") or 0) + 1
        name = "h%d.json" % state["seq"]
        (folder / name).write_text(project_path.read_text(encoding="utf-8"), encoding="utf-8")
        state[other].append(name)
    name = stack.pop()
    project_path.write_text((folder / name).read_text(encoding="utf-8"), encoding="utf-8")
    (folder / name).unlink(missing_ok=True)
    _save_history(state_path, state)
    return load_project(project_path)


def _with_history(session: Path, payload: dict):
    _folder, _state_path, state = _history(session)
    payload["canUndo"] = bool(state["undo"])
    payload["canRedo"] = bool(state["redo"])
    return payload


def _restore_failed(session: Path, project_path: Path):
    folder, state_path, state = _history(session)
    if not state["undo"]:
        return
    name = state["undo"].pop()
    project_path.write_text((folder / name).read_text(encoding="utf-8"), encoding="utf-8")
    (folder / name).unlink(missing_ok=True)
    _save_history(state_path, state)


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
