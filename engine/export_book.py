# -*- coding: utf-8 -*-
"""Export priced report and data workbooks."""
from __future__ import annotations

import re
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, Side

from openpyxl.utils import get_column_letter

# Excel rejects these control characters in worksheet cells.
_ILLEGAL_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")

THIN = Border(
    left=Side(style="thin"), right=Side(style="thin"),
    top=Side(style="thin"), bottom=Side(style="thin"),
)
TITLE = Font(name="宋体", size=16, bold=True)
HEAD = Font(name="宋体", size=10, bold=True)
CELL = Font(name="宋体", size=10)


def _excel_value(value):
    if isinstance(value, str):
        text = _ILLEGAL_XML.sub("", value)
        # A leading =, +, - or @ makes Excel treat the cell as a formula.
        probe = text.lstrip(" \t\r")
        if probe[:1] in ("=", "+", "-", "@"):
            return "'" + text
        return text
    return value


def _sheet(wb, title):
    base = _excel_value(title)[:31] or "Sheet"
    name = base
    n = 2
    while name in wb.sheetnames:
        suffix = "_%d" % n
        name = base[: 31 - len(suffix)] + suffix
        n += 1
    ws = wb.create_sheet(name)
    ws.page_setup.orientation = "portrait"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    return ws


def _write_table(ws, start, headers, rows):
    for c, h in enumerate(headers, 1):
        cell = ws.cell(start, c, _excel_value(h))
        cell.font = HEAD
        cell.border = THIN
        cell.alignment = Alignment(horizontal="center", wrap_text=True)
    for r, row in enumerate(rows, start + 1):
        for c, value in enumerate(row, 1):
            cell = ws.cell(r, c, _excel_value(value))
            cell.font = CELL
            cell.border = THIN
            cell.alignment = Alignment(wrap_text=True, vertical="center")
    for c in range(1, len(headers) + 1):
        ws.column_dimensions[get_column_letter(c)].width = 16
    return start + 1 + len(rows)


def _inside(out_dir: Path, name: str) -> Path:
    root = out_dir.resolve()
    target = (root / name).resolve()
    if target.parent != root:
        raise ValueError("导出路径超出当前工程目录")
    return target


def _clean_export(value):
    if isinstance(value, str):
        return _excel_value(value)
    if isinstance(value, list):
        return [_clean_export(item) for item in value]
    if isinstance(value, dict):
        return {key: _clean_export(item) for key, item in value.items()}
    return value


def export_workbooks(project, out_dir: Path):
    project = _clean_export(project)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    report = Workbook()
    report.remove(report.active)
    cover = _sheet(report, "表B.1.1 招标工程量清单封面")
    cover["A1"] = project["name"]
    cover["A1"].font = TITLE
    cover["A3"] = "项目编号"
    cover["B3"] = project.get("code") or ""
    cover["A4"] = "工程造价"
    cover["B4"] = project.get("total") or 0
    preface = _sheet(report, "表C.1.1 招标工程量清单扉页")
    preface["A1"] = "招标工程量清单"
    preface["A1"].font = TITLE
    preface["A3"] = project["name"]

    data = Workbook()
    data.remove(data.active)
    info = _sheet(data, "01_工程信息")
    info.append(["项目名称", project["name"]])
    info.append(["项目编号", project.get("code") or ""])
    info.append(["工程造价", project.get("total") or 0])
    info.append(["计价库", project.get("libraryName") or ""])

    items_sheet = _sheet(data, "04_分部分项清单")
    items_sheet.append(["单位工程", "分部", "编码", "名称", "特征", "单位", "工程量", "综合单价", "合价"])
    norm_sheet = _sheet(data, "12_定额子目")
    norm_sheet.append(["单位工程", "清单编码", "定额编码", "定额名称", "单位", "工程量", "单价", "合价"])
    res_sheet = _sheet(data, "09_人材机资源")
    res_sheet.append(["单位工程", "编码", "名称", "规格", "单位", "类别", "市场价"])
    fee_sheet = _sheet(data, "08_费用汇总")
    fee_sheet.append(["单位工程", "费用", "金额"])

    for unit in project["units"]:
        uname = unit["name"]
        _sheet(report, "表B.1.1 封面【%s】" % uname)["A1"] = uname
        summary = _sheet(report, "表E.1.2 汇总【%s】" % uname)
        summary["A1"] = "单位工程清单汇总表"
        summary["A1"].font = TITLE
        fees = unit.get("fees") or {}
        fee_rows = [
            ["1", "分部分项工程项目", fees.get("section") or 0],
            ["2", "措施项目", fees.get("measure") or 0],
            ["3", "其他项目", fees.get("other") or 0],
            ["4", "增值税", fees.get("vat") or 0],
            ["5", "单位工程造价", fees.get("total") or 0],
        ]
        _write_table(summary, 3, ["序号", "项目内容", "金额（元）"], fee_rows)
        for label, amount in (
            ("分部分项工程费", fees.get("section")),
            ("措施项目费", fees.get("measure")),
            ("其他项目费", fees.get("other")),
            ("增值税", fees.get("vat")),
            ("单位工程造价", fees.get("total")),
        ):
            fee_sheet.append([_excel_value(uname), label, amount or 0])

        bq = _sheet(report, "表E.2.1 分部分项【%s】" % uname)
        bq["A1"] = "分部分项工程项目清单计价表"
        bq["A1"].font = TITLE
        bq["A2"] = "工程名称：" + uname
        rows = []
        seq = 1
        for chapter in unit["chapters"]:
            rows.append(["", "", chapter["name"], "", "", "", "", ""])
            for item in chapter["items"]:
                rows.append([seq, item["code"], item["name"], item.get("spec") or "",
                             item.get("unit") or "", item.get("qty") or 0,
                             item.get("rate") or 0, item.get("amount") or 0])
                items_sheet.append([_excel_value(uname), _excel_value(chapter["name"]), _excel_value(item["code"]),
                                    _excel_value(item["name"]), _excel_value(item.get("spec") or ""),
                                    _excel_value(item.get("unit") or ""), item.get("qty") or 0, item.get("rate") or 0, item.get("amount") or 0])
                for norm in item.get("norms") or []:
                    norm_sheet.append([_excel_value(uname), _excel_value(item["code"]), _excel_value(norm["code"]),
                                       _excel_value(norm["name"]), _excel_value(norm.get("unit") or ""),
                                       norm.get("qty") or 0, norm.get("rate") or 0, norm.get("amount") or 0])
                seq += 1
        _write_table(bq, 4, ["序号", "项目编码", "项目名称", "项目特征", "计量单位", "工程量", "综合单价", "合价"], rows)

        ms = _sheet(report, "表E.3.1 措施项目【%s】" % uname)
        ms["A1"] = "措施项目清单计价表"
        mrows = []
        for row in unit["measures"]:
            mrows.append([row.get("code") or "", row.get("name") or "", row.get("ratio") or "",
                          row.get("qty") or "", row.get("amount") or 0])
        _write_table(ms, 3, ["项目编码", "项目名称", "费率(%)", "工程量", "金额"], mrows)

        ot = _sheet(report, "表E.4.1 其他项目【%s】" % uname)
        ot["A1"] = "其他项目清单计价表"
        orows = [[i, row["name"], row.get("amount") or 0, row.get("remark") or ""]
                 for i, row in enumerate(unit["others"], 1)]
        _write_table(ot, 3, ["序号", "项目名称", "金额", "备注"], orows)

        vat = _sheet(report, "表E.5.1 增值税【%s】" % uname)
        vat["A1"] = "增值税计价表"
        _write_table(vat, 3, ["序号", "项目名称", "计算基数", "税率(%)", "金额"],
                     [[1, "增值税", fees.get("pretax") or 0, unit.get("vatRatio") or 9, fees.get("vat") or 0]])

        for res in unit["resources"]:
            res_sheet.append([_excel_value(uname), _excel_value(res["code"]), _excel_value(res["name"]),
                              _excel_value(res.get("spec") or ""), _excel_value(res.get("unit") or ""),
                              _excel_value(res.get("kind") or ""), res.get("price") or 0])

    report_path = _inside(out_dir, "report.xlsx")
    data_path = _inside(out_dir, "data.xlsx")
    report.save(report_path)
    data.save(data_path)
    return report_path, data_path
