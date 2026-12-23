# -*- coding: utf-8 -*-
"""Import a tender bill workbook into a pricing project."""
from __future__ import annotations

import re
from pathlib import Path

from project_io import new_project, safe_label

MAX_ROWS = 80000
CODE_RE = re.compile(r"^[0-9][0-9A-Za-z.\-]{4,}$")

HEADERS = {
    "code": ("项目编码", "清单编码", "编码"),
    "name": ("项目名称", "清单名称", "名称"),
    "spec": ("项目特征描述", "项目特征", "特征"),
    "unit": ("计量单位", "单位"),
    "qty": ("工程量", "数量"),
}


def _text(value):
    if value is None:
        return ""
    return str(value).replace("\n", "").strip()


def _header_map(row):
    found = {}
    for idx, value in enumerate(row):
        text = _text(value)
        if not text:
            continue
        for key, aliases in HEADERS.items():
            if key not in found and text in aliases:
                found[key] = idx
    if {"code", "name", "qty"} <= set(found):
        return found
    return None


def _number(value):
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).replace(",", "").strip()
    try:
        return float(text)
    except ValueError:
        return None


def _unit_name(rows, fallback):
    for row in rows[:8]:
        for value in row:
            text = _text(value)
            if text.startswith("工程名称"):
                name = text.split("：", 1)[-1].split(":", 1)[-1].strip()
                if name:
                    return safe_label(name, fallback)
    return safe_label(fallback, "单位工程")


def _project_name(rows, fallback):
    for row in rows[:6]:
        for value in row:
            text = _text(value)
            if text.startswith("标段"):
                name = text.split("：", 1)[-1].split(":", 1)[-1].strip()
                if name:
                    return safe_label(name, fallback)
    return safe_label(fallback, "导入工程")


def read_bill_workbook(path: str | Path):
    import openpyxl

    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    try:
        return _read_bill_workbook(path, wb)
    finally:
        wb.close()


def _read_bill_workbook(path, wb):
    units = []
    project_name = ""
    scanned = 0
    titles = [sheet.title for sheet in wb.worksheets]
    prefer_section = any(("F-15-1" in title or "分部分项" in title) for title in titles)
    for sheet in wb.worksheets:
        if "措施" in sheet.title or "F-15-2" in sheet.title:
            continue
        if prefer_section and "F-15-1" not in sheet.title and "分部分项" not in sheet.title:
            continue
        rows = []
        for row in sheet.iter_rows(values_only=True):
            rows.append(list(row or []))
            scanned += 1
            if scanned > MAX_ROWS:
                raise ValueError("清单表超过 %d 行，已停止导入" % MAX_ROWS)
        header_at = None
        mapping = None
        for idx, row in enumerate(rows[:20]):
            mapping = _header_map(row)
            if mapping:
                header_at = idx
                break
        if mapping is None:
            continue
        if not project_name:
            project_name = _project_name(rows, Path(path).stem)
        chapter = "分部分项"
        items = []
        chapters = []
        chapter_map = {}

        def ensure(name):
            if name not in chapter_map:
                node = {"id": "C%d" % (len(chapters) + 1), "name": name, "items": []}
                chapters.append(node)
                chapter_map[name] = node
            return chapter_map[name]

        for row in rows[header_at + 1:]:
            code = _text(row[mapping["code"]] if mapping["code"] < len(row) else "")
            name = _text(row[mapping["name"]] if mapping["name"] < len(row) else "")
            qty = _number(row[mapping["qty"]] if mapping["qty"] < len(row) else None)
            if not code and name and qty is None:
                if name not in ("合计", "本页小计", "分部小计"):
                    chapter = name
                continue
            if not CODE_RE.match(code) or not name:
                continue
            if qty is None:
                qty = 0.0
            if qty < 0:
                raise ValueError("工程量不能为负数")
            spec_idx = mapping.get("spec")
            unit_idx = mapping.get("unit")
            spec = _text(row[spec_idx]) if spec_idx is not None and spec_idx < len(row) else ""
            unit = _text(row[unit_idx]) if unit_idx is not None and unit_idx < len(row) else ""
            ensure(chapter)["items"].append({
                "code": code,
                "name": name,
                "spec": spec,
                "unit": unit,
                "qty": qty,
            })
            items.append(code)
        if items:
            name = _unit_name(rows, sheet.title)
            if sheet.title.rstrip().endswith("_1") and not name.endswith("(2)"):
                name = safe_label(name + "(2)", name)
            if any(unit["name"] == name for unit in units):
                name = safe_label("%s %s" % (name, sheet.title[-8:]), name)
            units.append({"name": name, "chapters": chapters})
    if not units:
        raise ValueError("没有找到清单表。表头需要包含项目编码、项目名称和工程量。")
    return project_name or safe_label(Path(path).stem, "导入工程"), units


def project_from_bill_workbook(path: str | Path):
    name, units = read_bill_workbook(path)
    project = new_project(name, "")
    built = []
    seq = 1
    for spec in units:
        unit = project["units"][0] if not built else None
        if unit is None:
            from project_io import _blank_unit
            unit = _blank_unit(spec["name"], "GSPFiles/GBQ_%d.GSP" % (len(built) + 1))
        unit["name"] = spec["name"]
        unit["id"] = "GSPFiles/GBQ_%d.GSP" % (len(built) + 1)
        unit["member"] = unit["id"]
        chapters = []
        for chapter in spec["chapters"]:
            items = []
            for item in chapter["items"]:
                items.append({
                    "id": "I%d" % seq,
                    "code": item["code"],
                    "name": item["name"],
                    "spec": item["spec"],
                    "unit": item["unit"],
                    "qty": item["qty"],
                    "rate": 0,
                    "amount": 0,
                    "norms": [],
                })
                seq += 1
            chapters.append({"id": chapter["id"], "name": chapter["name"], "items": items})
        unit["chapters"] = chapters or [{"id": "C1", "name": "分部分项", "items": []}]
        built.append(unit)
    project["units"] = built
    project["sourceName"] = Path(path).name
    project["format"] = "GBQ7"
    from pricing import recalc
    return recalc(project)
