# -*- coding: utf-8 -*-
"""Compare a parsed GBQ7 model with a simplified Glodon official export xlsx.

The simplified export format has no cover sheets and no per-page repeated
headers.  It contains one project summary sheet (表E.1.1) plus, for each
exported unit project, 表C.1.1/E.1.2/E.2.1/E.3.1/E.3.4/E.4.1/E.5.1.
Sheet titles are truncated to Excel's 31-character limit.

The comparison is value based (layout/CSS style is out of scope for this
format).  It returns the same ``checks`` / ``diffs`` structure as verify.py
and can optionally write an xlsx comparison report.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
PYLIB = PACKAGE_DIR / "vendor" / "pylib"
if str(PYLIB) not in sys.path:
    sys.path.insert(0, str(PYLIB))

from gbq_model import fmt_ratio, summary_rows  # noqa: E402

SUMMARY_CODES = {
    "1": "A", "2": "B", "2.1": "B21", "2.2": "B-AQSCF", "3": "C",
    "3.1": "C1", "3.2": "C2", "3.3": "C3", "3.4": "C4",
    "3.5": "C55", "3.6": "C53", "3.7": "C54", "4": "E",
}
FORMS = ("表E.1.2", "表E.2.1", "表E.3.1", "表E.3.4", "表E.4.1", "表E.5.1")


def _s(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return re.sub(r"\r\n?", "\n", str(v)).strip()


def _num(v):
    if v in (None, ""):
        return None
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


def _rows(ws):
    return [[_s(v) for v in row] for row in ws.iter_rows(values_only=True)]


def _find_sheet(wb, form, unit_name=None):
    for ws in wb.worksheets:
        if not ws.title.startswith(form):
            continue
        if unit_name is None:
            return ws
        if "【" in ws.title:
            suffix = ws.title.split("【", 1)[1].rstrip("】").strip()
            if suffix and unit_name.startswith(suffix):
                return ws
            if suffix and suffix.startswith(unit_name):
                return ws
    return None


def _unit_key(unit_name):
    return unit_name[:4]


def is_simplified_export(path):
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True)
    try:
        names = wb.sheetnames
        return any(n.startswith("表E.1.1") for n in names) and not any(
            n.startswith("表B.1.1") for n in names)
    finally:
        wb.close()


def _add(checks, diffs, unit, form, field, native_n, ref_n, details, note=""):
    checks.append({
        "unit": unit, "form": form, "field": field,
        "native_count": native_n, "ref_count": ref_n,
        "diff_count": len(details),
        "status": "一致" if not details else "存在差异",
        "note": note or ("逐项比对一致" if not details else "见差异明细"),
    })
    for d in details:
        diffs.append({"unit": unit, "form": form, "field": field, "detail": d})


def compare_simplified(model, ref_path):
    import openpyxl
    ref_path = Path(ref_path)
    wb = openpyxl.load_workbook(ref_path, data_only=True)
    checks, diffs, coverage, notes = [], [], [], []
    item_rows = []

    # ---------------- E.1.1 project summary ----------------
    ws = _find_sheet(wb, "表E.1.1")
    project_ref, unit_ref = None, []
    if ws is not None:
        for r in _rows(ws)[1:]:
            seq, name = r[0] if r else "", r[1] if len(r) > 1 else ""
            if not seq or not name or seq == "合计":
                continue
            if re.fullmatch(r"\d+(?:\.\d+)*", seq):
                if "." not in seq:
                    project_ref = project_ref or name
                else:
                    unit_ref.append((seq, name))
    details = []
    if project_ref != model.project_name():
        details.append("项目名称: native=%r ref=%r" % (model.project_name(), project_ref))
    _add(checks, diffs, "（项目）", "表E.1.1 工程项目清单汇总表", "项目名称",
         1, 1, details)

    native_units = [u["name"] for u in model.units]
    ref_units = [n for _, n in unit_ref]
    details = []
    if native_units != ref_units:
        details.append("单位工程名称/顺序: native=%r ref=%r" % (native_units, ref_units))
    _add(checks, diffs, "（项目）", "表E.1.1 工程项目清单汇总表",
         "单位工程名称及顺序", len(native_units), len(ref_units), details)

    # ---------------- per-unit sheets ----------------
    for unit in model.units:
        un = unit["name"]
        found = {f: _find_sheet(wb, f, un) for f in FORMS}
        missing = [f for f, s in found.items() if s is None]
        if missing:
            coverage.append({
                "unit": un,
                "issue": "官方导出未包含该单位工程明细 Sheet（%s）；表E.1.1 汇总中已列示该单位工程。"
                         % "、".join(missing),
            })
            checks.append({
                "unit": un, "form": "明细覆盖", "field": "单位工程明细 Sheet 存在性",
                "native_count": 1, "ref_count": 0, "diff_count": 0,
                "status": "官方未导出明细",
                "note": "该单位工程存在于 GBQ7 与官方表E.1.1，但官方 xlsx 无对应明细表；无法逐项对照",
            })
            for it in unit["items"]:
                item_rows.append({"unit": un, "seq": it["seq"], "chapter": it["chapter"],
                                  "code": it["code"], "name": it["description"],
                                  "spec": it["spec"], "unit": it["unit"],
                                  "qty": it["quantity_str"], "status": "官方未导出明细"})
            continue

        # ---- E.1.2 summary ----
        ws = found["表E.1.2"]
        ref_rows, ref_amounts = [], []
        smap = {s.get("cost_code"): s for s in unit.get("summary", []) if s.get("cost_code")}
        for r in _rows(ws)[1:]:
            if not r or not r[0] or not r[1]:
                continue
            if re.fullmatch(r"\d+(?:\.\d+)*", r[0]) and r[1] != "项目内容":
                ref_rows.append((r[0], r[1]))
                ref_amounts.append(r[2] if len(r) > 2 else "")
        nat_rows = [(seq, content) for seq, content, _ in summary_rows(unit)]
        details = []
        for i in range(max(len(nat_rows), len(ref_rows))):
            a = nat_rows[i] if i < len(nat_rows) else None
            b = ref_rows[i] if i < len(ref_rows) else None
            if a != b:
                details.append("第%d行: native=%r ref=%r" % (i + 1, a, b))
        _add(checks, diffs, un, "表E.1.2 单位工程项目清单汇总表",
             "汇总行（序号/项目内容）", len(nat_rows), len(ref_rows), details)
        details = []
        n_nonzero = 0
        for i, (seq, content) in enumerate(ref_rows):
            rv = _num(ref_amounts[i]) if i < len(ref_amounts) else None
            code = SUMMARY_CODES.get(seq)
            s = smap.get(code) if code else None
            nv = _num(s.get("amount")) if s else None
            if rv in (None, 0.0) and nv in (None, 0.0):
                continue
            n_nonzero += 1
            if (rv or 0.0) != (nv or 0.0):
                details.append("%s %s 金额: native=%r ref=%r" % (seq, content, nv, rv))
        _add(checks, diffs, un, "表E.1.2 单位工程项目清单汇总表",
             "汇总金额（非零项）", n_nonzero, n_nonzero, details,
             note="双方金额均为 0/空（无价清单）" if n_nonzero == 0 and not details else "")

        # ---- E.2.1 BOQ ----
        ws = found["表E.2.1"]
        ref_items, ref_titles, tokens_ref = [], [], []
        rr = _rows(ws)
        for r in rr[3:]:
            r = r + [""] * (11 - len(r))
            a, b, c, d, e, f = r[:6]
            if a.startswith("合"):
                continue
            if not a and c and not b and not d and not e and not f:
                ref_titles.append(c)
                tokens_ref.append(("chapter", c))
            elif re.fullmatch(r"\d+", a) and b and c:
                ref_items.append((int(a), b, c, d, e, f))
                tokens_ref.append(("item", int(a), b, c, d, e, _num(f)))
        nat_items = [(int(it["seq"]), it["code"], it["description"], it["spec"],
                      it["unit"], it["quantity_str"]) for it in unit["items"]]
        nat_items = [(seq, code, name, re.sub(r"\r\n?", "\n", spec or ""), unit, qty)
                     for seq, code, name, spec, unit, qty in nat_items]
        details = []
        for i in range(max(len(nat_items), len(ref_items))):
            a = nat_items[i] if i < len(nat_items) else None
            b = ref_items[i] if i < len(ref_items) else None
            if a is None or b is None:
                details.append("行数不一致: 第%d条 native=%s ref=%s" % (i + 1, bool(a), bool(b)))
                continue
            labels = ("序号", "项目编码", "项目名称", "项目特征", "计量单位", "工程量")
            for j, label in enumerate(labels):
                if j == 5:
                    ok = _num(a[j]) == _num(b[j])
                else:
                    ok = a[j] == b[j]
                if not ok:
                    av = a[j] if label != "项目特征" else (a[j] or "")[:60]
                    bv = b[j] if label != "项目特征" else (b[j] or "")[:80]
                    details.append("第%d条 %s: native=%r ref=%r" % (i + 1, label, av, bv))
            item_rows.append({
                "unit": un, "seq": b[0], "chapter": "", "code": b[1], "name": b[2],
                "spec": b[3], "unit": b[4], "qty": b[5],
                "status": "一致" if tuple(a) == tuple(b) else "存在差异",
            })
        _add(checks, diffs, un, "表E.2.1 分部分项工程项目清单计价表",
             "清单项目（序号/编码/名称/特征/单位/工程量）",
             len(nat_items), len(ref_items), details)

        nat_titles = [c["desc"] for c in unit["chapters"]]
        details = []
        for i in range(max(len(nat_titles), len(ref_titles))):
            a = nat_titles[i] if i < len(nat_titles) else None
            b = ref_titles[i] if i < len(ref_titles) else None
            if a != b:
                details.append("第%d个章节: native=%r ref=%r" % (i + 1, a, b))
        _add(checks, diffs, un, "表E.2.1 分部分项工程项目清单计价表",
             "章节标题（含父级）及顺序", len(nat_titles), len(ref_titles), details)

        tokens_nat = []
        for ch in unit["chapters"]:
            tokens_nat.append(("chapter", ch["desc"]))
            for it in [x for x in unit["items"] if x.get("title_id") == ch["id"]]:
                tokens_nat.append(("item", int(it["seq"]), it["code"], it["description"],
                                   re.sub(r"\r\n?", "\n", it["spec"] or ""), it["unit"],
                                   _num(it["quantity_str"])))
        details = []
        for i in range(max(len(tokens_nat), len(tokens_ref))):
            a = tokens_nat[i] if i < len(tokens_nat) else None
            b = tokens_ref[i] if i < len(tokens_ref) else None
            if a != b:
                details.append("第%d行: native=%r ref=%r" % (
                    i + 1, str(a)[:80], str(b)[:80]))
        _add(checks, diffs, un, "表E.2.1 分部分项工程项目清单计价表",
             "章节/清单项行序结构", len(tokens_nat), len(tokens_ref), details)

        # ---- E.3.1 measures ----
        ws = found["表E.3.1"]
        ref_m, ref_mt = [], []
        for r in _rows(ws)[1:]:
            r = r + [""] * (6 - len(r))
            a, b, c, d, e, f = r[:6]
            if not a or not c or a.startswith("合") or a == "合计":
                continue
            if "." not in a and b in ("一", "二", "三", "四", "五") and "措施" in c:
                ref_mt.append(c)
            elif b:
                ref_m.append((b, c, f))
        nat_leaves = [x for x in unit["measures"]["rows"] if x["kind"] in ("child", "item")]
        nat_t = [x["name"] for x in unit["measures"]["rows"] if x["kind"] == "title"]
        details = []
        if nat_t != ref_mt:
            for i in range(max(len(nat_t), len(ref_mt))):
                a = nat_t[i] if i < len(nat_t) else None
                b = ref_mt[i] if i < len(ref_mt) else None
                if a != b:
                    details.append("第%d个大类标题: native=%r ref=%r" % (i + 1, a, b))
        _add(checks, diffs, un, "表E.3.1 措施项目清单计价表",
             "措施项目大类标题", len(nat_t), len(ref_mt), details)
        details = []
        for i in range(max(len(nat_leaves), len(ref_m))):
            a = nat_leaves[i] if i < len(nat_leaves) else None
            b = ref_m[i] if i < len(ref_m) else None
            if a is None or b is None:
                details.append("行数不一致: 第%d项 native=%s ref=%s" % (i + 1, bool(a), bool(b)))
                continue
            na = (a.get("code") or "", a.get("name") or "", (a.get("remark") or "").strip())
            if na != b:
                details.append("第%d项: native=%r ref=%r" % (i + 1, str(na)[:100], str(b)[:100]))
        _add(checks, diffs, un, "表E.3.1 措施项目清单计价表",
             "措施项目清单项（编码/名称/备注）", len(nat_leaves), len(ref_m), details,
             note="官方简化表按可计价子目列示，不展开费用项分组标题")

        # ---- E.3.4 measure split (leaf items) ----
        ws34 = found.get("表E.3.4")
        if ws34 is not None:
            ref34 = []
            for r in _rows(ws34)[2:]:
                r = r + [""] * (4 - len(r))
                a, b, c = r[0], r[1], r[2]
                if not a or a.startswith("合"):
                    continue
                if b and c and len(b) > 3:
                    ref34.append((b, c))
            nat34 = [(x.get("code") or "", x.get("name") or "") for x in nat_leaves]
            details = []
            for i in range(max(len(nat34), len(ref34))):
                a = nat34[i] if i < len(nat34) else None
                b = ref34[i] if i < len(ref34) else None
                if a != b:
                    details.append("第%d项: native=%r ref=%r" % (i + 1, a, b))
            _add(checks, diffs, un, "表E.3.4 措施项目费用分拆表",
                 "费用分拆子目（编码/名称）", len(nat34), len(ref34), details)

        # ---- E.4.1 other items ----
        ws = found["表E.4.1"]
        ref_o = []
        for r in _rows(ws)[1:]:
            r = r + [""] * (6 - len(r))
            a, b, c, d, e, f = r[:6]
            if not a or not b or a.replace(" ", "").startswith("合"):
                continue
            if re.fullmatch(r"\d+(?:\.\d+)?", a):
                ref_o.append((a, b, f))
        nat_o = [(str(o["seq_display"] if o.get("seq_display") is not None else o.get("seq_native") or ""),
                  o["name"], (o.get("remark") or "").strip())
                 for o in unit["other_items"] if not o["hidden"]]
        details = []
        for i in range(max(len(nat_o), len(ref_o))):
            a = nat_o[i] if i < len(nat_o) else None
            b = ref_o[i] if i < len(ref_o) else None
            if a != b:
                details.append("第%d行: native=%r ref=%r" % (i + 1, a, b))
        _add(checks, diffs, un, "表E.4.1 其他项目清单计价表",
             "其他项目（序号/名称/备注）", len(nat_o), len(ref_o), details)

        # ---- E.5.1 VAT ----
        ws = found["表E.5.1"]
        ref_name = ref_base = ref_rate = None
        for r in _rows(ws)[1:]:
            r = r + [""] * (6 - len(r))
            if r[0] and "增值税" in r[1]:
                ref_name, ref_base, ref_rate = r[1], r[2], r[4]
        v = unit.get("vat") or {}
        nat_base = model.vat_base_text(v.get("base_expr") or "")
        nat_rate = fmt_ratio(v.get("ratio")) if v.get("ratio") is not None else ""
        details = []
        if ref_name != "增值税":
            details.append("项目名称: native='增值税' ref=%r" % ref_name)
        if nat_base != ref_base:
            details.append("计算基数说明: native=%r ref=%r" % (nat_base, ref_base))
        if nat_rate != ref_rate and _num(nat_rate) != _num(ref_rate):
            details.append("税率(%%): native=%r ref=%r" % (nat_rate, ref_rate))
        _add(checks, diffs, un, "表E.5.1 增值税计价表",
             "增值税（名称/计算基数说明/税率）", 1, 1, details)

    # mark chapter on item rows for readability
    by_ch = {}
    for u in model.units:
        for it in u["items"]:
            by_ch[(u["name"], it["seq"])] = it["chapter"]
    for r in item_rows:
        r["chapter"] = r.get("chapter") or by_ch.get((r["unit"], r["seq"]), "")

    total_checks = len(checks)
    ok_n = sum(1 for c in checks if c["status"] == "一致")
    summary_only = [c for c in checks if c["status"] == "官方未导出明细"]
    return {
        "format": "simplified",
        "ref_path": str(ref_path),
        "checks": checks, "diffs": diffs, "coverage": coverage, "notes": notes,
        "item_rows": item_rows,
        "summary": {
            "checks": total_checks, "ok": ok_n, "diffs": len(diffs),
            "official_missing_units": len(summary_only),
            "unit_count_native": len(native_units), "unit_count_official_detail": len(native_units) - len(summary_only),
        },
    }


def compare_simplified_export(model, ref_path):
    return compare_simplified(model, ref_path)


def write_comparison_report(result, out_path, model=None):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    font = "宋体"
    thin = Side(style="thin", color="B7B7B7")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    f_title = Font(name=font, size=14, bold=True, color="1F3864")
    f_head = Font(name=font, size=10, bold=True, color="1F3864")
    f_body = Font(name=font, size=10)
    f_bold = Font(name=font, size=10, bold=True)
    fill_head = PatternFill("solid", fgColor="D9E2F3")
    al_wrap = Alignment(horizontal="left", vertical="top", wrap_text=True)
    al_center = Alignment(horizontal="center", vertical="center", wrap_text=True)

    wb = Workbook()
    ws = wb.active
    ws.title = "比对摘要"
    widths = [6, 20, 28, 36, 12, 12, 8, 14, 40]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.merge_cells("A1:I1")
    ws["A1"] = "GBQ7 转换结果 vs 广联达官方导出 xlsx 数据层比对报告"
    ws["A1"].font = f_title
    ws.row_dimensions[1].height = 26
    r = 3
    s = result["summary"]
    meta = [
        ("项目名称", model.project_name() if model else ""),
        ("官方导出文件", result.get("ref_path")),
        ("官方导出格式", "简化导出格式（表E.1.1 + 各单位工程 表C.1.1/E.1.2/E.2.1/E.3.1/E.3.4/E.4.1/E.5.1，Sheet 名按 Excel 31 字符截断）"),
        ("GBQ7 单位工程数", s["unit_count_native"]),
        ("官方含明细 Sheet 的单位工程数", s["unit_count_official_detail"]),
        ("比对结论", "共 %d 项检查，一致 %d 项，差异 %d 项；另有 %d 个单位工程官方仅汇总未导出明细。" % (
            s["checks"], s["ok"], s["diffs"], s["official_missing_units"])),
    ]
    for k, v in meta:
        ws.cell(row=r, column=1, value=k).font = f_bold
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=2)
        ws.merge_cells(start_row=r, start_column=3, end_row=r, end_column=9)
        ws.cell(row=r, column=3, value=v).font = f_body
        ws.cell(row=r, column=3).alignment = al_wrap
        for c in range(1, 10):
            ws.cell(row=r, column=c).border = border
        ws.row_dimensions[r].height = 22
        r += 1
    r += 1

    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=9)
    ws.cell(row=r, column=1, value="一、逐项校验结果").font = Font(name=font, size=11, bold=True, color="1F3864")
    r += 1
    heads = ["序号", "单位工程", "表单", "校验字段", "GBQ7条数", "官方条数", "差异数", "结论", "说明"]
    for i, h in enumerate(heads, 1):
        c = ws.cell(row=r, column=i, value=h)
        c.font = f_head; c.fill = fill_head; c.border = border; c.alignment = al_center
    r += 1
    for i, ck in enumerate(result["checks"], 1):
        vals = [i, ck["unit"], ck["form"], ck["field"], ck["native_count"], ck["ref_count"],
                ck["diff_count"], ck["status"], ck.get("note") or ""]
        for j, v in enumerate(vals, 1):
            c = ws.cell(row=r, column=j, value=v)
            c.font = f_bold if j == 8 else f_body
            c.border = border
            c.alignment = al_center if j in (1, 5, 6, 7, 8) else al_wrap
            if j == 8 and ck["status"] == "一致":
                c.font = Font(name=font, size=10, bold=True, color="1E7B34")
            elif j == 8 and ck["status"] == "存在差异":
                c.font = Font(name=font, size=10, bold=True, color="C00000")
        ws.row_dimensions[r].height = 30 if len(str(ck.get("note") or "")) > 30 else 20
        r += 1
    r += 1
    if result.get("coverage"):
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=9)
        ws.cell(row=r, column=1, value="二、覆盖说明（官方导出缺项）").font = f_bold
        r += 1
        for cov in result["coverage"]:
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=9)
            c = ws.cell(row=r, column=1, value="%s：%s" % (cov["unit"], cov["issue"]))
            c.font = f_body; c.alignment = al_wrap
            ws.row_dimensions[r].height = 32
            r += 1
        r += 1
    if result["diffs"]:
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=9)
        ws.cell(row=r, column=1, value="三、差异明细（全部见“差异明细”Sheet）").font = f_bold
        r += 1
        for d in result["diffs"][:30]:
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=9)
            c = ws.cell(row=r, column=1,
                        value="[%s] %s / %s：%s" % (d["unit"], d["form"], d["field"], d["detail"]))
            c.font = f_body; c.alignment = al_wrap
            r += 1
    ws.freeze_panes = "A3"

    ws2 = wb.create_sheet("差异明细")
    heads2 = ["单位工程", "表单", "校验字段", "差异详情"]
    widths2 = [26, 28, 36, 110]
    for i, w in enumerate(widths2, 1):
        ws2.column_dimensions[get_column_letter(i)].width = w
    for i, h in enumerate(heads2, 1):
        c = ws2.cell(row=1, column=i, value=h)
        c.font = f_head; c.fill = fill_head; c.border = border; c.alignment = al_center
    if result["diffs"]:
        for r2, d in enumerate(result["diffs"], 2):
            for j, v in enumerate((d["unit"], d["form"], d["field"], d["detail"]), 1):
                c = ws2.cell(row=r2, column=j, value=v)
                c.font = f_body; c.border = border; c.alignment = al_wrap
    else:
        ws2.merge_cells("A2:D2")
        ws2["A2"] = "无差异：在官方导出含明细的工作表中，所有比对项与 GBQ7 原生解析结果一致。"
        ws2["A2"].font = f_body
    ws2.freeze_panes = "A2"

    ws3 = wb.create_sheet("分部分项逐项对照")
    heads3 = ["单位工程", "序号", "章节", "项目编码", "项目名称", "项目特征", "计量单位", "工程量", "对照结果"]
    widths3 = [24, 6, 16, 14, 26, 60, 8, 9, 14]
    for i, w in enumerate(widths3, 1):
        ws3.column_dimensions[get_column_letter(i)].width = w
    for i, h in enumerate(heads3, 1):
        c = ws3.cell(row=1, column=i, value=h)
        c.font = f_head; c.fill = fill_head; c.border = border; c.alignment = al_center
    for r3, it in enumerate(result.get("item_rows") or [], 2):
        vals = [it["unit"], it["seq"], it["chapter"], it["code"], it["name"], it["spec"],
                it["unit"], it["qty"], it["status"]]
        for j, v in enumerate(vals, 1):
            c = ws3.cell(row=r3, column=j, value=v)
            c.font = f_body; c.border = border
            c.alignment = al_center if j in (2, 7, 8, 9) else al_wrap
    ws3.freeze_panes = "A2"
    ws3.auto_filter.ref = "A1:I%d" % (1 + len(result.get("item_rows") or []))
    wb.save(out_path)
    return out_path


if __name__ == "__main__":
    import argparse
    from gbq_native import read_gbq7
    from gbq_model import Model
    ap = argparse.ArgumentParser(description="Compare GBQ7 model against a simplified official export xlsx.")
    ap.add_argument("gbq7")
    ap.add_argument("ref_xlsx")
    ap.add_argument("--report", help="write an xlsx comparison report to this path")
    args = ap.parse_args()
    native = read_gbq7(args.gbq7)
    model = Model(native["parsed"], native)
    res = compare_simplified(model, args.ref_xlsx)
    print("format:", res["format"], "summary:", res["summary"])
    for c in res["checks"]:
        print(c["status"], c["unit"], c["form"], c["field"], c["native_count"], c["ref_count"], c["diff_count"])
    for d in res["diffs"][:20]:
        print("DIFF", d)
    if args.report:
        write_comparison_report(res, args.report, model)
        print("report:", args.report)
