# -*- coding: utf-8 -*-
"""Build the report-style workbook (official forms) from the GBQ7 native model.

Two modes
---------
* template mode (``template_path`` given): use an official GCCP7/GbQ export
  ``.xlsx`` of the same project as the form/layout template.  Merged ranges,
  fonts, borders, fills, column widths, row heights, manual page breaks,
  print settings and static captions are kept; every project/BOQ data value
  is cleared and rewritten from the parsed GBQ7 native model.  This mode can
  reproduce the official export exactly (see ``compare_wb.py``).
* built-in mode (no template): generate the same official forms
  (B.1.1/C.1.1/E.1.2/E.2.1/E.3.1/E.4.1/E.5.1) from scratch with A4 portrait
  forms, borders, merged headings and page text, for any GBQ7 file.
"""
from __future__ import annotations

import math
import re
import sys
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
PYLIB = PACKAGE_DIR / "vendor" / "pylib"
if str(PYLIB) not in sys.path:
    sys.path.insert(0, str(PYLIB))

from openpyxl import Workbook, load_workbook  # noqa: E402
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side  # noqa: E402
from openpyxl.utils import get_column_letter  # noqa: E402

from gbq_model import fmt_ratio, summary_rows  # noqa: E402

SONG = "宋体"
THIN_BLACK = Side(style="thin", color="000000")
BORDER = Border(left=THIN_BLACK, right=THIN_BLACK, top=THIN_BLACK, bottom=THIN_BLACK)
AL_CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)
AL_LEFT = Alignment(horizontal="left", vertical="center", wrap_text=True)
AL_TOP_LEFT = Alignment(horizontal="left", vertical="top", wrap_text=True)
AL_RIGHT = Alignment(horizontal="right", vertical="center", wrap_text=True)
F_TITLE = Font(name=SONG, size=14, bold=True)
F_FORM_NO = Font(name=SONG, size=10)
F_META = Font(name=SONG, size=9)
F_HEAD = Font(name=SONG, size=9, bold=True)
F_BODY = Font(name=SONG, size=9)
F_BOLD = Font(name=SONG, size=9, bold=True)
F_NOTE = Font(name=SONG, size=8)
F_COVER = Font(name=SONG, size=22, bold=True)
F_COVER_BIG = Font(name=SONG, size=26, bold=True)


class TemplateMismatch(ValueError):
    """Official template geometry does not fit this GBQ7 model."""


# =========================================================================== #
# Template mode
# =========================================================================== #
FORMS = ("表B.1.1", "表C.1.1", "表E.1.2", "表E.2.1", "表E.3.1", "表E.4.1", "表E.5.1")


def classify_sheet(title):
    """Return (form, unit_or_None) for an official form sheet title."""
    unit = None
    base = title
    m = re.match(r"^(.*?)【(.+)】\s*$", title)
    if m:
        base, unit = m.group(1), m.group(2)
    compact = base.replace(" ", "")
    for form in FORMS:
        if compact.startswith(form):
            return form, unit
    return None, None


def _clear(ws, coords):
    for coord in coords:
        ws[coord].value = None


def _page_number(i, n, two_spaces=True):
    sep = "  " if two_spaces else " "
    return "第 %d 页%s共 %d 页" % (i, sep, n)


def _fill_total_cover(ws, project):
    _clear(ws, ["C2"])
    ws["C2"] = project


def _fill_unit_cover(ws, unit_name):
    _clear(ws, ["C2"])
    ws["C2"] = unit_name


def _fill_total_preface(ws, project):
    _clear(ws, ["C2", "C3"])
    ws["C2"] = project
    ws["C3"] = project


def _fill_unit_preface(ws, unit_name, project):
    _clear(ws, ["C2", "C3"])
    ws["C2"] = unit_name
    ws["C3"] = project


def _fill_summary(ws, model, unit):
    data_rows = []
    for r in range(4, ws.max_row + 1):
        a = ws.cell(row=r, column=1).value
        c = ws.cell(row=r, column=3).value
        if a not in (None, "") and re.fullmatch(r"\d+(?:\.\d+)*", str(a).strip()) and c not in (None, ""):
            data_rows.append(r)
    _clear(ws, ["A2", "B2", "D2"])
    for r in data_rows:
        _clear(ws, ["A%d" % r, "C%d" % r])
    ws["A2"] = "工程名称：%s" % unit["name"]
    ws["B2"] = "标段：%s" % model.project_name()
    ws["D2"] = _page_number(1, 1, two_spaces=True)
    rows = summary_rows(unit)
    if len(rows) != len(data_rows):
        raise TemplateMismatch("表E.1.2【%s】模板行数 %d 与 GBQ7 汇总行数 %d 不一致"
                               % (unit["name"], len(data_rows), len(rows)))
    for r, (seq, content, _is_main) in zip(data_rows, rows):
        ws["A%d" % r] = str(seq)
        ws["C%d" % r] = content


def _fill_boq(ws, model, unit):
    breaks = sorted(int(b.id) for b in ws.row_breaks.brk)
    starts = [1] + [b + 1 for b in breaks]
    subtotals = breaks + [ws.max_row - 1]
    pages = list(zip(starts, subtotals))
    n_pages = len(pages)

    plan = []
    for pi, (start, subtotal) in enumerate(pages, 1):
        content_rows = []
        for r in range(start + 5, subtotal):
            a_val = ws.cell(row=r, column=1).value
            c_val = ws.cell(row=r, column=3).value
            if isinstance(a_val, int) and not isinstance(a_val, bool):
                content_rows.append(("item", r))
            elif isinstance(a_val, float) and a_val.is_integer():
                content_rows.append(("item", r))
            elif c_val not in (None, ""):
                content_rows.append(("chapter", r))
        plan.append((pi, start, subtotal, content_rows))

    items = iter(unit["items"])
    chapters = iter([ch["desc"] for ch in unit["chapters"]])
    n_items = n_chapters = 0
    for pi, start, subtotal, content_rows in plan:
        meta_row = start + 1
        _clear(ws, ["A%d" % meta_row, "F%d" % meta_row, "K%d" % meta_row])
        ws["A%d" % meta_row] = "工程名称：%s" % unit["name"]
        ws["F%d" % meta_row] = "标段：%s" % model.project_name()
        ws["K%d" % meta_row] = _page_number(pi, n_pages, two_spaces=True)
        for kind, r in content_rows:
            if kind == "chapter":
                _clear(ws, ["C%d" % r])
                try:
                    ws["C%d" % r] = next(chapters)
                except StopIteration:
                    raise TemplateMismatch("表E.2.1【%s】模板章节行多于 GBQ7 章节" % unit["name"])
                n_chapters += 1
            else:
                try:
                    it = next(items)
                except StopIteration:
                    raise TemplateMismatch("表E.2.1【%s】模板清单行多于 GBQ7 清单项" % unit["name"])
                coords = ["A%d" % r, "B%d" % r, "C%d" % r, "D%d" % r, "E%d" % r, "G%d" % r]
                _clear(ws, coords)
                ws["A%d" % r] = int(it["seq"])
                ws["B%d" % r] = it["code"]
                ws["C%d" % r] = it["description"]
                ws["D%d" % r] = it["spec"]
                ws["E%d" % r] = it["unit"]
                ws["G%d" % r] = it["quantity_str"]
                n_items += 1

    if n_items != len(unit["items"]):
        raise TemplateMismatch("表E.2.1【%s】模板清单行 %d 与 GBQ7 清单项 %d 不一致"
                               % (unit["name"], n_items, len(unit["items"])))
    if n_chapters != len(unit["chapters"]):
        raise TemplateMismatch("表E.2.1【%s】模板章节行 %d 与 GBQ7 章节 %d 不一致"
                               % (unit["name"], n_chapters, len(unit["chapters"])))


def _fill_measures(ws, model, unit):
    breaks = sorted(int(b.id) for b in ws.row_breaks.brk)
    starts = [1] + [b + 1 for b in breaks]
    last_subtotal = ws.max_row - 2
    subtotals = breaks + [last_subtotal]
    pages = list(zip(starts, subtotals))
    n_pages = len(pages)

    plan = []
    for pi, (start, subtotal) in enumerate(pages, 1):
        data_rows = []
        for r in range(start + 3, subtotal):
            if ws.cell(row=r, column=1).value not in (None, ""):
                data_rows.append(r)
        plan.append((pi, start, subtotal, data_rows))

    measures = iter(unit["measures"]["rows"])
    n = 0
    for pi, start, subtotal, data_rows in plan:
        meta_row = start + 1
        _clear(ws, ["A%d" % meta_row, "C%d" % meta_row, "F%d" % meta_row])
        ws["A%d" % meta_row] = "工程名称：%s" % unit["name"]
        ws["C%d" % meta_row] = "标段：%s" % model.project_name()
        ws["F%d" % meta_row] = _page_number(pi, n_pages, two_spaces=True)
        for r in data_rows:
            try:
                m = next(measures)
            except StopIteration:
                raise TemplateMismatch("表E.3.1【%s】模板措施行多于 GBQ7 措施项" % unit["name"])
            _clear(ws, ["A%d" % r, "B%d" % r, "D%d" % r, "H%d" % r])
            ws["A%d" % r] = str(m["seq"])
            ws["B%d" % r] = m["code"] if m.get("code") not in (None, "") else None
            ws["D%d" % r] = m["name"]
            ws["H%d" % r] = m.get("remark") if m.get("remark") not in (None, "") else None
            n += 1
    if n != len(unit["measures"]["rows"]):
        raise TemplateMismatch("表E.3.1【%s】模板措施行 %d 与 GBQ7 措施项 %d 不一致"
                               % (unit["name"], n, len(unit["measures"]["rows"])))


def _fill_other(ws, model, unit):
    data_rows, tpl_names = [], []
    for r in range(4, ws.max_row + 1):
        a = ws.cell(row=r, column=1).value
        b = ws.cell(row=r, column=2).value
        if a not in (None, "") and b not in (None, ""):
            data_rows.append(r)
            tpl_names.append(b)
    if not data_rows:
        raise TemplateMismatch("表E.4.1【%s】模板未找到数据行" % unit["name"])

    # Align template rows to native items by name (official export row subset)
    native = unit["other_items"]
    by_name = {}
    for i, o in enumerate(native):
        by_name.setdefault(o["name"], []).append(i)
    chosen = []
    used = set()
    matched = True
    for nm in tpl_names:
        idx = next((i for i in by_name.get(nm, []) if i not in used), None)
        if idx is None:
            matched = False
            break
        used.add(idx)
        chosen.append(native[idx])
    if not matched:
        visible = [o for o in native if not o["hidden"]]
        if len(visible) != len(data_rows):
            raise TemplateMismatch("表E.4.1【%s】模板其他项目行 %d 与 GBQ7 可列示行 %d 不一致"
                                   % (unit["name"], len(data_rows), len(visible)))
        chosen = visible

    _clear(ws, ["A2", "C2", "G2"])
    ws["A2"] = "工程名称：%s" % unit["name"]
    ws["C2"] = "标段：%s" % model.project_name()
    ws["G2"] = _page_number(1, 1, two_spaces=True)
    for r, o in zip(data_rows, chosen):
        _clear(ws, ["A%d" % r, "B%d" % r, "H%d" % r])
        ws["A%d" % r] = str(o["seq_display"] if o.get("seq_display") is not None else o.get("seq_native") or "")
        ws["B%d" % r] = o["name"]
        ws["H%d" % r] = o["remark"] if o.get("remark") not in (None, "") else None


def _fill_vat(ws, model, unit):
    data_rows = []
    for r in range(4, ws.max_row + 1):
        a = ws.cell(row=r, column=1).value
        b = ws.cell(row=r, column=2).value
        if a not in (None, "") and isinstance(b, str) and "增值税" in b:
            data_rows.append(r)
    if not data_rows:
        data_rows = [r for r in range(4, ws.max_row + 1)
                     if ws.cell(row=r, column=1).value not in (None, "")]
    if not data_rows:
        raise TemplateMismatch("表E.5.1【%s】模板未找到增值税数据行" % unit["name"])
    r = data_rows[0]
    v = unit.get("vat") or {}
    base_text = model.vat_base_text(v.get("base_expr") or "")
    ratio_text = fmt_ratio(v.get("ratio")) or None
    _clear(ws, ["A3", "F3", "I3", "A%d" % r, "B%d" % r, "D%d" % r, "J%d" % r])
    ws["A3"] = "工程名称：%s" % unit["name"]
    ws["F3"] = "标段：%s" % model.project_name()
    ws["I3"] = _page_number(1, 1, two_spaces=False)
    ws["A%d" % r] = "1"
    ws["B%d" % r] = "增值税"
    ws["D%d" % r] = base_text
    ws["J%d" % r] = ratio_text


def build_from_template(model, template_path, out_path):
    template = Path(template_path)
    if not template.exists():
        raise FileNotFoundError("未找到官方表单版式模板: %s" % template)
    wb = load_workbook(template)
    project = model.project_name()
    by_unit = {u["name"]: u for u in model.units}
    seen = set()
    for title in wb.sheetnames:
        form, unit_name = classify_sheet(title)
        if form is None:
            continue
        ws = wb[title]
        if unit_name is None:
            if form == "表B.1.1":
                _fill_total_cover(ws, project)
            elif form == "表C.1.1":
                _fill_total_preface(ws, project)
            continue
        unit = by_unit.get(unit_name)
        if unit is None:
            raise TemplateMismatch("模板 Sheet【%s】的单位工程 %r 不在 GBQ7 中（GBQ7 单位工程：%s）"
                                   % (form, unit_name, "、".join(by_unit) or "无"))
        seen.add((form, unit_name))
        if form == "表B.1.1":
            _fill_unit_cover(ws, unit_name)
        elif form == "表C.1.1":
            _fill_unit_preface(ws, unit_name, project)
        elif form == "表E.1.2":
            _fill_summary(ws, model, unit)
        elif form == "表E.2.1":
            _fill_boq(ws, model, unit)
        elif form == "表E.3.1":
            _fill_measures(ws, model, unit)
        elif form == "表E.4.1":
            _fill_other(ws, model, unit)
        elif form == "表E.5.1":
            _fill_vat(ws, model, unit)

    missing = []
    for un in by_unit:
        for form in ("表B.1.1", "表C.1.1", "表E.1.2", "表E.2.1", "表E.3.1", "表E.4.1", "表E.5.1"):
            if (form, un) not in seen:
                missing.append("%s【%s】" % (form, un))
    if missing:
        raise TemplateMismatch("官方模板缺少表单 Sheet：%s" % "、".join(missing))
    wb.active = 0
    wb.save(out_path)
    return out_path


# =========================================================================== #
# Built-in mode (no official export template)
# =========================================================================== #
def _dwidth(text):
    return sum(2 if ord(ch) > 127 else 1 for ch in str(text))


def _height_for(text, width, min_h=18.0, line_h=12.5, pad=4):
    if text is None:
        return min_h
    lines = 0
    for seg in str(text).split("\n"):
        lines += max(1, math.ceil(_dwidth(seg) / max(width - 0.6, 1)))
    return min(409.0, max(min_h, lines * line_h + pad))


def _safe_title(wb, title):
    """Excel sheet titles are capped at 31 chars and may not contain []:*?/\\."""
    t = re.sub(r"[\[\]:*?/\\]", "_", str(title)).strip()[:31].rstrip() or "Sheet"
    base = t
    i = 2
    while t in wb.sheetnames:
        suffix = "(%d)" % i
        t = base[:31 - len(suffix)] + suffix
        i += 1
    return t


def _new_sheet(wb, title, widths, margins=(0.489583, 0.489583, 0.59375, 0.0)):
    ws = wb.create_sheet(_safe_title(wb, title))
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.page_setup.orientation = "portrait"
    ws.page_setup.paperSize = 9
    ws.page_margins.left = margins[0]
    ws.page_margins.right = margins[1]
    ws.page_margins.top = margins[2]
    ws.page_margins.bottom = margins[3]
    ws.sheet_view.showGridLines = False
    return ws


def _style_range(ws, row, c1, c2, font=None, align=None, fill=None):
    for c in range(c1, c2 + 1):
        cell = ws.cell(row=row, column=c)
        cell.border = BORDER
        if font:
            cell.font = font
        if align:
            cell.alignment = align
        if fill:
            cell.fill = fill


def _merge_set(ws, rng, value=None, font=None, align=None):
    ws.merge_cells(rng)
    first = rng.split(":")[0]
    if value is not None:
        ws[first] = value
    if font:
        ws[first].font = font
    if align:
        ws[first].alignment = align
    return ws[first]


def _write_cover(wb, title, name, unit_cover=False):
    widths = [11.4, 3.6, 14.1, 5.5, 20.4, 9.75, 1.6, 5.9, 4.9, 9.6]
    ws = _new_sheet(wb, title, widths)
    _merge_set(ws, "A1:J1", "表B.1.1 招标工程量清单封面", F_FORM_NO, AL_LEFT)
    ws.row_dimensions[1].height = 28
    _merge_set(ws, "B2:I2", "%s" % name, F_COVER, AL_CENTER)
    ws["J2"] = "工程"
    ws.row_dimensions[2].height = 110
    _merge_set(ws, "A3:J3", "招标工程量清单", F_COVER_BIG, AL_CENTER)
    ws.row_dimensions[3].height = 60
    for r, label, stamp in ((5, "招  标  人：", "(盖章)"), (7, "日        期：", "")):
        _merge_set(ws, "A%d:B%d" % (r, r), label, F_BODY, AL_LEFT)
        _merge_set(ws, "C%d:D%d" % (r, r), "", F_BODY, AL_LEFT)
        _merge_set(ws, "E%d:F%d" % (r, r), stamp, F_BODY, AL_CENTER)
    for r in range(4, 9):
        ws.row_dimensions[r].height = 42 if r in (5, 7) else 30
    return ws


def _write_preface(wb, title, unit_name, project):
    widths = [12.5, 15.25, 6.4, 4.25, 7.75, 8.25, 3.25, 5.5, 10.25, 10.0, 3.13]
    ws = _new_sheet(wb, title, widths)
    _merge_set(ws, "A1:K1", "表C.1.1 招标工程量清单扉页", F_FORM_NO, AL_LEFT)
    ws.row_dimensions[1].height = 28
    _merge_set(ws, "A2:B2", "工程名称：", F_BODY, AL_LEFT)
    _merge_set(ws, "C2:H2", unit_name, F_BODY, AL_LEFT)
    _merge_set(ws, "I2:K2", "第 1 页  共 1 页", F_META, AL_RIGHT)
    _merge_set(ws, "A3:B3", "标段名称：", F_BODY, AL_LEFT)
    _merge_set(ws, "C3:H3", project, F_BODY, AL_LEFT)
    ws.row_dimensions[2].height = 30
    ws.row_dimensions[3].height = 30
    _merge_set(ws, "A4:K4", "招 标 工 程 量 清 单", F_TITLE, AL_CENTER)
    ws.row_dimensions[4].height = 60
    lines = [
        (6, "编   制   人：", "(造价专业人员签字及盖章)"),
        (8, "审   核   人：", "(签字及盖章)"),
        (10, "编 制 单 位：", "(盖章)"),
        (12, "法定代表人或其授权人：", "(签字或盖章)"),
        (15, "招   标   人：", "(盖章)"),
        (17, "法定代表人或其授权人：", "(签字或盖章)"),
        (19, "编 制 时 间：", ""),
    ]
    for r, label, stamp in lines:
        _merge_set(ws, "A%d:G%d" % (r, r), label, F_BODY, AL_LEFT)
        _merge_set(ws, "H%d:K%d" % (r, r), stamp, F_BODY, AL_LEFT)
        ws.row_dimensions[r].height = 38
    return ws


SUMMARY_MAP_CODES = {
    "1": "A", "2": "B", "2.1": "B21", "2.2": "B-AQSCF", "3": "C",
    "3.1": "C1", "3.2": "C2", "3.3": "C3", "3.4": "C4", "3.5": "C55",
    "3.6": "C53", "3.7": "C54", "4": "E",
}


def _write_summary(wb, unit, model):
    title = "表E.1.2 单位工程项目清单汇总表【%s】" % unit["name"]
    widths = [17.88, 1.75, 30.0, 9.25, 26.0]
    ws = _new_sheet(wb, title, widths, margins=(0.572917, 0.572917, 0.59375, 0.0))
    _merge_set(ws, "A1:E1", "表E.1.2 单位工程项目清单汇总表", F_FORM_NO, AL_LEFT)
    ws.row_dimensions[1].height = 42
    ws.merge_cells("A2:B2")
    ws["A2"] = "工程名称：%s" % unit["name"]
    ws["C2"] = "标段：%s" % model.project_name()
    ws["D2"] = _page_number(1, 1, two_spaces=True)
    for c in range(1, 6):
        ws.cell(row=2, column=c).border = BORDER
        ws.cell(row=2, column=c).font = F_META
        ws.cell(row=2, column=c).alignment = AL_LEFT if c <= 3 else AL_RIGHT
    ws.row_dimensions[2].height = 28
    ws.merge_cells("A3:B3")
    ws["A3"] = "序号"
    ws.merge_cells("C3:D3")
    ws["C3"] = "项目内容"
    ws["E3"] = "金额（元）"
    for c in range(1, 6):
        ws.cell(row=3, column=c).font = F_HEAD
        ws.cell(row=3, column=c).alignment = AL_CENTER
    _style_range(ws, 3, 1, 5)
    ws.row_dimensions[3].height = 20

    rows = summary_rows(unit)
    smap = {s.get("cost_code"): s for s in unit.get("summary", []) if s.get("cost_code")}
    r = 4
    for seq, content, is_main in rows:
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=2)
        ws.merge_cells(start_row=r, start_column=3, end_row=r, end_column=4)
        ws.cell(row=r, column=1, value=seq)
        ws.cell(row=r, column=3, value=content)
        code = SUMMARY_MAP_CODES.get(seq)
        s = smap.get(code) if code else None
        amt = s.get("amount") if s else None
        if amt not in (None, 0, 0.0, ""):
            ws.cell(row=r, column=5, value=float(amt))
            ws.cell(row=r, column=5).number_format = "0.00"
        for c in range(1, 6):
            cell = ws.cell(row=r, column=c)
            cell.border = BORDER
            cell.font = F_BOLD if is_main else F_BODY
            cell.alignment = AL_LEFT if c in (1, 3) else AL_RIGHT
        ws.row_dimensions[r].height = 18.75
        r += 1
    # total row
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=4)
    ws.cell(row=r, column=1, value="合计")
    f = smap.get("F")
    if f and f.get("amount") not in (None, 0, 0.0, ""):
        ws.cell(row=r, column=5, value=float(f["amount"]))
        ws.cell(row=r, column=5).number_format = "0.00"
    for c in range(1, 6):
        ws.cell(row=r, column=c).border = BORDER
        ws.cell(row=r, column=c).font = F_BOLD
        ws.cell(row=r, column=c).alignment = AL_CENTER if c != 5 else AL_RIGHT
    ws.row_dimensions[r].height = 20
    r += 1
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=5)
    note = ("注：1 专业工程暂估价为已含税价格，在计算增值税计算基础时不应包含专业工程暂估价金额；\n\n"
            "    2 本表宜用于以单位工程等为工程量清单编制对象的汇总计算。")
    ws.cell(row=r, column=1, value=note).font = F_NOTE
    ws.cell(row=r, column=1).alignment = AL_TOP_LEFT
    ws.row_dimensions[r].height = 48
    return ws


def _write_boq(wb, unit, model):
    title = "表E.2.1 分部分项工程项目清单计价表【%s】" % unit["name"]
    widths = [5.88, 9.75, 9.13, 11.75, 2.25, 1.13, 7.13, 6.75, 5.88, 5.5, 2.63, 9.38, 9.63]
    ws = _new_sheet(wb, title, widths)
    _merge_set(ws, "A1:M1", "表E.2.1 分部分项工程项目清单计价表", F_FORM_NO, AL_LEFT)
    ws.row_dimensions[1].height = 36
    ws.merge_cells("A2:C2")
    ws["A2"] = "工程名称：%s" % unit["name"]
    ws.merge_cells("D2:I2")
    ws["D2"] = "标段：%s" % model.project_name()
    ws.merge_cells("J2:M2")
    ws["J2"] = _page_number(1, 1, two_spaces=True)
    for c in range(1, 14):
        ws.cell(row=2, column=c).border = BORDER
        ws.cell(row=2, column=c).font = F_META
        ws.cell(row=2, column=c).alignment = AL_LEFT if c <= 9 else AL_RIGHT
    ws.row_dimensions[2].height = 28

    # header rows 3-5
    for rng, val in (("A3:A5", "序号"), ("B3:B5", "项目编码"), ("C3:C5", "项目名称"),
                     ("D3:D5", "项目特征"), ("E3:F5", "计量\n单位"), ("G3:G5", "工程量"),
                     ("H4:H5", "综合单价"), ("I4:I5", "合价"), ("J5:K5", "人工费"),
                     ("L5:L5", "机械费"), ("M5:M5", "材料暂估价")):
        _merge_set(ws, rng, val, F_HEAD, AL_CENTER)
    _merge_set(ws, "H3:M3", "金额（元）", F_HEAD, AL_CENTER)
    _merge_set(ws, "J4:M4", "其中", F_HEAD, AL_CENTER)
    for r in (3, 4, 5):
        _style_range(ws, r, 1, 13, font=F_HEAD, align=AL_CENTER)
        ws.row_dimensions[r].height = 22 if r == 5 else 18

    r = 6
    for ch in unit.get("chapters", []):
        ws.merge_cells(start_row=r, start_column=3, end_row=r, end_column=13)
        ws.cell(row=r, column=3, value=ch["desc"])
        _style_range(ws, r, 1, 13, font=F_BOLD, align=AL_TOP_LEFT)
        ws.row_dimensions[r].height = 22
        r += 1
        for it in [x for x in unit["items"] if x.get("title_id") == ch["id"]]:
            vals = {1: int(it["seq"]), 2: it["code"], 3: it["description"], 4: it["spec"],
                    5: it["unit"], 7: it["quantity_str"]}
            for c in range(1, 14):
                cell = ws.cell(row=r, column=c, value=vals.get(c))
                cell.border = BORDER
                cell.font = F_BODY
                cell.alignment = AL_TOP_LEFT if c in (2, 3, 4) else (
                    AL_CENTER if c in (1, 5, 7) else AL_RIGHT)
            ws.row_dimensions[r].height = _height_for(it["spec"], widths[3], min_h=20)
            r += 1

    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=6)
    ws.cell(row=r, column=1, value="合   计")
    _style_range(ws, r, 1, 13, font=F_BOLD, align=AL_CENTER)
    ws.row_dimensions[r].height = 22
    return ws


def _write_measures(wb, unit, model):
    title = "表E.3.1 措施项目清单计价表【%s】" % unit["name"]
    widths = [13.88, 13.63, 2.5, 17.38, 7.5, 5.5, 8.5, 13.38]
    ws = _new_sheet(wb, title, widths, margins=(0.677083, 0.677083, 0.75, 0.0))
    _merge_set(ws, "A1:H1", "表 E.3.1 措施项目清单计价表", F_FORM_NO, AL_LEFT)
    ws.row_dimensions[1].height = 33
    ws.merge_cells("A2:B2")
    ws["A2"] = "工程名称：%s" % unit["name"]
    ws.merge_cells("C2:E2")
    ws["C2"] = "标段：%s" % model.project_name()
    ws.merge_cells("F2:H2")
    ws["F2"] = _page_number(1, 1, two_spaces=True)
    for c in range(1, 9):
        ws.cell(row=2, column=c).border = BORDER
        ws.cell(row=2, column=c).font = F_META
        ws.cell(row=2, column=c).alignment = AL_LEFT if c <= 5 else AL_RIGHT
    ws.row_dimensions[2].height = 28
    for rng, val in (("A3:A4", "序号"), ("B3:C4", "项目编码"), ("D3:D4", "项 目 名 称"),
                     ("E3:F4", "项目特征"), ("G3:G4", "价格\n（元）"), ("H3:H4", "备注")):
        _merge_set(ws, rng, val, F_HEAD, AL_CENTER)
    for r in (3, 4):
        _style_range(ws, r, 1, 8, font=F_HEAD, align=AL_CENTER)
        ws.row_dimensions[r].height = 24
    r = 5
    for m in unit["measures"]["rows"]:
        ws.cell(row=r, column=1, value=str(m["seq"]))
        ws.cell(row=r, column=2, value=m.get("code"))
        ws.cell(row=r, column=4, value=m.get("name"))
        ws.cell(row=r, column=8, value=m.get("remark"))
        for c in range(1, 9):
            cell = ws.cell(row=r, column=c)
            cell.border = BORDER
            cell.font = F_BOLD if m.get("kind") == "title" else F_BODY
            cell.alignment = AL_TOP_LEFT if c in (2, 4, 8) else AL_CENTER
        ws.row_dimensions[r].height = max(18, _height_for(m.get("remark"), widths[7], min_h=18))
        r += 1
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=6)
    ws.cell(row=r, column=1, value="合   计")
    ws.cell(row=r, column=8, value="--")
    for c in range(1, 9):
        ws.cell(row=r, column=c).border = BORDER
        ws.cell(row=r, column=c).font = F_BOLD
        ws.cell(row=r, column=c).alignment = AL_CENTER
    ws.row_dimensions[r].height = 22
    r += 1
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=8)
    ws.cell(row=r, column=1, value="注：措施项目清单费用构成详见本实施规定表 E.3.2、E.3.3，"
                                   "大型机械进出场及安拆费用组成见本实施规定表 E.3.5。").font = F_NOTE
    ws.row_dimensions[r].height = 20
    return ws


def _write_other(wb, unit, model):
    title = "表E.4.1 其他项目清单计价表【%s】" % unit["name"]
    widths = [14.5, 15.5, 6.38, 11.75, 10.63, 6.38, 4.5, 17.13]
    ws = _new_sheet(wb, title, widths)
    _merge_set(ws, "A1:H1", "表E.4.1 其他项目清单计价表", F_FORM_NO, AL_LEFT)
    ws.row_dimensions[1].height = 33
    ws.merge_cells("A2:B2")
    ws["A2"] = "工程名称：%s" % unit["name"]
    ws.merge_cells("C2:F2")
    ws["C2"] = "标段：%s" % model.project_name()
    ws.merge_cells("G2:H2")
    ws["G2"] = _page_number(1, 1, two_spaces=True)
    for c in range(1, 9):
        ws.cell(row=2, column=c).border = BORDER
        ws.cell(row=2, column=c).font = F_META
        ws.cell(row=2, column=c).alignment = AL_LEFT if c <= 6 else AL_RIGHT
    ws.row_dimensions[2].height = 28
    for rng, val in (("A3:A4", "序号"), ("B3:C4", "项目名称"), ("D3:D4", "暂估（暂定）金额（元）"),
                     ("E3:E4", "结算（确定）金额（元）"), ("F3:F4", "调整金额±\n（元）"),
                     ("G3:G4", ""), ("H3:H4", "备注")):
        _merge_set(ws, rng, val, F_HEAD, AL_CENTER)
    for r in (3, 4):
        _style_range(ws, r, 1, 8, font=F_HEAD, align=AL_CENTER)
        ws.row_dimensions[r].height = 24
    r = 5
    for o in [x for x in unit["other_items"] if not x["hidden"]]:
        ws.cell(row=r, column=1, value=str(o["seq_display"]))
        ws.cell(row=r, column=2, value=o["name"])
        if o.get("remark") is not None:
            ws.cell(row=r, column=8, value=o["remark"])
        for c in range(1, 9):
            cell = ws.cell(row=r, column=c)
            cell.border = BORDER
            cell.font = F_BODY
            cell.alignment = AL_TOP_LEFT if c in (2, 8) else AL_CENTER
        ws.row_dimensions[r].height = max(18, _height_for(o.get("remark"), widths[7], min_h=18))
        r += 1
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=7)
    ws.cell(row=r, column=1, value="合    计")
    _style_range(ws, r, 1, 8, font=F_BOLD, align=AL_CENTER)
    ws.row_dimensions[r].height = 22
    return ws


def _write_vat(wb, unit, model):
    title = "表E.5.1 增值税计价表【%s】" % unit["name"]
    widths = [7.38, 0.38, 8.75, 8.63, 12.75, 16.75, 5.13, 3.5, 6.38, 7.5, 9.63]
    ws = _new_sheet(wb, title, widths)
    ws.row_dimensions[1].height = 18
    _merge_set(ws, "A2:K2", "表E.5.1 增值税计价表", F_FORM_NO, AL_LEFT)
    ws.row_dimensions[2].height = 30
    ws.merge_cells("A3:C3")
    ws["A3"] = "工程名称：%s" % unit["name"]
    ws.merge_cells("D3:H3")
    ws["D3"] = "标段：%s" % model.project_name()
    ws.merge_cells("I3:K3")
    ws["I3"] = _page_number(1, 1, two_spaces=False)
    for c in range(1, 12):
        ws.cell(row=3, column=c).border = BORDER
        ws.cell(row=3, column=c).font = F_META
        ws.cell(row=3, column=c).alignment = AL_LEFT if c <= 8 else AL_RIGHT
    ws.row_dimensions[3].height = 28
    for rng, val in (("A4:A4", "序号"), ("B4:C4", "项目名称"), ("D4:G4", "计算基数说明"),
                     ("H4:I4", "计算基础"), ("J4:J4", "税率(%)"), ("K4:K4", "金额(元)")):
        _merge_set(ws, rng, val, F_HEAD, AL_CENTER)
    _style_range(ws, 4, 1, 11, font=F_HEAD, align=AL_CENTER)
    ws.row_dimensions[4].height = 24
    v = unit.get("vat") or {}
    base_text = model.vat_base_text(v.get("base_expr") or "")
    ws.cell(row=5, column=1, value="1")
    ws.merge_cells("B5:C5")
    ws.cell(row=5, column=2, value="增值税")
    ws.merge_cells("D5:G5")
    ws.cell(row=5, column=4, value=base_text)
    ws.cell(row=5, column=10, value=fmt_ratio(v.get("ratio")) or None)
    for c in range(1, 12):
        cell = ws.cell(row=5, column=c)
        cell.border = BORDER
        cell.font = F_BODY
        cell.alignment = AL_TOP_LEFT if c in (4,) else AL_CENTER
    ws.row_dimensions[5].height = 24
    ws.merge_cells("A6:H6")
    ws.cell(row=6, column=1, value="合    计")
    for c in range(1, 12):
        cell = ws.cell(row=6, column=c)
        cell.border = BORDER
        cell.font = F_BOLD
        cell.alignment = AL_CENTER
    ws.row_dimensions[6].height = 22
    return ws


def build_from_scratch(model, out_path):
    wb = Workbook()
    wb.remove(wb.active)
    project = model.project_name()
    _write_cover(wb, "表B.1.1 招标工程量清单封面", project)
    _write_preface(wb, "表C.1.1 招标工程量清单扉页", project, project)
    for unit in model.units:
        un = unit["name"]
        _write_cover(wb, "表B.1.1 招标工程量清单封面【%s】" % un, un, unit_cover=True)
        _write_preface(wb, "表C.1.1 招标工程量清单扉页【%s】" % un, un, project)
        _write_summary(wb, unit, model)
        _write_boq(wb, unit, model)
        _write_measures(wb, unit, model)
        _write_other(wb, unit, model)
        _write_vat(wb, unit, model)
    wb.properties.creator = "GBQ7→Excel 转换技能（GSPModel 原生解析）"
    wb.properties.title = "%s - 招标工程量清单（报表式）" % project
    wb.active = 0
    wb.save(out_path)
    return out_path


# =========================================================================== #
# entry
# =========================================================================== #
def build_report(model, out_path, template_path=None, allow_fallback=True):
    """Build report workbook. Returns (out_path, mode, info).

    mode is ``"template"`` or ``"builtin"``; if the supplied template cannot be
    applied and ``allow_fallback`` is True, returns ``"builtin"`` with reason.
    """
    if template_path:
        try:
            build_from_template(model, template_path, out_path)
            return out_path, "template", {"template": str(template_path)}
        except TemplateMismatch as exc:
            if not allow_fallback:
                raise
            build_from_scratch(model, out_path)
            return out_path, "builtin", {"template": str(template_path),
                                         "fallback_reason": str(exc)}
    build_from_scratch(model, out_path)
    return out_path, "builtin", {}
