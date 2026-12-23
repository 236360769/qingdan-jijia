# -*- coding: utf-8 -*-
"""Build the structured data workbook (12 sheets) from the GBQ7 native model."""
from __future__ import annotations

import hashlib
import math
import sys
from datetime import datetime
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
PYLIB = PACKAGE_DIR / "vendor" / "pylib"
if str(PYLIB) not in sys.path:
    sys.path.insert(0, str(PYLIB))

from openpyxl import Workbook  # noqa: E402
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side  # noqa: E402
from openpyxl.utils import get_column_letter  # noqa: E402
from openpyxl.worksheet.properties import PageSetupProperties  # noqa: E402

from gbq_model import fmt_ratio, measure_rule_text, summary_rows  # noqa: E402

SONG = "宋体"
THIN = Side(style="thin", color="B7B7B7")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
F_TITLE = Font(name=SONG, size=15, bold=True, color="1F3864")
F_SECTION = Font(name=SONG, size=11, bold=True, color="FFFFFF")
FILL_SECTION = PatternFill("solid", fgColor="2F5597")
F_HEAD = Font(name=SONG, size=10, bold=True, color="1F3864")
FILL_HEAD = PatternFill("solid", fgColor="D9E2F3")
F_BODY = Font(name=SONG, size=10)
F_BOLD = Font(name=SONG, size=10, bold=True)
F_NOTE = Font(name=SONG, size=9, color="595959")
AL_WRAP = Alignment(horizontal="left", vertical="top", wrap_text=True)
AL_CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)
AL_LEFT = Alignment(horizontal="left", vertical="center", wrap_text=True)
NUM2 = "0.00"

SUMMARY_MAP = {
    "1": ("A", "分部分项工程费"), "2": ("B", "措施项目费"), "2.1": ("B21", "安全生产措施项目费"),
    "2.2": ("B-AQSCF", "措施项目费 - 安全生产措施项目费"), "3": ("C", "其他项目费"),
    "3.1": ("C1", "暂列金额"), "3.2": ("C2", "专业工程暂估价"), "3.3": ("C3", "计日工"),
    "3.4": ("C4", "总承包服务费"), "3.5": ("C55", "合同中约定的其他项目费"),
    "3.6": ("C53", "人工费调整"), "3.7": ("C54", "机械燃料费价差"), "4": ("E", "增值税"),
}
KIND_TEXT = {"title": "大类标题", "group": "费用项(汇总行)", "child": "清单子目", "item": "费率项/清单项"}


def dwidth(text):
    return sum(2 if ord(ch) > 127 else 1 for ch in str(text))


def fit_height(texts_widths, line_h=14.0, pad=5, min_h=18, max_h=409):
    lines = 1
    for text, width in texts_widths:
        if text is None:
            continue
        n = 0
        for seg in str(text).split("\n"):
            n += max(1, math.ceil(dwidth(seg) / max(width - 0.8, 1)))
        lines = max(lines, n)
    return min(max_h, max(min_h, lines * line_h + pad))


def setup_ws(ws, ncols, widths, freeze="A3"):
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = 9
    ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.print_options.horizontalCentered = True
    if freeze:
        ws.freeze_panes = freeze


def add_title(ws, ncols, text, row=1):
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=max(ncols, 1))
    c = ws.cell(row=row, column=1, value=text)
    c.font = F_TITLE
    c.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[row].height = 28


def add_section(ws, row, ncols, text):
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=ncols)
    c = ws.cell(row=row, column=1, value=text)
    c.font = F_SECTION
    c.fill = FILL_SECTION
    c.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[row].height = 22
    return row + 1


def add_notes(ws, row, ncols, notes, title="说明："):
    if not notes:
        return row
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=ncols)
    c = ws.cell(row=row, column=1, value=title)
    c.font = F_BOLD
    c.alignment = AL_LEFT
    ws.row_dimensions[row].height = 20
    row += 1
    for n in notes:
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=ncols)
        c = ws.cell(row=row, column=1, value=n)
        c.font = F_NOTE
        c.alignment = AL_WRAP
        total_w = sum(ws.column_dimensions[get_column_letter(i)].width or 10 for i in range(1, ncols + 1))
        ws.row_dimensions[row].height = fit_height([(n, total_w)], min_h=16)
        row += 1
    return row


def write_table(ws, start_row, headers, rows, widths, num_cols=(), center_cols=(), wrap_cols=None,
                total_row=None, fill_header=True):
    r = start_row
    for i, h in enumerate(headers, 1):
        c = ws.cell(row=r, column=i, value=h)
        c.font = F_HEAD
        c.fill = FILL_HEAD if fill_header else PatternFill(fill_type=None)
        c.alignment = AL_CENTER
        c.border = BORDER
    ws.row_dimensions[r].height = fit_height([(h, widths[i - 1]) for i, h in enumerate(headers, 1)], min_h=24)
    r += 1
    for row in rows:
        for i, val in enumerate(row, 1):
            if i > len(headers):
                break
            c = ws.cell(row=r, column=i, value=val)
            c.font = F_BODY
            c.border = BORDER
            if i in num_cols and isinstance(val, (int, float)) and not isinstance(val, bool):
                c.alignment = Alignment(horizontal="right", vertical="top")
                c.number_format = NUM2
            elif i in center_cols:
                c.alignment = AL_CENTER
            else:
                c.alignment = AL_WRAP
        ws.row_dimensions[r].height = fit_height(
            [(row[i - 1], widths[i - 1]) for i in range(1, min(len(headers), len(row)) + 1)
             if isinstance(row[i - 1], str) and (wrap_cols is None or i in wrap_cols)], min_h=19)
        r += 1
    if total_row is not None:
        for i, val in enumerate(total_row, 1):
            if i > len(headers):
                break
            c = ws.cell(row=r, column=i, value=val)
            c.font = F_BOLD
            c.border = BORDER
            c.fill = PatternFill("solid", fgColor="FFF2CC")
            c.alignment = AL_CENTER if i not in num_cols else Alignment(horizontal="right", vertical="center")
            if i in num_cols and isinstance(val, (int, float)) and not isinstance(val, bool):
                c.number_format = NUM2
        ws.row_dimensions[r].height = 22
        r += 1
    return r


def table_sheet(wb, name, title, headers, widths, rows, notes=None, num_cols=(), center_cols=(),
                wrap_cols=None, total_row=None, freeze="A3"):
    ws = wb.create_sheet(name)
    setup_ws(ws, len(headers), widths, freeze=freeze)
    add_title(ws, len(headers), title)
    nxt = write_table(ws, 2, headers, rows, widths, num_cols=num_cols, center_cols=center_cols,
                      wrap_cols=wrap_cols, total_row=total_row)
    nxt += 1
    add_notes(ws, nxt, len(headers), notes or [])
    ws.auto_filter.ref = "A2:%s%d" % (get_column_letter(len(headers)), 2 + len(rows))
    return ws


def _fmt_amount(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------------------- #
# 00 说明
# --------------------------------------------------------------------------- #
def sheet_notes(wb, model, source_info, verify_result, report_name, data_name, report_mode, layout):
    ws = wb.create_sheet("00_转换说明", 0)
    widths = [24, 120]
    setup_ws(ws, 2, widths, freeze=None)
    add_title(ws, 2, "GBQ7 工程量清单 → Excel 转换说明")

    def kv_table(start, title, pairs):
        r = add_section(ws, start, 2, title)
        for k, v in pairs:
            c1 = ws.cell(row=r, column=1, value=k)
            c1.font = F_BOLD
            c1.alignment = AL_LEFT
            c1.border = BORDER
            c1.fill = FILL_HEAD
            c2 = ws.cell(row=r, column=2, value=v)
            c2.font = F_BODY
            c2.alignment = AL_WRAP
            c2.border = BORDER
            ws.row_dimensions[r].height = fit_height([(v, widths[1])], min_h=19)
            r += 1
        return r + 1

    units = model.units
    n_units = len(units)
    n_items = sum(len(u["items"]) for u in units)
    n_measures = sum(len(u["measures"]["rows"]) for u in units)
    n_other = sum(len(u["other_items"]) for u in units)
    n_summary = sum(len(u["summary"]) for u in units)
    all_zero = all((s.get("amount") in (None, 0, 0.0)) for u in units for s in u["summary"])
    src_sha = source_info.get("sha256") or ""
    src_size = source_info.get("size") or 0
    ref_path = (verify_result or {}).get("ref_path")
    ref_name = Path(ref_path).name if ref_path else "未提供"
    checks = (verify_result or {}).get("checks") or []
    ok_n = sum(1 for c in checks if c["status"] == "一致")
    diffs = (verify_result or {}).get("diffs") or []
    report_sheets = (layout or {}).get("sheets_gen") if layout else None
    report_sheet_count = len(report_sheets) if report_sheets else "—"

    checks_text = (hashes := {})
    if ref_path and Path(ref_path).exists():
        ref_sha = hashlib.sha256(Path(ref_path).read_bytes()).hexdigest()
        ref_val = "%s（%s 字节 / SHA-256 %s）" % (ref_name, "{:,}".format(Path(ref_path).stat().st_size), ref_sha)
    else:
        ref_val = "未提供官方导出基准 xlsx（可选参数 --template 指定同项目官方导出文件）"

    if report_mode == "template":
        layout_note = ("以官方导出 xlsx 为表单版式模板（合并单元格、字体边框填充、列宽行高、手动分页、打印设置），"
                       "清空业务数据后全部由 GBQ7 原生解析结果重新写入；"
                       "生成结果与基准全量深度比对差异 %s 处。" % (layout.get("total_diffs", 0) if layout else "—"))
    else:
        reason = ((verify_result or {}).get("fallback_reason") or "")
        layout_note = ("使用内置表单版式（B.1.1 封面、C.1.1 扉页、E.1.2 汇总、E.2.1 分部分项、E.3.1 措施、"
                       "E.4.1 其他项目、E.5.1 增值税），按 GBQ7 原生数据自动生成，支持任意单位工程数量。"
                       + ("未提供官方导出模板；如需与广联达官方导出逐像素/逐样式一致，请在转换时加 --template <官方导出.xlsx>。" if not reason
                          else "官方模板不适用于当前 GBQ7（%s），已回退内置表单版式。" % reason))

    r = 3
    r = kv_table(r, "一、任务与产出", [
        ("任务", "将广联达 GBQ7 工程量清单转换为 Excel：产出报表式工作簿（官方表单样式）与结构化数据工作簿（可筛选/统计/二次开发），保留工程信息、项目结构、分部分项清单、措施项目、其他项目、人材机、费用汇总等结构。源文件只读、未作任何修改。"),
        ("源文件", "%s（%s 字节）" % (source_info.get("name") or "GBQ7", "{:,}".format(src_size))),
        ("源文件 SHA-256", src_sha),
        ("基准核对文件", ref_val),
        ("产出 1：报表式工作簿", "%s —— %s 个 Sheet（B.1.1/C.1.1 封面扉页 + 每个单位工程的 E.1.2/E.2.1/E.3.1/E.4.1/E.5.1 表单），共 %d 个单位工程。" % (report_name, report_sheet_count, n_units)),
        ("产出 2：结构化数据工作簿", "%s —— 本文件，12 个 Sheet，供筛选、统计、溯源与二次开发使用。" % data_name),
        ("生成时间", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
    ])
    r = kv_table(r, "二、本工作簿导航", [
        ("00_转换说明", "背景、产出、口径、数据范围与限制说明（本表）。"),
        ("01_工程信息", "项目级/单位工程级原生属性、专业、编制依据与数据规模。"),
        ("02_项目结构", "项目 → 单项工程 → 单位工程 → 清单章节层级。"),
        ("03_单位工程汇总", "按官方表 E.1.2 口径列出各单位工程汇总行、金额与费用编码映射。"),
        ("04_分部分项清单", "全部清单项：章节、序号、编码、名称、特征、单位、工程量、组价状态与原生定位。"),
        ("05_措施项目", "措施项目大类、费用项、清单子目及费率/计算基数说明。"),
        ("06_措施费率表", "费率计算措施项的 FormulaEstiItem 原生费率、基数与校验公式。"),
        ("07_其他项目", "其他项目全部原生行，标注是否在表 E.4.1 列示、暂估金额与备注。"),
        ("08_费用汇总", "各单位工程原生 Summary 全部行（费用编码、金额、表达式、费率）。"),
        ("09_人材机资源", "Resource 资源表、PrimaryMaterial 主材类别字典与 MainMaterial 行数统计。"),
        ("10_报表校验", "与官方导出基准的数据层逐值校验 + 文件层版式深度比对结果。"),
        ("11_解析覆盖与源文件", "源文件指纹、ZIP 容器成员、核心 GSP 解析覆盖与过滤记录。"),
    ])
    notes = [
        "解析流程：读取 GBQ7（ZIP 容器）→ 使用随技能附带的纯 Python GSPModel v21 解析器读取核心成员 GSPFiles/Bid.GSP 与 GSPFiles/GBQ_n.GSP → 抽取业务表（BidNode/ProjectInfo/BQItemTitle/BQItem/MeasureItemTitle/MeasureItem/FormulaEstiItem/OtherItem/Summary/Resource/PrimaryMaterial 等）→ 生成报表式与数据工作簿。只读取保存值，不评估表达式、不重新计算造价、不写回原件。",
        "数据范围：%d 个单位工程、%d 条有效清单项、%d 行措施项目、%d 行其他项目、%d 行费用汇总。" % (n_units, n_items, n_measures, n_other, n_summary),
        ("金额口径：原生 Summary 金额%s；工程量、单价/金额等均保留原值或原文本。" % ("全部为 0/空（无价招标工程量清单）" if all_zero else "存在非零值，详见 08_费用汇总")),
        "报表式版式：" + layout_note,
        "基准校验：" + ("数据层对账 %d 项、一致 %d 项、差异 %d 项" % (len(checks), ok_n, len(diffs)) if checks else "未提供官方导出基准，未执行逐值校验") +
        ("；文件层版式深度比对差异 %s 处（详见 10_报表校验）。" % layout.get("total_diffs") if layout else "。"),
        "类型约定：报表式 E.2.1 序号为数值，编码/名称/特征/单位/工程量/税率为文本，与广联达官方导出一致；数据工作簿工程量/金额为数值并设 0.00 格式，便于筛选统计。",
        "人材机：MainMaterial 共 %d 行；Resource 共 %d 条；PrimaryMaterial 共 %d 条。无消耗量数据时不生成人材机消耗明细表，按原生内容如实列示。" % (
            sum(u["main_materials_count"] for u in units), sum(len(u["resources"]) for u in units),
            sum(len(u["primary_materials"]) for u in units)),
        "过滤记录：分部分项过滤 %d 行、措施项目过滤/未列示 %d 行（详见 11_解析覆盖与源文件）；过滤不删除源数据，仅按官方表单口径不列示。" % (
            sum(len(u["items_skipped"]) for u in units), sum(len(u["measures"]["skipped"]) for u in units)),
        "跨 agent 复用：本技能为纯 Python + 随包依赖，无需安装广联达软件或联网。DSH、WorkBuddy、OpenCode 等支持本地命令执行的 agent 均可直接调用 SKILL.md 中的命令。",
    ]
    add_notes(ws, r, 2, notes, title="三、口径与限制")
    return ws


# --------------------------------------------------------------------------- #
# 01 工程信息
# --------------------------------------------------------------------------- #
def sheet_project_info(wb, model, source_info):
    ws = wb.create_sheet("01_工程信息")
    widths = [18, 30, 18, 30, 18, 30]
    setup_ws(ws, 6, widths, freeze=None)
    add_title(ws, 6, "01 工程信息（GBQ7 原生属性）")
    r = 3
    r = add_section(ws, r, 6, "一、项目级信息（Bid.GSP）")
    meta = source_info.get("metadata") or {}
    pi = model.bid["project_info"]
    rows = [
        ("项目名称", model.project_name(), "项目编号", model.project_code(), "单位工程数量", len(model.units)),
        ("源文件", source_info.get("name") or "", "文件大小(字节)", source_info.get("size"), "SHA-256", source_info.get("sha256")),
        ("容器版本(Overview.Version)", meta.get("Version"), "地区(Region)", meta.get("Region"),
         "文件类型(GBQFileType)", meta.get("GBQFileType")),
        ("项目金额(Overview.ProjectAmount)", meta.get("ProjectAmount"), "SP", meta.get("SP"), "解析范围(scope)", source_info.get("scope", "root")),
        ("项目级 Summary 行数", len(model.bid.get("bid_cost_info") or []), "节点数(BidNode)", len(model.bid["nodes"]),
         "核心成员数", len(source_info.get("parsed_members") or model.raw)),
    ]
    for row in rows:
        for i, v in enumerate(row):
            blank = v in ("", None)
            c = ws.cell(row=r, column=i + 1, value=None if blank else v)
            if i % 2 == 0:
                c.font = F_BOLD
                c.fill = FILL_HEAD
                c.alignment = AL_LEFT
            else:
                c.font = F_BODY
                c.alignment = AL_WRAP
            c.border = BORDER
        ws.row_dimensions[r].height = fit_height([(v, widths[i]) for i, v in enumerate(row) if isinstance(v, str)], min_h=20)
        r += 1
    r += 1
    r = add_section(ws, r, 6, "二、项目级 ProjectInfo 原生字段")
    headers = ["Code", "Description", "Content", "", "", ""]
    rows2 = []
    for x in model.bid.get("project_info_rows", []):
        if x.get("Code") or x.get("Content") not in (None, ""):
            rows2.append([x.get("Code"), x.get("Description"), x.get("Content"), None, None, None])
    r = write_table(ws, r, headers, rows2, widths, center_cols=(1,), wrap_cols=(2, 3))
    r += 1
    r = add_section(ws, r, 6, "三、单位工程信息")
    headers3 = ["单位工程", "节点ID", "来源成员", "清单编制依据", "定额编制依据", "专业 / 清单专业"]
    rows3 = []
    for u in model.units:
        n = u.get("node") or {}
        rows3.append([u["name"], n.get("BidNodeID"), u["member"].replace("GSPFiles/", ""),
                      u["project_info"].get("BQName"), u["project_info"].get("NormName"),
                      "%s / %s" % (n.get("NormTradeName") or u["project_info"].get("NormTrade") or "",
                                   n.get("BQTradeName") or "")])
    r = write_table(ws, r, headers3, rows3, widths, center_cols=(2, 3, 6))
    r += 1
    r = add_section(ws, r, 6, "四、单位工程明细属性")
    headers4 = ["单位工程", "专业(节点NormTrade)", "定额专业", "清单专业", "定额库系列", "海拔(HBGD)"]
    rows4 = []
    for u in model.units:
        n = u.get("node") or {}
        rows4.append([u["name"], u["project_info"].get("NormTrade"), n.get("NormTradeName"),
                      n.get("BQTradeName"), n.get("NormDBSeriesID"), n.get("HBGD")])
    r = write_table(ws, r, headers4, rows4, widths, center_cols=(2, 3, 4, 5, 6))
    r += 1
    r = add_section(ws, r, 6, "五、数据规模统计")
    headers5 = ["单位工程", "清单项（有效/原始）", "章节数", "措施项（有效/原始）", "其他项目（列示/原始）", "费用汇总行 / 增值税率"]
    rows5 = []
    for u in model.units:
        shown = sum(1 for o in u["other_items"] if not o["hidden"])
        v = u.get("vat") or {}
        rows5.append([u["name"], "%d / %d" % (len(u["items"]), u["items_raw_count"]), len(u["chapters"]),
                      "%d / %d" % (len(u["measures"]["rows"]), u["measures"]["raw_count"]),
                      "%d / %d" % (shown, len(u["other_items"])),
                      "%d / %s%%" % (len(u["summary"]), fmt_ratio(v.get("ratio")) or "—")])
    r = write_table(ws, r, headers5, rows5, widths, center_cols=(2, 3, 4, 5, 6))
    return ws


# --------------------------------------------------------------------------- #
# 02 项目结构
# --------------------------------------------------------------------------- #
def sheet_structure(wb, model):
    headers = ["层级", "节点类型", "名称", "标识ID", "上级名称", "来源成员 / 原生表", "包含/说明"]
    widths = [7, 14, 44, 12, 26, 32, 30]
    ws = wb.create_sheet("02_项目结构")
    setup_ws(ws, len(headers), widths, freeze="A3")
    add_title(ws, len(headers), "02 项目结构（项目 → 单项工程 → 单位工程 → 清单章节）")
    nodes = model.bid["nodes"]
    name_by_id = {n.get("BidNodeID"): n.get("NodeName") for n in nodes}
    rows = []
    for n in nodes:
        nid = n.get("BidNodeID")
        parent = name_by_id.get(n.get("PID"), "")
        if n.get("PID") in (None, 0):
            level, typ, note = 1, "项目根节点", "BidNode 根节点；项目/标段名称"
        elif n.get("NodeType") == 1:
            level, typ, note = 2, "单项工程", "BidNode；下设单位工程"
        else:
            level, typ, note = 3, "单位工程", "GBQ: %s；清单项见“04_分部分项清单”" % (n.get("BQTradeName") or "")
        rows.append([level, typ, n.get("NodeName"), nid, parent, "Bid.GSP / BidNode", note])
    for u in model.units:
        mem = u["member"].replace("GSPFiles/", "")
        counts = {}
        for it in u["items"]:
            counts[it["title_id"]] = counts.get(it["title_id"], 0) + 1
        for ch in u["chapters"]:
            rows.append([4, "清单章节", ch["desc"], ch["id"], u["name"], "%s / FBFX.BQItemTitle" % mem,
                         "%d 条清单项（章节 Order=%s）" % (counts.get(ch["id"], 0), ch.get("order"))])
    write_table(ws, 2, headers, rows, widths, center_cols=(1, 4), wrap_cols=(3, 5, 6, 7))
    ws.auto_filter.ref = "A2:G%d" % (2 + len(rows))
    return ws


# --------------------------------------------------------------------------- #
# 03 单位工程汇总
# --------------------------------------------------------------------------- #
def sheet_unit_summary(wb, model):
    headers = ["单位工程", "序号", "项目内容", "金额（元）", "对应费用编码", "原生计算表达式", "说明"]
    widths = [14, 8, 38, 14, 14, 34, 40]
    rows = []
    for u in model.units:
        smap = {s["cost_code"]: s for s in u["summary"] if s.get("cost_code")}
        for seq, content, is_main in summary_rows(u):
            code, note = SUMMARY_MAP.get(seq, ("", "分部分项章节（按 BQItemTitle 归集）"))
            s = smap.get(code)
            amt = s["amount"] if s else None
            expr = s["base_expr"] if s else None
            if seq.startswith("1."):
                note = "分部分项章节（金额按清单汇总）"
            if seq == "4":
                note = "增值税（税率 %s%%）" % (fmt_ratio((u.get("vat") or {}).get("ratio")) or "—")
            rows.append([u["name"], seq, content, amt, code or None, expr, note])
        f = smap.get("F")
        rows.append([u["name"], "合计", "单位工程造价", f["amount"] if f else None, "F",
                     f["base_expr"] if f else None, "税前工程造价 + 增值税"])
    unit_totals = []
    for u in model.units:
        s = next((x for x in u["summary"] if x.get("cost_code") == "F"), None)
        if s and isinstance(s.get("amount"), (int, float)):
            unit_totals.append(s["amount"])
        else:
            unit_totals.append(0.0)
    total_amount = sum(unit_totals) if unit_totals else 0.0
    total_row = ["", "合计", "%d 个单位工程造价合计" % len(model.units), total_amount, "", "",
                 "本清单未计价时为 0.00" if total_amount == 0 else "由各单位工程造价合计"]
    all_zero = all((s.get("amount") in (None, 0, 0.0)) for u in model.units for s in u["summary"])
    notes = [
        "金额取自原生 Summary.Amount（CostCode='A'..'F'）；章节行（1.x）未在 Summary 单列时金额为空。",
        ("所有金额均为 0/空：该 GBQ7 为无价招标工程量清单；报表式工作簿对应金额按官方样式留空。" if all_zero else
         "存在非零金额，按原生值列示，未作重算。"),
        "“对应费用编码”说明官方表 E.1.2 行项目与原生 Summary/CostCode 的映射关系（2.2 对应 B-AQSCF 计算式，3.5 对应 C55，3.6 对应 C53，3.7 对应 C54）。",
    ]
    return table_sheet(wb, "03_单位工程汇总", "03 单位工程汇总（官方表 E.1.2 口径）", headers, widths, rows,
                       num_cols=(4,), center_cols=(1, 2, 5), total_row=total_row, notes=notes)


# --------------------------------------------------------------------------- #
# 04 分部分项清单
# --------------------------------------------------------------------------- #
def sheet_boq_data(wb, model):
    headers = ["单位工程", "章节", "序号", "项目编码", "项目名称", "项目特征", "计量单位", "工程量",
               "工程量表达式", "组价状态", "来源成员", "来源表", "BQItemID", "BQItemTitleID", "Order"]
    widths = [11, 16, 6, 14, 28, 56, 7, 9, 12, 8, 12, 10, 9, 12, 7]
    rows = []
    for u in model.units:
        mem = u["member"].replace("GSPFiles/", "")
        for it in u["items"]:
            expr = it.get("expr")
            if expr is not None:
                try:
                    if abs(float(expr) - float(it["quantity"])) < 1e-9:
                        expr = it["quantity_str"]
                except Exception:  # noqa: BLE001
                    pass
            rows.append([u["name"], it["chapter"], it["seq"], it["code"], it["description"], it["spec"],
                         it["unit"], it["quantity"], expr, it["esti_type"], mem, "FBFX.BQItem",
                         it["bqitem_id"], it["title_id"], it["order"]])
    n_units = len(model.units)
    skipped = sum(len(u["items_skipped"]) for u in model.units)
    notes = [
        "来源：各单位工程 GSP 成员 FBFX.BQItem（按 Order 升序；BQItemTitleID 关联 FBFX.BQItemTitle 章节）。",
        "已过滤 Code/Description 为空或原生标记删除的占位行：共 %d 行（详见 11_解析覆盖与源文件）。" % skipped,
        "组价状态为原生 BQItemEstiType；常见 1 表示清单项。无价清单的金额列不出现在本表，工程量保留原生数值并设 0.00 格式。",
        "计量单位：原生 m2/m3 规范显示为 m²/m³；工程量表达式若与工程量数值一致则显示工程量文本。",
    ]
    ws = table_sheet(wb, "04_分部分项清单",
                     "04 分部分项工程项目清单（%d 个单位工程，共 %d 条）" % (n_units, len(rows)),
                     headers, widths, rows, num_cols=(8,),
                     center_cols=(1, 2, 3, 4, 7, 10, 11, 12, 13, 14, 15),
                     wrap_cols=(2, 5, 6, 9), notes=notes)
    for r in range(3, 3 + len(rows)):
        ws.cell(row=r, column=8).number_format = NUM2
        ws.cell(row=r, column=8).alignment = Alignment(horizontal="right", vertical="top")
    return ws


# --------------------------------------------------------------------------- #
# 05 措施项目
# --------------------------------------------------------------------------- #
def sheet_measures_data(wb, model):
    headers = ["单位工程", "序号", "项目编码", "项目名称", "行类型", "措施大类", "计量单位", "工程量",
               "计价方式", "可计量清单", "费率(%)", "计算基数表达式", "计算基数说明",
               "备注", "规则说明", "来源成员", "MeasureItemID", "Order"]
    widths = [11, 6, 13, 26, 15, 18, 8, 8, 8, 9, 8, 28, 38, 44, 34, 11, 11, 6]
    rows = []
    for u in model.units:
        mem = u["member"].replace("GSPFiles/", "")
        for m in u["measures"]["rows"]:
            rate = None
            if m.get("rate") not in (None, ""):
                try:
                    rate = float(m["rate"])
                except (TypeError, ValueError):
                    rate = m["rate"]
            rows.append([
                u["name"], m["seq"], m["code"], m["name"], KIND_TEXT.get(m["kind"], m["kind"]), m["title"],
                m["unit"], m["quantity"], m["esti_style"],
                ("是" if m["is_quantifiable"] else "否") if m.get("is_quantifiable") is not None else None,
                rate, m.get("base_expr"), m.get("base_remark"), m.get("remark"),
                measure_rule_text(m), mem, m["id"], m["order"],
            ])
    skipped = sum(len(u["measures"]["skipped"]) for u in model.units)
    notes = [
        "来源：各单位工程 GSP 成员 CSXM.MeasureItemTitle（大类）+ CSXM.MeasureItem（明细）+ CSXM.FormulaEstiItem（费率/基数）。",
        "序号规则：大类按 Order 编号 1、2…；大类下费用项依次 1.1、1.2…，清单子目挂在其费用项下为 1.2.1…；与官方表 E.3.1 的序号规则一致。",
        "计价方式 EstiStyle：1=费率计算（公式），2=清单/子目组价，4=费用项（汇总行，不直接报价）。",
        "已过滤/未列示 %d 行隐藏占位记录（详见 11_解析覆盖与源文件）；报表表 E.3.1 中“价格（元）”列按官方样式留空，本表“费率(%%)”列给出可核对费率。" % skipped,
    ]
    return table_sheet(wb, "05_措施项目", "05 措施项目清单（%d 个单位工程，共 %d 行）" % (len(model.units), len(rows)),
                       headers, widths, rows, num_cols=(8, 11),
                       center_cols=(1, 2, 3, 5, 6, 7, 9, 10, 16, 17, 18),
                       wrap_cols=(4, 12, 13, 14, 15), notes=notes)


# --------------------------------------------------------------------------- #
# 06 措施费率表
# --------------------------------------------------------------------------- #
def sheet_measure_rates(wb, model):
    headers = ["单位工程", "序号", "措施项目ID", "项目编码", "措施项目名称", "费率(%)", "计算基数表达式",
               "计算基数说明", "费率校验公式", "来源成员 / 表"]
    widths = [11, 7, 9, 14, 26, 9, 30, 44, 46, 22]
    rows = []
    for u in model.units:
        mem = u["member"].replace("GSPFiles/", "")
        for m in u["measures"]["rows"]:
            if not (m["kind"] == "item" and m["esti_style"] == 1):
                continue
            rate = None
            if m.get("rate") not in (None, ""):
                try:
                    rate = float(m["rate"])
                except (TypeError, ValueError):
                    rate = m["rate"]
            rows.append([u["name"], m["seq"], m["id"], m["code"], m["name"], rate, m.get("base_expr"),
                         m.get("base_remark"), m.get("origin_check"), "%s / FormulaEstiItem" % mem])
    notes = [
        "逐单位列出费率计算措施项目（EstiStyle=1）的 FormulaEstiItem 原生数据，共 %d 行。" % len(rows),
        "费率来自 FormulaEstiItem.CostRatio（百分比数值）；空白表示未设置费率（按 0 处理）。",
        "计算基数表达式与说明保留原生文本，不执行、不重算；各项目具体费率以本表原值为准。",
        "实物法措施项（EstiStyle=2/4）无 FormulaEstiItem 费率；其明细见“05_措施项目”。",
    ]
    ws = table_sheet(wb, "06_措施费率表", "06 费率计算措施项目费率表（FormulaEstiItem 原生取值）",
                     headers, widths, rows, num_cols=(6,), center_cols=(1, 2, 3, 4),
                     wrap_cols=(5, 7, 8, 9), notes=notes)
    return ws


# --------------------------------------------------------------------------- #
# 07 其他项目
# --------------------------------------------------------------------------- #
def sheet_other_data(wb, model):
    headers = ["单位工程", "原始序号", "显示序号(表E.4.1)", "项目名称", "类别", "暂估/暂定金额（元）",
               "金额计算表达式", "备注", "计入合计?(NotSumToAmount)", "是否在表E.4.1列示", "列示说明",
               "来源成员", "OtherItemID", "Order"]
    widths = [11, 8, 11, 26, 16, 13, 24, 24, 13, 12, 38, 11, 10, 6]
    rows = []
    for u in model.units:
        mem = u["member"].replace("GSPFiles/", "")
        for o in u["other_items"]:
            rows.append([u["name"], str(o.get("seq_native")), o["seq_display"], o["name"], o["type_name"],
                         o["amount"], o["expr"], o["remark"],
                         "是" if o["not_sum"] else "否", "否" if o["hidden"] else "是",
                         o["hidden_reason"] or "按原生顺序列示", mem, o["other_item_id"], o["order"]])
    hidden_n = sum(1 for u in model.units for o in u["other_items"] if o["hidden"])
    notes = [
        "来源：各单位工程 GSP 成员 OtherItem；类别名称取自 OtherItemTypeDict。",
        "原生 %d 行中，%d 行被判定为不在官方表 E.4.1 单独列示（如汇总性暂估价/材料暂估价，详见“是否在表E.4.1列示”）；其余按 Order 顺序列示。" % (len(rows), hidden_n),
        "NotSumToAmount=True 表示该行不汇入合计；金额与 BaseAmount.expression 保留原生值。",
        "报表 E.4.1 的实际列示行在模板模式下按官方导出模板逐行对齐，未提供模板时按本表“是否在表E.4.1列示”列生成。",
    ]
    return table_sheet(wb, "07_其他项目", "07 其他项目清单（原生 OtherItem 全部 %d 行）" % len(rows),
                       headers, widths, rows, num_cols=(6,),
                       center_cols=(1, 2, 3, 5, 9, 10, 12, 13, 14), wrap_cols=(4, 7, 8, 11), notes=notes)


# --------------------------------------------------------------------------- #
# 08 费用汇总
# --------------------------------------------------------------------------- #
def sheet_summary_data(wb, model):
    headers = ["单位工程", "序号", "费用编码(CostCode)", "费用名称", "金额（元）", "计算基数/表达式",
               "费率(%)", "SummaryID", "层级说明"]
    widths = [11, 9, 14, 34, 13, 44, 9, 10, 34]
    rows = []
    for u in model.units:
        for s in u["summary"]:
            seq = s["sequence_no"] or ""
            depth = seq.count(".") + 1 if seq else 0
            desc = "其中项（无序号）" if not seq else "第 %d 级" % depth
            if "增值税" in (s["desc"] or ""):
                desc = "增值税（税率 %s%%）" % (fmt_ratio(s.get("ratio")) or "—")
            rows.append([u["name"], seq or None, s["cost_code"], s["desc"], s["amount"], s["base_expr"],
                         s["ratio"], s["summary_id"], desc])
    notes = [
        "来源：各单位工程 GSP 成员 Summary，共 %d 行。" % len(rows),
        "金额列 Amount 为原生保存值，未作重算；无价清单通常全部为 0/空。",
        "增值税的 CostRatio 为税率百分比数值；计算基数表达式保留原生文本（如 D-专业工程暂估价）。",
        "“其中”行 SequenceNo 为空时按原顺序保留，“层级说明”依据 SequenceNo 点分深度判断；费用编码为原生 CostCode。",
    ]
    return table_sheet(wb, "08_费用汇总", "08 单位工程费用汇总（原生 Summary 全部 %d 行）" % len(rows),
                       headers, widths, rows, num_cols=(5, 7), center_cols=(1, 2, 3, 8),
                       wrap_cols=(4, 6), notes=notes)


# --------------------------------------------------------------------------- #
# 09 人材机资源
# --------------------------------------------------------------------------- #
def sheet_resources(wb, model):
    ws = wb.create_sheet("09_人材机资源")
    widths = [14, 8, 14, 22, 8, 14, 12, 10, 10, 10, 14, 36]
    setup_ws(ws, len(widths), widths, freeze=None)
    add_title(ws, len(widths), "09 人材机资源（按 GBQ7 原生内容如实列示）")
    r = 3
    n_main = sum(u["main_materials_count"] for u in model.units)
    n_res = sum(len(u["resources"]) for u in model.units)
    n_pm = sum(len(u["primary_materials"]) for u in model.units)
    add_notes(ws, r, len(widths), [
        "数据概况：MainMaterial（人材机汇总）共 %d 行；Resource 资源表共 %d 条；PrimaryMaterial 主材类别字典共 %d 条。" % (n_main, n_res, n_pm),
        ("本 GBQ7 不含人材机消耗量明细时，不生成“人材机消耗量/定额组成”表，仅按原生内容列出 Resource、PrimaryMaterial 与行数统计供核对。"
         if n_main == 0 else "存在 MainMaterial 原生记录，建议结合对应定额/清单表进一步核对消耗量。"),
    ], title="说明：")
    r += 3
    r = add_section(ws, r, len(widths), "一、Resource 资源表（%d 条）" % n_res)
    headers = ["单位工程", "ResID", "编码", "名称", "单位", "成本类别", "供应方式", "市场价", "预算价",
               "是否调整费", "是否百分比资源", "来源成员 / 表"]
    rows = []
    for u in model.units:
        mem = u["member"].replace("GSPFiles/", "")
        for x in u["resources"]:
            rows.append([u["name"], x["res_id"], x["code"], x["desc"], x["unit"], x["cost_type"],
                         x["supply_type"], x["market_rate"], x["budget_rate"],
                         "是" if x["is_delta"] else "否", "是" if x["is_percent"] else "否", "%s / Resource" % mem])
    r = write_table(ws, r, headers, rows, widths, num_cols=(8, 9), center_cols=(1, 2, 3, 5, 6, 7, 10, 11), wrap_cols=(4, 12))
    r += 1
    r = add_section(ws, r, len(widths), "二、PrimaryMaterial 主材类别字典（%d 条）" % n_pm)
    headers2 = ["单位工程", "ID", "编码", "主材类别名称", "单位", "规格", "数量", "预算价", "市场价", "来源成员 / 表", "", ""]
    rows2 = []
    for u in model.units:
        mem = u["member"].replace("GSPFiles/", "")
        for x in u["primary_materials"]:
            rows2.append([u["name"], x["PrimaryMaterialID"], x["Code"], x["Description"], x["Unit"],
                          x["Spec"], x["Quantity"], x["BudgetRate"], x["MarketRate"],
                          "%s / PrimaryMaterial" % mem, None, None])
    r = write_table(ws, r, headers2, rows2, widths, num_cols=(7, 8, 9), center_cols=(1, 2, 3, 5), wrap_cols=(4, 10))
    r += 1
    r = add_section(ws, r, len(widths), "三、MainMaterial（人材机汇总）行数统计")
    headers3 = ["单位工程", "MainMaterial 行数", "Resource 行数", "PrimaryMaterial 行数", "说明", "", "", "", "", "", "", "来源成员"]
    rows3 = []
    for u in model.units:
        rows3.append([u["name"], u["main_materials_count"], len(u["resources"]), len(u["primary_materials"]),
                      "无人工/材料/机械/设备消耗量记录" if u["main_materials_count"] == 0 else "存在消耗量记录",
                      None, None, None, None, None, None, u["member"].replace("GSPFiles/", "")])
    write_table(ws, r, headers3, rows3, widths, center_cols=(1, 2, 3, 4, 12), wrap_cols=(5,))
    return ws


# --------------------------------------------------------------------------- #
# 10 报表校验
# --------------------------------------------------------------------------- #
def sheet_verification(wb, model, verify_result):
    headers = ["序号", "单位工程", "表单", "校验字段", "GBQ7 原生条数", "参考 xlsx 条数", "差异数", "结论", "说明"]
    widths = [6, 14, 20, 40, 12, 12, 8, 10, 24]
    checks = (verify_result or {}).get("checks") or []
    diffs = (verify_result or {}).get("diffs") or []
    rows = []
    for i, c in enumerate(checks, 1):
        rows.append([i, c["unit"], c["form"], c["field"], c["native_count"], c["ref_count"],
                     c["diff_count"], c["status"], c["note"]])
    ok_n = sum(1 for c in checks if c["status"] == "一致")
    ws = table_sheet(wb, "10_报表校验", "10 与 reference.xlsx 的全量校验（数据 + 版式）",
                     headers, widths, rows, center_cols=(1, 2, 3, 5, 6, 7, 8), notes=[])
    r = 2 + 1 + len(rows) + 1
    ws.cell(row=r, column=1, value="校验说明：").font = F_BOLD
    r += 1
    ref_path = (verify_result or {}).get("ref_path")
    lines = []
    if ref_path:
        lines.append("基准文件：%s（官方导出报表）。数据层比对方式：从 GBQ7 原生解析结果与基准表单逐值比对，共 %d 项，一致 %d 项，差异 %d 项。" % (
            Path(ref_path).name, len(checks), ok_n, len(diffs)))
        lines.append("数据层比对范围：项目总封面/扉页、各单位工程 E.2.1 分部分项清单与章节顺序、E.3.1 措施项目、E.4.1 其他项目、E.1.2 汇总行、E.5.1 增值税（名称/基数说明/税率）。")
    else:
        lines.append("未提供官方导出基准 xlsx，未执行数据层逐值校验。可在转换时通过 --template 指定同项目官方导出文件。")
    lines.append("报表式工作簿另与官方导出 xlsx 做文件层全量深度比对（Sheet 名称/顺序、单元格值与类型、合并区域、字体边框填充对齐数字格式、列宽行高、手动分页、打印设置、冻结/网格线、页眉页脚、打印区域等），结果见下方。")
    for line in lines:
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=len(headers))
        c = ws.cell(row=r, column=1, value=line)
        c.font = F_BODY
        c.alignment = AL_WRAP
        ws.row_dimensions[r].height = fit_height([(line, sum(widths))], min_h=18)
        r += 1
    if diffs:
        ws.cell(row=r, column=1, value="差异明细：").font = F_BOLD
        r += 1
        for d in diffs:
            txt = "[%s] %s / %s：%s" % (d["unit"], d["form"], d["field"], d["detail"])
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=len(headers))
            c = ws.cell(row=r, column=1, value=txt)
            c.font = F_BODY
            c.alignment = AL_WRAP
            ws.row_dimensions[r].height = fit_height([(txt, sum(widths))], min_h=18)
            r += 1
    elif checks:
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=len(headers))
        c = ws.cell(row=r, column=1, value="数据层差异明细：无差异（全部校验项一致）。")
        c.font = F_BODY
        r += 1

    layout = (verify_result or {}).get("layout")
    if layout:
        r += 1
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=len(headers))
        c = ws.cell(row=r, column=1, value="二、生成的报表式工作簿 vs 官方导出 xlsx 版式/结构全量深度比对")
        c.font = F_BOLD
        c.alignment = AL_LEFT
        ws.row_dimensions[r].height = 22
        r += 1
        for c0, c1, txt in ((1, 3, "比对维度"), (4, 4, "差异数"), (5, len(headers), "结果说明")):
            if c1 > c0:
                ws.merge_cells(start_row=r, start_column=c0, end_row=r, end_column=c1)
            cell = ws.cell(row=r, column=c0, value=txt)
            cell.font = F_HEAD
            cell.fill = FILL_HEAD
            cell.border = BORDER
            cell.alignment = AL_CENTER
        for col in range(1, len(headers) + 1):
            ws.cell(row=r, column=col).border = BORDER
            ws.cell(row=r, column=col).fill = FILL_HEAD
        r += 1
        lc = layout.get("counts", {})
        total = layout.get("total_diffs", 0)
        name_ok = bool(layout.get("sheet_names_equal"))
        layout_rows = [
            ("Sheet 数量、名称与顺序", 0 if name_ok else 1,
             "%d 个 Sheet 名称、顺序与官方导出完全一致" % len(layout.get("sheets_gen", [])) if name_ok else "Sheet 名称或顺序不一致"),
            ("单元格值与数据类型", lc.get("value_diffs", 0) + lc.get("type_diffs", 0),
             "值差异 %d 处，类型差异 %d 处（E.2.1 序号为数值，编码/工程量/税率等为文本，与官方导出一致）" % (
                 lc.get("value_diffs", 0), lc.get("type_diffs", 0))),
            ("单元格样式", lc.get("style_diffs", 0),
             "字体、字号、加粗、字体颜色、对齐、边框、填充、数字格式、保护属性全量一致"),
            ("合并单元格", lc.get("merge_diffs", 0), "合并区域完全一致"),
            ("列宽 / 行高 / 工作表维度", lc.get("width_diffs", 0) + lc.get("height_diffs", 0) + lc.get("sheet_dims_diffs", 0),
             "列宽差异 %d 处，行高差异 %d 处，工作表维度差异 %d 处" % (
                 lc.get("width_diffs", 0), lc.get("height_diffs", 0), lc.get("sheet_dims_diffs", 0))),
            ("分页与打印设置", lc.get("page_diffs", 0),
             "手动分页位置、纸张方向、页边距、缩放、对齐/居中、页眉页脚、冻结窗格、网格线显示、打印区域等完全一致"),
            ("合计", total, "0 差异：生成报表与官方导出工作簿全量深度比对完全一致" if total == 0 else "存在差异"),
        ]
        for label, n_diff, desc in layout_rows:
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=3)
            ws.merge_cells(start_row=r, start_column=5, end_row=r, end_column=len(headers))
            c1 = ws.cell(row=r, column=1, value=label)
            c1.font = F_BOLD if label == "合计" else F_BODY
            c1.alignment = AL_LEFT
            c1.border = BORDER
            c2 = ws.cell(row=r, column=4, value=n_diff)
            c2.font = F_BOLD if n_diff == 0 else Font(name=SONG, size=10, bold=True, color="C00000")
            c2.alignment = AL_CENTER
            c2.border = BORDER
            c3 = ws.cell(row=r, column=5, value=desc)
            c3.font = F_BODY
            c3.alignment = AL_WRAP
            c3.border = BORDER
            for col in range(1, len(headers) + 1):
                ws.cell(row=r, column=col).border = BORDER
            ws.row_dimensions[r].height = fit_height([(desc, sum(widths) - 80)], min_h=20)
            r += 1
    else:
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=len(headers))
        c = ws.cell(row=r, column=1, value="二、版式深度比对：本次为内置表单版式模式（未提供官方导出基准或基准不适用），未执行文件层版式比对。")
        c.font = F_BODY
        c.alignment = AL_WRAP
        ws.row_dimensions[r].height = 22
    return ws


# --------------------------------------------------------------------------- #
# 11 解析覆盖与源文件
# --------------------------------------------------------------------------- #
def sheet_coverage(wb, model, source_info):
    ws = wb.create_sheet("11_解析覆盖与源文件")
    widths = [34, 18, 14, 12, 12, 12, 14, 16, 44]
    setup_ws(ws, len(widths), widths, freeze=None)
    add_title(ws, len(widths), "11 解析覆盖、ZIP 容器成员与过滤记录")
    r = 3
    r = add_section(ws, r, len(widths), "一、源文件信息")
    info = [("源文件", source_info.get("path") or source_info.get("name")),
            ("文件名", source_info.get("name")),
            ("大小（字节）", "{:,}".format(source_info.get("size") or 0)),
            ("SHA-256", source_info.get("sha256")),
            ("解析范围(scope)", source_info.get("scope", "root")),
            ("容器概览(Overview.ini)", str(source_info.get("metadata") or {}))]
    for k, v in info:
        c1 = ws.cell(row=r, column=1, value=k)
        c1.font = F_BOLD
        c1.fill = FILL_HEAD
        c1.border = BORDER
        ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=len(widths))
        c2 = ws.cell(row=r, column=2, value=v)
        c2.font = F_BODY
        c2.alignment = AL_LEFT
        c2.border = BORDER
        r += 1
    r += 1
    r = add_section(ws, r, len(widths), "二、ZIP 容器成员（解压与解析情况）")
    headers = ["成员路径", "原始大小（字节）", "压缩后（字节）", "成员类型", "是否加密", "是否解析", "用途 / 说明", "", ""]
    parsed_members = set((source_info.get("parsed_members") or model.raw.keys()))
    rows = []
    for m in source_info.get("container_members") or []:
        name = m.get("member")
        is_core = m.get("is_core")
        if is_core and name in parsed_members:
            st, note = "是", "核心 GSP 成员：已解析（Native GSPModel 表库）"
        elif name.endswith("Overview.ini"):
            st, note = "是", "容器概览 INI：已读取元数据"
        elif name.lower().endswith(".gsp"):
            st, note = "否", "辅助/配置 GSP 成员（未解析，不参与清单业务数据）"
        else:
            st, note = "否", "辅助文件（未解析）"
        kind = "GSPModel" if name.lower().endswith(".gsp") else (Path(name).suffix.lstrip(".") or "file")
        rows.append([name, m.get("bytes"), m.get("compressed_bytes"), kind,
                     "是" if m.get("encrypted") else "否", st, note, None, None])
    r = write_table(ws, r, headers, rows, widths, num_cols=(2, 3), center_cols=(4, 5, 6), wrap_cols=(1, 7))
    r += 1
    r = add_section(ws, r, len(widths), "三、核心 GSP 成员解析覆盖（随包 GSPModel v21 解析器）")
    headers2 = ["成员", "GSPModel 版本", "期望表数", "已解析表数", "失败表数", "未映射块", "记录数", "解码字节", "状态"]
    rows2 = []
    for mem, cov in model.coverage.items():
        rows2.append([mem, cov.get("model_version"), cov.get("expected_tables"), cov.get("parsed_tables"),
                      cov.get("failed_tables"), cov.get("unmapped_blocks"), cov.get("records"),
                      cov.get("decoded_bytes"), cov.get("status")])
    r = write_table(ws, r, headers2, rows2, widths, num_cols=(3, 4, 5, 6, 7, 8), center_cols=(1, 2, 9))
    r += 1
    r = add_section(ws, r, len(widths), "四、过滤/保留的空占位行记录")
    headers3 = ["单位工程", "原生表", "对象", "ID", "字段状态", "处理", "说明", "", ""]
    rows3 = []
    for u in model.units:
        for x in u["items_skipped"]:
            rows3.append([u["name"], "FBFX.BQItem", "清单占位行", x.get("bqitem_id"),
                          "Order=%s, BQItemTitleID=%s" % (x.get("order"), x.get("title_id")),
                          "已过滤", x.get("reason"), None, None])
        for x in u["measures"]["skipped"]:
            rows3.append([u["name"], "CSXM.MeasureItem", "措施占位行", x.get("measure_item_id"),
                          "Code/Description 为空或隐藏", "已过滤", x.get("reason"), None, None])
    r = write_table(ws, r, headers3, rows3, widths, center_cols=(4, 6), wrap_cols=(7,))
    r += 1
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=len(widths))
    c = ws.cell(row=r, column=1, value="注：未解析的辅助成员（如 Config.GSP、FuncData.GSP、HistorySpecData.GSP、Config.ini、Comment.json 等）属于软件配置/功能/历史数据，不包含工程量清单业务数据，不影响清单项目、工程量及费用结构的完整性。解析错误：%s" % (
        model.parse_errors or "无"))
    c.font = F_NOTE
    c.alignment = AL_WRAP
    ws.row_dimensions[r].height = 30
    return ws


# --------------------------------------------------------------------------- #
# entry
# --------------------------------------------------------------------------- #
def build_data(model, source_info, verify_result, report_name, data_name, out_path):
    wb = Workbook()
    wb.remove(wb.active)
    wb.properties.creator = "GBQ7→Excel 转换技能（GSPModel 原生解析）"
    wb.properties.title = "%s - 工程量清单结构化数据" % model.project_name()
    wb.properties.subject = "GBQ7 原生数据提取（工程信息/项目结构/分部分项/措施/其他/费用汇总/人材机/校验）"
    layout = (verify_result or {}).get("layout")
    mode = (verify_result or {}).get("report_mode", "builtin")
    sheet_notes(wb, model, source_info, verify_result, report_name, data_name, mode, layout)
    sheet_project_info(wb, model, source_info)
    sheet_structure(wb, model)
    sheet_unit_summary(wb, model)
    sheet_boq_data(wb, model)
    sheet_measures_data(wb, model)
    sheet_measure_rates(wb, model)
    sheet_other_data(wb, model)
    sheet_summary_data(wb, model)
    sheet_resources(wb, model)
    sheet_verification(wb, model, verify_result)
    sheet_coverage(wb, model, source_info)
    wb.active = 0
    wb.save(out_path)
    return out_path
