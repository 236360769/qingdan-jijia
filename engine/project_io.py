# -*- coding: utf-8 -*-
"""Create, open, edit and save GBQ7 pricing projects."""
from __future__ import annotations

import json
import zipfile
from copy import deepcopy
from pathlib import Path

from gbq_native import NativeReadError, inspect_zip, read_gbq7, read_member
from gbq_model import Model
from gsp_writer import GSPWriteError, write_gsp
from checks import project_checks
from library import demo_library
from pricing import attach_norm, apply_library_price, recalc

ENGINE = Path(__file__).resolve().parent


def _field(name, dtype, kind=0):
    return {"name": name, "caption": name, "kind": kind, "data_type": dtype,
            "type_flag": 0, "base_attributes": ["", name, "", "", ""]}


def _blank_unit(name, member):
    return {
        "id": member,
        "name": name,
        "member": member,
        "vatRatio": 9,
        "overheadRatio": 0,
        "profitRatio": 0,
        "chapters": [],
        "measures": [
            {"id": "M0", "kind": "title", "code": "", "name": "措施项目", "style": "", "qty": 0, "rate": 0, "ratio": 0, "amount": 0},
            {"id": "M1", "kind": "item", "code": "011707001", "name": "安全文明施工", "style": "rate",
             "base": "A", "ratio": 3.5, "qty": 0, "rate": 0, "amount": 0, "safe": True},
            {"id": "M2", "kind": "item", "code": "011701001", "name": "脚手架", "style": "qty",
             "qty": 1, "rate": 0, "ratio": 0, "amount": 0, "safe": False},
        ],
        "others": [
            {"id": "O1", "name": "暂列金额", "amount": 0, "notSum": False, "remark": ""},
            {"id": "O2", "name": "专业工程暂估价", "amount": 0, "notSum": False, "remark": ""},
            {"id": "O3", "name": "计日工", "amount": 0, "notSum": False, "remark": ""},
            {"id": "O4", "name": "总承包服务费", "amount": 0, "notSum": False, "remark": ""},
        ],
        "resources": deepcopy(demo_library()["resources"]),
        "fees": {},
    }


def safe_label(value, fallback):
    text = str(value or "").replace("\\", " ").replace("/", " ")
    text = "".join(ch for ch in text if ch.isprintable())
    text = " ".join(text.replace("..", " ").split())
    return (text or fallback)[:80]


def new_project(name="新建工程", code="GC-001"):
    name = safe_label(name, "新建工程")
    code = safe_label(code, "GC-001")
    unit = _blank_unit("建筑工程", "GSPFiles/GBQ_1.GSP")
    chapter = {"id": "C1", "name": "土石方工程", "items": []}
    unit["chapters"].append(chapter)
    project = {
        "name": name,
        "code": code,
        "sourceName": "",
        "priced": False,
        "units": [unit],
        "libraryName": "演示库",
        "format": "GBQ7",
        "gspVersion": 21,
    }
    return recalc(project)


def _native_measure(parsed, measure_id):
    table = _native_rows(parsed, "CSXM", "MeasureItem")
    if not table or measure_id is None:
        return None
    for row in table.get("rows") or []:
        if str(row.get("MeasureItemID")) == str(measure_id):
            return row
    return None


def _norms_for_item(parsed, bqitem_id):
    norms = _native_rows(parsed, "FBFX", "NormItem")
    details = _native_rows(parsed, "FBFX", "LMMDetail")
    resources = _native_rows(parsed, "", "Resource")
    if not norms or bqitem_id is None:
        return []
    code_by_id = {row.get("ResID"): row.get("Code") for row in (resources or {}).get("rows") or []}
    lines = {}
    for row in (details or {}).get("rows") or []:
        lines.setdefault(row.get("NormItemID"), []).append({
            "code": code_by_id.get(row.get("ResID")) or "",
            "usage": float(row.get("Usage") or 0),
        })
    out = []
    for row in norms.get("rows") or []:
        if str(row.get("BQItemID")) != str(bqitem_id) or not row.get("Code"):
            continue
        resources_of = [line for line in lines.get(row.get("NormItemID"), []) if line["code"]]
        out.append({
            "id": str(row.get("NormItemID")),
            "code": row.get("Code") or "",
            "name": row.get("Description") or "",
            "unit": row.get("Unit") or "",
            "qty": float(row.get("Quantity") or 0),
            "rate": float(row.get("Rate") or 0),
            "amount": float(row.get("Amount") or 0),
            "resources": resources_of,
        })
    return out


def _native_rows(parsed, ns, table):
    for t in parsed.get("tables") or []:
        if t.get("database") == "BusinessDB" and (t.get("namespace") or "") == ns and t.get("name") == table:
            return t
    return None


def project_from_gbq7(path: Path) -> dict:
    native = read_gbq7(path)
    if native["errors"]:
        text = str(native["errors"][0])
        if "version 11" in text or "model version 11" in text:
            raise NativeReadError("这份 GBQ6 的内部模型是第 11 版，当前能打开第 19、20、21 版。较新的 GBQ6 可以打开，这一份还不行。")
        raise NativeReadError("解析未完整: %s" % native["errors"][0])
    model = Model(native["parsed"], native)
    units = []
    for u in model.units:
        parsed = native["parsed"][u["member"]]
        unit = _blank_unit(u["name"], u["member"])
        unit["resources"] = []
        for r in u.get("resources") or []:
            if not r.get("code"):
                continue
            unit["resources"].append({
                "code": r.get("code"),
                "name": r.get("desc") or r.get("code"),
                "spec": "",
                "unit": r.get("unit") or "",
                "price": float(r.get("market_rate") or r.get("budget_rate") or 0),
                "kind": _kind_name(r.get("cost_type")),
                "qty": float(r.get("quantity") or 0),
            })
        if not unit["resources"]:
            unit["resources"] = deepcopy(demo_library()["resources"])
        chapters = []
        chapter_map = {}
        for ch in u.get("chapters") or []:
            node = {"id": str(ch["id"]), "name": ch.get("desc") or "分部", "items": []}
            chapters.append(node)
            chapter_map[ch["id"]] = node
        if not chapters:
            chapters = [{"id": "C1", "name": "分部分项", "items": []}]
        raw_items = {str(r.get("BQItemID")): r for r in ((_native_rows(parsed, "FBFX", "BQItem") or {}).get("rows") or [])}
        for item in u.get("items") or []:
            node = chapter_map.get(item.get("title_id")) or chapters[0]
            raw = raw_items.get(str(item.get("bqitem_id"))) or {}
            node["items"].append({
                "id": str(item.get("bqitem_id")),
                "code": item.get("code") or "",
                "name": item.get("description") or "",
                "spec": item.get("spec") or "",
                "unit": item.get("unit") or "",
                "qty": item.get("quantity") or 0,
                "rate": float(raw.get("Rate") or 0),
                "amount": float(raw.get("Amount") or 0),
                "norms": _norms_for_item(parsed, item.get("bqitem_id")),
            })
        unit["chapters"] = chapters
        measures = []
        for m in (u.get("measures") or {}).get("rows") or []:
            measures.append({
                "id": str(m.get("id") or m.get("seq")),
                "kind": "title" if m.get("kind") == "title" else "item",
                "code": m.get("code") or "",
                "name": m.get("name") or "",
                "style": "" if m.get("kind") == "title" else ("rate" if m.get("esti_style") == 1 else "qty"),
                "base": "A",
                "ratio": float(m.get("rate") or 0),
                "qty": float(m.get("quantity") or 0),
                "rate": float((_native_measure(parsed, m.get("id")) or {}).get("Rate") or 0),
                "amount": float((_native_measure(parsed, m.get("id")) or {}).get("Amount") or 0),
                "safe": "安全" in (m.get("name") or ""),
            })
        if measures:
            unit["measures"] = measures
        others = []
        for o in u.get("other_items") or []:
            if o.get("hidden"):
                continue
            others.append({
                "id": str(o.get("other_item_id")),
                "name": o.get("name") or "",
                "amount": float(o.get("amount") or 0),
                "notSum": bool(o.get("not_sum")),
                "remark": o.get("remark") or "",
            })
        if others:
            unit["others"] = others
        vat = u.get("vat") or {}
        if vat.get("ratio") not in (None, ""):
            try:
                unit["vatRatio"] = float(vat.get("ratio"))
            except (TypeError, ValueError):
                pass
        # Keep native parse so save can rewrite the same tables.
        unit["_native"] = parsed
        units.append(unit)
    project = {
        "name": safe_label(model.project_name(), "未命名工程"),
        "code": safe_label(model.project_code(), ""),
        "sourceName": path.name,
        "sourcePath": str(path),
        "priced": False,
        "units": units,
        "libraryName": "演示库",
        "nativeMeta": native.get("metadata") or {},
        "format": "GBQ6" if path.suffix.lower() == ".gbq6" else "GBQ7",
        "gspVersion": next((item.get("coverage", {}).get("model_version") for item in native["parsed"].values()), 21),
        "_bid": native["parsed"].get("GSPFiles/Bid.GSP"),
    }
    return recalc(project)


def _set_row_fields(table, match, updates):
    if not table:
        return
    names = {f["name"] for f in table.get("schema") or []}
    for row in table["rows"]:
        if match(row):
            for key, value in updates.items():
                if key in names:
                    row[key] = value
            return


def sync_native(project):
    """Write edited business values back into cached native tables when present."""
    for unit in project["units"]:
        parsed = unit.get("_native")
        if not parsed:
            continue
        bq = _native_rows(parsed, "FBFX", "BQItem")
        for chapter in unit["chapters"]:
            for item in chapter["items"]:
                def match(row, item=item):
                    return str(row.get("BQItemID")) == str(item["id"]) or (
                        row.get("Code") == item["code"] and row.get("Description") == item["name"]
                    )
                updates = {
                    "Code": item["code"],
                    "Description": item["name"],
                    "Spec": item.get("spec") or "",
                    "Unit": item.get("unit") or "",
                    "Quantity": float(item.get("qty") or 0),
                    "Rate": float(item.get("rate") or 0),
                    "Amount": float(item.get("amount") or 0),
                }
                _set_row_fields(bq, match, updates)
        summary = _native_rows(parsed, "", "Summary")
        fees = unit.get("fees") or {}
        mapping = {"A": fees.get("section"), "B": fees.get("measure"), "C": fees.get("other"),
                   "D": fees.get("pretax"), "E": fees.get("vat"), "F": fees.get("total")}
        if summary:
            for row in summary["rows"]:
                code = row.get("CostCode")
                if code in mapping and mapping[code] is not None and "Amount" in row:
                    row["Amount"] = float(mapping[code])
        resources = _native_rows(parsed, "", "Resource")
        if resources:
            by_code = {r["code"]: r for r in unit["resources"]}
            for row in resources["rows"]:
                res = by_code.get(row.get("Code"))
                if res and "MarketRate" in row:
                    row["MarketRate"] = float(res.get("price") or 0)
        _sync_native_norms(unit, parsed)


def _blank_row(table):
    return {field["name"]: None for field in table.get("schema") or []}


def _next_native_id(rows, key):
    found = [int(row.get(key) or 0) for row in rows or [] if str(row.get(key) or "").isdigit() or isinstance(row.get(key), int)]
    return (max(found) if found else 0) + 1


def _sync_native_norms(unit, parsed):
    """Write quota rows and resource usages back into an opened GBQ unit."""
    norms_table = _native_rows(parsed, "FBFX", "NormItem")
    lmm_table = _native_rows(parsed, "FBFX", "LMMDetail")
    res_table = _native_rows(parsed, "", "Resource")
    if not norms_table or not lmm_table or not res_table:
        return
    by_code = {row.get("Code"): row for row in res_table.get("rows") or []}
    next_res = _next_native_id(res_table.get("rows"), "ResID")
    for res in unit.get("resources") or []:
        if res["code"] in by_code:
            continue
        row = _blank_row(res_table)
        row.update({
            "ResID": next_res, "Code": res["code"], "Description": res.get("name") or res["code"],
            "Spec": res.get("spec") or "", "Unit": res.get("unit") or "",
            "MarketRate": float(res.get("price") or 0),
            "CostTypeID": _cost_type_id(res.get("kind")),
        })
        res_table["rows"].append(row)
        by_code[res["code"]] = row
        next_res += 1
    existing = {str(row.get("NormItemID")): row for row in norms_table.get("rows") or []}
    next_norm = _next_native_id(norms_table.get("rows"), "NormItemID")
    next_lmm = _next_native_id(lmm_table.get("rows"), "LMMDetailID")
    norm_template = (norms_table.get("rows") or [None])[0]
    lmm_template = (lmm_table.get("rows") or [None])[0]
    norm_rows = []
    lmm_rows = []
    for chapter in unit["chapters"]:
        for item in chapter["items"]:
            bq_id = int(item["id"]) if str(item["id"]).isdigit() else item["id"]
            for norm in item.get("norms") or []:
                raw_id = str(norm.get("id") or "")
                if raw_id.isdigit() and raw_id in existing:
                    row = deepcopy(existing[raw_id])
                    norm_id = int(raw_id)
                else:
                    row = deepcopy(norm_template) if norm_template else _blank_row(norms_table)
                    norm_id = next_norm
                    next_norm += 1
                row["NormItemID"] = norm_id
                row["BQItemID"] = bq_id
                row["Code"] = norm.get("code") or ""
                row["Description"] = norm.get("name") or ""
                row["Unit"] = norm.get("unit") or ""
                row["Quantity"] = float(norm.get("qty") or 0)
                row["Rate"] = float(norm.get("rate") or 0)
                row["Amount"] = float(norm.get("amount") or 0)
                norm_rows.append(row)
                for line in norm.get("resources") or []:
                    res = by_code.get(line.get("code"))
                    if not res:
                        continue
                    detail = deepcopy(lmm_template) if lmm_template else _blank_row(lmm_table)
                    usage = float(line.get("usage") or 0)
                    detail["LMMDetailID"] = next_lmm
                    next_lmm += 1
                    detail["NormItemID"] = norm_id
                    detail["ResID"] = res.get("ResID")
                    detail["Usage"] = usage
                    detail["OriginalUsage"] = usage
                    detail["Quantity"] = usage * float(norm.get("qty") or 0)
                    lmm_rows.append(detail)
    norms_table["rows"] = norm_rows
    lmm_table["rows"] = lmm_rows


def _tables_for_unit(unit) -> dict:
    """Build a parsed-GSP-like structure for a unit created in this app."""
    bq_fields = [_field("BQItemID", 2), _field("Code", 0), _field("Description", 0), _field("Spec", 0),
                 _field("Unit", 0), _field("Quantity", 8), _field("Rate", 8), _field("Amount", 8),
                 _field("BQItemTitleID", 2)]
    rows = []
    norm_rows = []
    lmm_rows = []
    n = 1
    norm_id = 1
    lmm_id = 1
    res_ids = {r["code"]: i for i, r in enumerate(unit["resources"], 1)}
    for chapter in unit["chapters"]:
        for item in chapter["items"]:
            rows.append({
                "BQItemID": n, "Code": item["code"], "Description": item["name"], "Spec": item.get("spec") or "",
                "Unit": item.get("unit") or "", "Quantity": float(item.get("qty") or 0),
                "Rate": float(item.get("rate") or 0), "Amount": float(item.get("amount") or 0),
                "BQItemTitleID": 1,
            })
            for norm in item.get("norms") or []:
                norm_rows.append({
                    "NormItemID": norm_id, "BQItemID": n, "Code": norm.get("code") or "",
                    "Description": norm.get("name") or "", "Unit": norm.get("unit") or "",
                    "Quantity": float(norm.get("qty") or 0), "Rate": float(norm.get("rate") or 0),
                    "Amount": float(norm.get("amount") or 0),
                })
                for line in norm.get("resources") or []:
                    usage = float(line.get("usage") or 0)
                    lmm_rows.append({
                        "LMMDetailID": lmm_id, "NormItemID": norm_id, "ResID": res_ids.get(line.get("code")),
                        "Usage": usage, "OriginalUsage": usage,
                        "Quantity": usage * float(norm.get("qty") or 0),
                    })
                    lmm_id += 1
                norm_id += 1
            n += 1
    res_fields = [_field("ResID", 2), _field("Code", 0), _field("Description", 0), _field("Unit", 0),
                  _field("MarketRate", 8), _field("CostTypeID", 2)]
    res_rows = [{"ResID": i, "Code": r["code"], "Description": r["name"], "Unit": r.get("unit") or "",
                 "MarketRate": float(r.get("price") or 0), "CostTypeID": _cost_type_id(r.get("kind"))}
                for i, r in enumerate(unit["resources"], 1)]
    cost_fields = [_field("CostTypeID", 2), _field("Description", 0)]
    cost_rows = [
        {"CostTypeID": 1, "Description": "人工费"},
        {"CostTypeID": 2, "Description": "材料费"},
        {"CostTypeID": 3, "Description": "机械费"},
    ]
    norm_fields = [_field("NormItemID", 2), _field("BQItemID", 2), _field("Code", 0), _field("Description", 0),
                   _field("Unit", 0), _field("Quantity", 8), _field("Rate", 8), _field("Amount", 8)]
    lmm_fields = [_field("LMMDetailID", 2), _field("NormItemID", 2), _field("ResID", 2), _field("Usage", 8),
                  _field("OriginalUsage", 8), _field("Quantity", 8)]
    sum_fields = [_field("SummaryID", 2), _field("CostCode", 0), _field("Description", 0), _field("Amount", 8),
                  _field("CostRatio", 8)]
    fees = unit.get("fees") or {}
    sum_rows = [
        {"SummaryID": 1, "CostCode": "A", "Description": "分部分项工程费", "Amount": fees.get("section") or 0, "CostRatio": 0},
        {"SummaryID": 2, "CostCode": "B", "Description": "措施项目费", "Amount": fees.get("measure") or 0, "CostRatio": 0},
        {"SummaryID": 3, "CostCode": "C", "Description": "其他项目费", "Amount": fees.get("other") or 0, "CostRatio": 0},
        {"SummaryID": 4, "CostCode": "D", "Description": "税前工程造价", "Amount": fees.get("pretax") or 0, "CostRatio": 0},
        {"SummaryID": 5, "CostCode": "E", "Description": "增值税", "Amount": fees.get("vat") or 0, "CostRatio": unit.get("vatRatio") or 9},
        {"SummaryID": 6, "CostCode": "F", "Description": "单位工程造价", "Amount": fees.get("total") or 0, "CostRatio": 0},
    ]
    info_fields = [_field("Code", 0), _field("Content", 0), _field("Description", 0)]
    return {
        "tables": [
            {"database": "BusinessDB", "namespace": "", "name": "ProjectInfo", "schema": info_fields,
             "rows": [{"Code": "ProjName", "Content": unit["name"], "Description": "单位工程名称"}]},
            {"database": "BusinessDB", "namespace": "FBFX", "name": "BQItem", "schema": bq_fields, "rows": rows},
            {"database": "BusinessDB", "namespace": "FBFX", "name": "NormItem", "schema": norm_fields, "rows": norm_rows},
            {"database": "BusinessDB", "namespace": "FBFX", "name": "LMMDetail", "schema": lmm_fields, "rows": lmm_rows},
            {"database": "BusinessDB", "namespace": "", "name": "Resource", "schema": res_fields, "rows": res_rows},
            {"database": "BusinessDB", "namespace": "", "name": "CostTypeDict", "schema": cost_fields, "rows": cost_rows},
            {"database": "BusinessDB", "namespace": "", "name": "Summary", "schema": sum_fields, "rows": sum_rows},
        ],
        "errors": [],
        "coverage": {"status": "complete"},
    }


def _bid_parsed(project) -> dict:
    info_fields = [_field("Code", 0), _field("Content", 0), _field("Description", 0)]
    node_fields = [_field("BidNodeID", 2), _field("PID", 2), _field("NodeType", 2),
                   _field("NodeName", 0), _field("NodeCode", 0)]
    nodes = [{"BidNodeID": 0, "PID": 0, "NodeType": 0, "NodeName": project["name"], "NodeCode": project.get("code") or ""}]
    for i, unit in enumerate(project["units"], 1):
        nodes.append({"BidNodeID": i, "PID": 0, "NodeType": 2, "NodeName": unit["name"], "NodeCode": str(i)})
    return {
        "tables": [
            {"database": "BusinessDB", "namespace": "", "name": "ProjectInfo", "schema": info_fields,
             "rows": [
                 {"Code": "BidName", "Content": project["name"], "Description": "项目名称"},
                 {"Code": "BidCode", "Content": project.get("code") or "", "Description": "项目编号"},
             ]},
            {"database": "BusinessDB", "namespace": "", "name": "BidNode", "schema": node_fields, "rows": nodes},
        ],
        "errors": [],
        "coverage": {"status": "complete"},
    }


def save_gbq7(project, dest: Path, source: Path | None = None):
    sync_native(project)
    members = {}
    if source and source.is_file() and zipfile.is_zipfile(source):
        with zipfile.ZipFile(source, "r") as z:
            for info in inspect_zip(z):
                members[info.filename] = read_member(z, info)
    bid = project.get("_bid") or _bid_parsed(project)
    if not project.get("_bid"):
        bid.setdefault("coverage", {})["model_version"] = project.get("gspVersion") or 21
    members["GSPFiles/Bid.GSP"] = write_gsp(bid)
    for i, unit in enumerate(project["units"], 1):
        member = unit.get("member") or ("GSPFiles/GBQ_%d.GSP" % i)
        parsed = unit.get("_native") or _tables_for_unit(unit)
        # Drop tables the writer cannot encode only if schema missing.
        members[member] = write_gsp(parsed)
        unit["member"] = member
    file_version = "6" if project.get("format") == "GBQ6" else "7"
    overview = (
        "[General]\r\nVersion=%s\r\nSP=0\r\nRegion=\r\nDescription=%s\r\n"
        "ProjectAmount=%s\r\nGBQFileType=1\r\n"
        % (file_version, project["name"], project.get("total") or 0)
    )
    members["Overview.ini"] = overview.encode("utf-8")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for name, data in members.items():
            z.writestr(name, data)
    # Reopen and compare bill codes/quantities.
    again = project_from_gbq7(dest)
    before = [(it["code"], float(it["qty"] or 0)) for u in project["units"] for c in u["chapters"] for it in c["items"]]
    after = [(it["code"], float(it["qty"] or 0)) for u in again["units"] for c in u["chapters"] for it in c["items"]]
    if before != after:
        raise GSPWriteError("写回后清单编码或工程量与保存前不一致")
    return dest


def public_project(project):
    out = deepcopy(project)
    for unit in out["units"]:
        unit.pop("_native", None)
    out.pop("sourcePath", None)
    out.pop("_bid", None)
    out["checks"] = project_checks(project)
    out["resources"] = project_resources(project)
    return out


def project_resources(project):
    merged = {}
    for unit in project.get("units") or []:
        for res in unit.get("resources") or []:
            row = merged.get(res["code"])
            if row is None:
                row = {
                    "code": res["code"], "name": res.get("name") or "", "spec": res.get("spec") or "",
                    "unit": res.get("unit") or "", "kind": res.get("kind") or "材料",
                    "price": float(res.get("price") or 0), "qty": 0.0, "amount": 0.0,
                }
                merged[res["code"]] = row
            row["qty"] = round(row["qty"] + float(res.get("qty") or 0), 4)
            row["amount"] = round(row["amount"] + float(res.get("amount") or 0), 2)
            row["price"] = float(res.get("price") or 0)
    return sorted(merged.values(), key=lambda row: (row["kind"], row["code"]))


def _code_key(code):
    digits = "".join(ch for ch in str(code or "") if ch.isdigit())
    return digits[:9]


def reuse_pricing(project, source, item_id=None, unit_id=None):
    """Copy quota composition onto bills with the same 9-digit code."""
    donors = []
    if item_id:
        unit, chapter, item = find_item(project, unit_id, item_id)
        donors.append(item)
        targets = [project]
    else:
        targets = [project]
        for unit in source.get("units") or []:
            for chapter in unit.get("chapters") or []:
                donors.extend(chapter.get("items") or [])
    by_code = {}
    by_key = {}
    for item in donors:
        if not (item.get("norms") or float(item.get("rate") or 0)):
            continue
        by_code.setdefault(str(item.get("code") or ""), item)
        key = _code_key(item.get("code"))
        if key:
            by_key.setdefault(key, item)
    copied = 0
    for unit in project["units"]:
        for chapter in unit["chapters"]:
            for item in chapter["items"]:
                if item_id and str(item["id"]) == str(item_id):
                    continue
                if item.get("norms") or float(item.get("rate") or 0):
                    continue
                donor = by_code.get(str(item.get("code") or "")) or by_key.get(_code_key(item.get("code")))
                if not donor:
                    continue
                item["norms"] = deepcopy(donor.get("norms") or [])
                for norm in item["norms"]:
                    norm["qty"] = float(item.get("qty") or 0)
                if not item["norms"]:
                    item["rate"] = float(donor.get("rate") or 0)
                copied += 1
                for res in donor.get("_resources") or []:
                    pass
        # Reusing from another project must bring that project's market prices.
        # A new unit already has demo prices, so copying only missing codes leaves the reused rate wrong.
        source_units = (source or project).get("units") or []
        matched = next((src for src in source_units if src.get("name") == unit.get("name")), None)
        donor_resources = (matched or (source_units[0] if source_units else {})).get("resources") or []
        existing = {res["code"]: res for res in unit["resources"]}
        for res in donor_resources:
            current = existing.get(res["code"])
            if current is None:
                copied_res = deepcopy(res)
                unit["resources"].append(copied_res)
                existing[res["code"]] = copied_res
            elif source is not project and "price" in res:
                current["price"] = res["price"]
    if copied == 0:
        raise ValueError("没有找到可复用的相同编码清单")
    project["priced"] = True
    project["reuseCount"] = copied
    return recalc(project)


def _norm_of(item, norm_id):
    for norm in item.get("norms") or []:
        if str(norm.get("id")) == str(norm_id):
            return norm
    raise ValueError("未找到定额")


def _resource_kind(unit, code):
    for res in unit.get("resources") or []:
        if res.get("code") == code:
            return res.get("kind") or "材料"
    return "材料"


def _append_conversion(norm, text):
    current = (norm.get("conversion") or "").strip()
    norm["conversion"] = ("%s；%s" % (current, text)).strip("；") if current else text


def _convert_norm(unit, item, action):
    norm = _norm_of(item, action.get("normId"))
    factors = {}
    for key, label in (("laborFactor", "人工"), ("materialFactor", "材料"), ("machineFactor", "机械")):
        raw = action.get(key)
        factors[label] = 1.0 if raw in (None, "") else _number(raw, "%s系数" % label)
    if any(value <= 0 for value in factors.values()):
        raise ValueError("换算系数必须大于 0")
    changed = []
    for line in norm.get("resources") or []:
        kind_name = _resource_kind(unit, line.get("code"))
        factor = factors.get(kind_name, 1)
        if factor == 1:
            continue
        line["usage"] = round(float(line.get("usage") or 0) * factor, 6)
        changed.append(kind_name)
    if not changed:
        raise ValueError("这条定额没有可按当前系数换算的含量")
    labels = {"人工": "人工", "材料": "材料", "机械": "机械"}
    note = "，".join("%s×%g" % (labels[name], factors[name]) for name in ("人工", "材料", "机械") if factors[name] != 1)
    _append_conversion(norm, note)


def _replace_norm_resource(unit, item, library, action):
    norm = _norm_of(item, action.get("normId"))
    source = str(action.get("fromCode") or "")
    target = str(action.get("toCode") or "")
    if not source or not target or source == target:
        raise ValueError("请选择要替换的人材机和替换后的人材机")
    line = next((row for row in norm.get("resources") or [] if row.get("code") == source), None)
    if line is None:
        raise ValueError("这条定额里没有 %s" % source)
    known = {res["code"]: res for res in unit.get("resources") or []}
    if target not in known:
        incoming = next((res for res in (library.get("resources") or []) if res["code"] == target), None)
        if incoming is None:
            raise ValueError("人材机库中没有 %s" % target)
        unit.setdefault("resources", []).append(deepcopy(incoming))
    line["code"] = target
    _append_conversion(norm, "%s换%s" % (source, target))


def _kind_name(value):
    text = str(value or "")
    if "人工" in text:
        return "人工"
    if "机械" in text:
        return "机械"
    return "材料"


def _cost_type_id(kind):
    if kind == "人工":
        return 1
    if kind == "机械":
        return 3
    return 2


def _number(value, label):
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError("%s必须是数字" % label)
    if number != number or number in (float("inf"), float("-inf")):
        raise ValueError("%s必须是数字" % label)
    return number


def _next_item_id(unit):
    used = {str(item.get("id")) for chapter in unit.get("chapters") or [] for item in chapter.get("items") or []}
    seq = 1
    while ("I%d" % seq) in used or str(seq) in used:
        seq += 1
    return "I%d" % seq


def find_item(project, unit_id, item_id):
    for unit in project["units"]:
        if unit["id"] != unit_id and unit["name"] != unit_id:
            continue
        for chapter in unit["chapters"]:
            for item in chapter["items"]:
                if str(item["id"]) == str(item_id):
                    return unit, chapter, item
    raise ValueError("未找到清单项")


def mutate(project, library, action: dict):
    kind = action.get("type")
    if kind == "rename":
        project["name"] = safe_label(action.get("name") or project["name"], project["name"])
        project["code"] = safe_label(action.get("code") or project.get("code") or "", project.get("code") or "")
    elif kind == "update_item":
        unit, chapter, item = find_item(project, action["unitId"], action["itemId"])
        for key in ("code", "name", "spec", "unit"):
            if key in action:
                item[key] = action[key]
        if "qty" in action:
            item["qty"] = _number(action["qty"], "工程量")
            if item["qty"] < 0:
                raise ValueError("工程量不能为负数")
            for norm in item.get("norms") or []:
                norm["qty"] = item["qty"]
        if "rate" in action:
            item["rate"] = _number(action["rate"], "综合单价")
            if item["rate"] < 0:
                raise ValueError("综合单价不能为负数")
        project["priced"] = True
    elif kind == "add_item":
        unit = next(u for u in project["units"] if u["id"] == action["unitId"] or u["name"] == action["unitId"])
        bill = action.get("bill") or {}
        chapter_name = bill.get("chapter") or action.get("chapter")
        chapter = None
        if chapter_name:
            chapter = next((c for c in unit["chapters"] if c["name"] == chapter_name), None)
        elif action.get("chapterId"):
            chapter = next((c for c in unit["chapters"] if c["id"] == action.get("chapterId")), None)
        if chapter is None:
            chapter = {"id": "C%d" % (len(unit["chapters"]) + 1), "name": chapter_name or "新分部", "items": []}
            unit["chapters"].append(chapter)
        item = {
            "id": _next_item_id(unit),
            "code": bill.get("code") or action.get("code") or "",
            "name": bill.get("name") or action.get("name") or "新清单",
            "spec": bill.get("spec") or "",
            "unit": bill.get("unit") or "",
            "qty": _number(action.get("qty") or 0, "工程量"),
            "rate": 0, "amount": 0, "norms": [],
        }
        if item["qty"] < 0:
            raise ValueError("工程量不能为负数")
        chapter["items"].append(item)
    elif kind == "delete_item":
        unit, chapter, item = find_item(project, action["unitId"], action["itemId"])
        chapter["items"] = [x for x in chapter["items"] if x is not item]
    elif kind == "apply_norm":
        unit, chapter, item = find_item(project, action["unitId"], action["itemId"])
        norm = next((n for n in library["norms"] if n["code"] == action.get("normCode")), None)
        if norm is None:
            raise ValueError("未找到定额")
        apply_library_price(unit, library)
        attach_norm(item, norm, library, float(item.get("qty") or 0))
        project["priced"] = True
    elif kind == "delete_norm":
        unit, chapter, item = find_item(project, action["unitId"], action["itemId"])
        before = len(item.get("norms") or [])
        item["norms"] = [norm for norm in item.get("norms") or [] if str(norm.get("id")) != str(action.get("normId"))]
        if len(item["norms"]) == before:
            raise ValueError("未找到定额")
        if not item["norms"]:
            item["rate"] = 0
            item["amount"] = 0
            for key in ("labor", "material", "machine", "overhead", "profit"):
                item[key] = 0
        project["priced"] = True
    elif kind == "convert_norm":
        unit, chapter, item = find_item(project, action["unitId"], action["itemId"])
        _convert_norm(unit, item, action)
        project["priced"] = True
    elif kind == "replace_norm_resource":
        unit, chapter, item = find_item(project, action["unitId"], action["itemId"])
        _replace_norm_resource(unit, item, library, action)
        project["priced"] = True
    elif kind == "update_resource":
        unit = next(u for u in project["units"] if u["id"] == action["unitId"] or u["name"] == action["unitId"])
        for res in unit["resources"]:
            if res["code"] == action["code"]:
                price = _number(action["price"], "市场价")
                if price < 0:
                    raise ValueError("市场价不能为负数")
                res["price"] = price
        project["priced"] = True
    elif kind == "update_measure":
        unit = next(u for u in project["units"] if u["id"] == action["unitId"] or u["name"] == action["unitId"])
        for row in unit["measures"]:
            if str(row["id"]) == str(action["id"]):
                if "name" in action:
                    row["name"] = action["name"]
                for key, label in (("qty", "工程量"), ("rate", "单价"), ("ratio", "费率")):
                    if key in action:
                        value = _number(action[key], label)
                        if value < 0:
                            raise ValueError("%s不能为负数" % label)
                        row[key] = value
        project["priced"] = True
    elif kind == "update_other":
        unit = next(u for u in project["units"] if u["id"] == action["unitId"] or u["name"] == action["unitId"])
        for row in unit["others"]:
            if str(row["id"]) == str(action["id"]):
                if "amount" in action:
                    amount = _number(action["amount"], "金额")
                    if amount < 0:
                        raise ValueError("金额不能为负数")
                    row["amount"] = amount
                if "name" in action:
                    row["name"] = action["name"]
        project["priced"] = True
    elif kind == "reuse_item":
        return reuse_pricing(project, project, action.get("itemId"), action.get("unitId"))
    elif kind == "adjust_prices":
        factor = float(action.get("factor") or 0)
        if factor <= 0:
            raise ValueError("调价系数必须大于 0")
        kind_name = action.get("kind") or "全部"
        changed = 0
        for unit in project["units"]:
            for res in unit["resources"]:
                if kind_name not in ("全部", res.get("kind")):
                    continue
                res["price"] = round(float(res.get("price") or 0) * factor, 4)
                changed += 1
        if not changed:
            raise ValueError("没有可调整的人材机")
        project["priced"] = True
    elif kind == "update_project_resource":
        price = _number(action.get("price"), "市场价")
        if price < 0:
            raise ValueError("市场价不能为负数")
        found = False
        for unit in project["units"]:
            for res in unit["resources"]:
                if res["code"] == action.get("code"):
                    res["price"] = price
                    found = True
        if not found:
            raise ValueError("未找到人材机")
        project["priced"] = True
    elif kind == "update_fees":
        unit = next(u for u in project["units"] if u["id"] == action["unitId"] or u["name"] == action["unitId"])
        for key in ("vatRatio", "overheadRatio", "profitRatio"):
            if key in action:
                value = float(action[key])
                if value < 0:
                    raise ValueError("费率不能为负数")
                unit[key] = value
        project["priced"] = True
    elif kind == "add_unit":
        n = len(project["units"]) + 1
        project["units"].append(_blank_unit(action.get("name") or ("单位工程%d" % n), "GSPFiles/GBQ_%d.GSP" % n))
    else:
        raise ValueError("不支持的操作: %s" % kind)
    return recalc(project)


def dump_project(project, path: Path):
    path.write_text(json.dumps(project, ensure_ascii=False), encoding="utf-8")


def load_project(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))
