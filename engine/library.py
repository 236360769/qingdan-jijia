# -*- coding: utf-8 -*-
"""Demo bill/quota library and Excel library import."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path

DEMO_LIBRARY = {
    "name": "演示库",
    "demo": True,
    "bills": [
        {"code": "010101001", "name": "平整场地", "unit": "m2", "spec": "土壤类别：综合；弃土运距：自行考虑", "chapter": "土石方工程"},
        {"code": "010401001", "name": "砖基础", "unit": "m3", "spec": "砖品种、规格：MU10 标准砖；砂浆：M10 水泥砂浆", "chapter": "砌筑工程"},
        {"code": "010502001", "name": "矩形柱", "unit": "m3", "spec": "混凝土种类：商品混凝土；强度等级：C30", "chapter": "混凝土工程"},
        {"code": "011101001", "name": "水泥砂浆楼地面", "unit": "m2", "spec": "找平层厚度：20mm；砂浆配合比：1:2.5", "chapter": "楼地面工程"},
    ],
    "norms": [
        {"code": "1-1", "name": "平整场地", "unit": "m2", "chapter": "土石方工程"},
        {"code": "4-1", "name": "砖基础 水泥砂浆 M10", "unit": "m3", "chapter": "砌筑工程"},
        {"code": "5-1", "name": "矩形柱 C30", "unit": "m3", "chapter": "混凝土工程"},
        {"code": "11-1", "name": "水泥砂浆楼地面 20mm", "unit": "m2", "chapter": "楼地面工程"},
    ],
    "contents": [
        {"norm": "1-1", "res": "R001", "usage": 0.045},
        {"norm": "1-1", "res": "J001", "usage": 0.002},
        {"norm": "4-1", "res": "R001", "usage": 1.25},
        {"norm": "4-1", "res": "C001", "usage": 5.24},
        {"norm": "4-1", "res": "C002", "usage": 0.236},
        {"norm": "5-1", "res": "R001", "usage": 1.80},
        {"norm": "5-1", "res": "C003", "usage": 1.015},
        {"norm": "5-1", "res": "J002", "usage": 0.062},
        {"norm": "11-1", "res": "R001", "usage": 0.12},
        {"norm": "11-1", "res": "C002", "usage": 0.0202},
    ],
    "resources": [
        {"code": "R001", "name": "综合人工", "spec": "", "unit": "工日", "price": 135.0, "kind": "人工"},
        {"code": "C001", "name": "标准砖", "spec": "240×115×53", "unit": "百块", "price": 48.0, "kind": "材料"},
        {"code": "C002", "name": "水泥砂浆", "spec": "M10", "unit": "m3", "price": 320.0, "kind": "材料"},
        {"code": "C003", "name": "商品混凝土", "spec": "C30", "unit": "m3", "price": 465.0, "kind": "材料"},
        {"code": "J001", "name": "电动夯实机", "spec": "", "unit": "台班", "price": 28.0, "kind": "机械"},
        {"code": "J002", "name": "混凝土振捣器", "spec": "", "unit": "台班", "price": 16.0, "kind": "机械"},
    ],
}

SHEETS = {
    "清单库": ["编码", "名称", "单位", "项目特征", "章节"],
    "定额库": ["编码", "名称", "单位", "章节"],
    "定额人材机含量": ["定额编码", "人材机编码", "含量"],
    "人材机库": ["编码", "名称", "规格", "单位", "单价", "类别"],
}


def demo_library():
    return deepcopy(DEMO_LIBRARY)


def _cell(row, idx):
    if idx >= len(row) or row[idx] is None:
        return ""
    return str(row[idx]).strip()


def import_library_xlsx(path: str | Path) -> dict:
    import openpyxl

    wb = openpyxl.load_workbook(path, data_only=True)
    try:
        return _import_library_workbook(path, wb)
    finally:
        wb.close()


def _import_library_workbook(path, wb) -> dict:
    missing = [name for name in SHEETS if name not in wb.sheetnames]
    if missing:
        raise ValueError("缺少工作表: " + "、".join(missing))

    def rows_of(name):
        ws = wb[name]
        headers = [_cell([c.value for c in next(ws.iter_rows(min_row=1, max_row=1))], i)
                   for i in range(len(SHEETS[name]))]
        if headers != SHEETS[name]:
            raise ValueError("%s 表头应为: %s" % (name, "、".join(SHEETS[name])))
        out = []
        for ridx, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
            values = list(row or [])
            if not any(v not in (None, "") for v in values):
                continue
            out.append((ridx, values))
        return out

    bills, norms, contents, resources = [], [], [], []
    seen = set()
    for ridx, values in rows_of("清单库"):
        code = _cell(values, 0)
        if not code or not _cell(values, 1):
            raise ValueError("清单库第 %d 行缺少编码或名称" % ridx)
        if code in seen:
            raise ValueError("清单库第 %d 行编码重复: %s" % (ridx, code))
        seen.add(code)
        bills.append({"code": code, "name": _cell(values, 1), "unit": _cell(values, 2),
                      "spec": _cell(values, 3), "chapter": _cell(values, 4) or "未分类"})
    seen = set()
    for ridx, values in rows_of("定额库"):
        code = _cell(values, 0)
        if not code or not _cell(values, 1):
            raise ValueError("定额库第 %d 行缺少编码或名称" % ridx)
        if code in seen:
            raise ValueError("定额库第 %d 行编码重复: %s" % (ridx, code))
        seen.add(code)
        norms.append({"code": code, "name": _cell(values, 1), "unit": _cell(values, 2),
                      "chapter": _cell(values, 3) or "未分类"})
    for ridx, values in rows_of("定额人材机含量"):
        norm, res = _cell(values, 0), _cell(values, 1)
        if not norm or not res:
            raise ValueError("定额人材机含量第 %d 行缺少定额编码或人材机编码" % ridx)
        try:
            usage = float(values[2])
        except (TypeError, ValueError, IndexError):
            raise ValueError("定额人材机含量第 %d 行含量不是数字" % ridx)
        contents.append({"norm": norm, "res": res, "usage": usage})
    seen = set()
    for ridx, values in rows_of("人材机库"):
        code = _cell(values, 0)
        if not code or not _cell(values, 1):
            raise ValueError("人材机库第 %d 行缺少编码或名称" % ridx)
        if code in seen:
            raise ValueError("人材机库第 %d 行编码重复: %s" % (ridx, code))
        seen.add(code)
        try:
            price = float(values[4] or 0)
        except (TypeError, ValueError, IndexError):
            raise ValueError("人材机库第 %d 行单价不是数字" % ridx)
        resources.append({"code": code, "name": _cell(values, 1), "spec": _cell(values, 2),
                          "unit": _cell(values, 3), "price": price, "kind": _cell(values, 5) or "材料"})
    return {"name": Path(path).stem, "demo": False, "bills": bills, "norms": norms,
            "contents": contents, "resources": resources}


def write_library_template(path: str | Path):
    import openpyxl
    wb = openpyxl.Workbook()
    first = True
    lib = demo_library()
    mapping = {
        "清单库": [[b["code"], b["name"], b["unit"], b["spec"], b["chapter"]] for b in lib["bills"]],
        "定额库": [[n["code"], n["name"], n["unit"], n["chapter"]] for n in lib["norms"]],
        "定额人材机含量": [[c["norm"], c["res"], c["usage"]] for c in lib["contents"]],
        "人材机库": [[r["code"], r["name"], r["spec"], r["unit"], r["price"], r["kind"]] for r in lib["resources"]],
    }
    for name, headers in SHEETS.items():
        ws = wb.active if first else wb.create_sheet(name)
        if first:
            ws.title = name
            first = False
        ws.append(headers)
        for row in mapping[name]:
            ws.append(row)
    wb.save(path)
