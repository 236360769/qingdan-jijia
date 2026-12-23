# -*- coding: utf-8 -*-
"""Business model extracted from parsed GBQ7 native tables.

Works for any number of unit projects (GSPFiles/GBQ_n.GSP) found in the core
parsed members.  No cost is recalculated; saved values are preserved.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

UNIT_DISPLAY = {"m2": "m²", "m3": "m³", "m²": "m²", "m³": "m³"}
ESI_STYLE = {1: "费率计算(公式)", 2: "清单/子目组价", 3: "暂估", 4: "费用项(不直接计价)"}
GBQ_MEMBER_RE = re.compile(r"(?:^|/)GBQ_(\d+)\.GSP$", re.I)
VAT_NAMES = {"A": "分部分项工程费", "B": "措施项目费", "C": "其他项目费",
             "D": "税前工程造价", "E": "增值税", "F": "单位工程造价"}


def disp_unit(u):
    return UNIT_DISPLAY.get(u, u)


def qty2(v):
    return "" if v is None else "%.2f" % float(v)


def num(v):
    """Normalize numeric-looking strings to float, keep non-numeric text."""
    if v is None or v == "":
        return None
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return v


def fmt_ratio(v):
    if v is None or v == "":
        return ""
    try:
        return ("%g" % float(v))
    except (TypeError, ValueError):
        return str(v)


def summary_rows(unit):
    """Official E.1.2 row structure derived from top-level unit chapters."""
    rows = [("1", "分部分项工程项目", True)]
    for i, ch in enumerate(unit.get("top_chapters") or unit.get("chapters", []), 1):
        rows.append(("1.%d" % i, ch["desc"], False))
    rows += [
        ("2", "措施项目", True),
        ("2.1", "其中：安全生产措施项目费", False),
        ("2.2", "其他措施项目", False),
        ("3", "其他项目", True),
        ("3.1", "其中：暂列金额", False),
        ("3.2", "其中：专业工程暂估价", False),
        ("3.3", "其中：计日工", False),
        ("3.4", "其中：总承包服务费", False),
        ("3.5", "其中：合同中约定的其他项目", False),
        ("3.6", "人工费调整", False),
        ("3.7", "机械燃料动力费价差", False),
        ("4", "增值税", True),
    ]
    return rows


class Model:
    def __init__(self, parsed, source_info=None):
        if isinstance(parsed, dict):
            self.raw = parsed
        else:
            self.path = Path(parsed)
            self.raw = json.loads(self.path.read_text(encoding="utf-8"))
        self.source_info = source_info or {}
        self.coverage = {m: d.get("coverage", {}) for m, d in self.raw.items() if isinstance(d, dict)}
        self.parse_errors = {m: d.get("errors", []) for m, d in self.raw.items()
                             if isinstance(d, dict) and d.get("errors")}
        self._idx = {}
        for member, data in self.raw.items():
            if not isinstance(data, dict):
                continue
            idx = {}
            for t in data.get("tables", []):
                if t.get("database") == "BusinessDB":
                    idx[(t.get("namespace", ""), t.get("name"))] = t
            self._idx[member] = idx
        self.bid_member = self._find_bid_member()
        self.bid = self._build_bid()
        specs = self._discover_units()
        # Follow BidNode tree order (same order as the official export);
        # files whose BidNode is unknown keep GSP member numeric order.
        pos_by_id, pos_by_name = {}, {}
        for i, n in enumerate(self.bid["nodes"]):
            if n.get("BidNodeID") is not None:
                pos_by_id[n.get("BidNodeID")] = i
            if n.get("NodeName"):
                pos_by_name[n.get("NodeName")] = i
        specs.sort(key=lambda s: (pos_by_id.get(s[2], pos_by_name.get(s[1], 10 ** 6 + s[2])), s[0]))
        self.units = [self._build_unit(member, name, node_id) for member, name, node_id in specs]

    # -- lookup -------------------------------------------------------------
    def _find_bid_member(self):
        for m in self.raw:
            if m.lower().endswith("/bid.gsp") or m.lower() == "bid.gsp":
                return m
        used = {u[0] for u in self._discover_units()}
        for m in self.raw:
            if m not in used and self._idx.get(m):
                return m
        return next(iter(self.raw), None)

    def table(self, member, ns, name):
        t = self._idx.get(member, {}).get((ns, name))
        return t or {"rows": [], "schema": []}

    def rows(self, member, ns, name):
        return self.table(member, ns, name)["rows"]

    def columns(self, member, ns, name):
        return [c["name"] for c in self.table(member, ns, name).get("schema", [])]

    def _discover_units(self):
        found = []
        for member in self.raw:
            m = GBQ_MEMBER_RE.search(member)
            if not m:
                continue
            n = int(m.group(1))
            pinfo = {}
            for r in self.rows(member, "", "ProjectInfo"):
                if r.get("Content") not in (None, ""):
                    pinfo[r.get("Code")] = r.get("Content")
            name = pinfo.get("ProjName")
            found.append((n, member, name))
        found.sort(key=lambda x: (x[0], x[1]))
        if found:
            units = []
            seen = set()
            for n, member, name in found:
                if not name:
                    name = "单位工程%s" % n
                base = name
                k = 2
                while name in seen:
                    name = "%s(%d)" % (base, k)
                    k += 1
                seen.add(name)
                units.append((member, name, n))
            return units
        # fallback: a Bid-only project with FBFX tables directly in Bid.GSP
        if self.bid_member and self.rows(self.bid_member, "FBFX", "BQItem"):
            pinfo = {}
            for r in self.rows(self.bid_member, "", "ProjectInfo"):
                if r.get("Content") not in (None, ""):
                    pinfo[r.get("Code")] = r.get("Content")
            name = pinfo.get("ProjName") or pinfo.get("BidName") or self.project_name() or "单位工程"
            return [(self.bid_member, name, 0)]
        return []

    # -- bid / project ------------------------------------------------------
    @staticmethod
    def _sorted_nodes(rows):
        keep = ("BidNodeID", "PID", "NodeType", "NodeName", "NodeCode", "BDSNodeName", "Quantity",
                "NormTrade", "NormTradeName", "BQTradeName", "NormDBSeriesID", "BQEstiStyle", "HBGD",
                "JobState", "GUID")
        out = []
        for r in rows:
            out.append({k: r.get(k) for k in keep})
        return out

    def _build_bid(self):
        B = self.bid_member
        nodes = self._sorted_nodes(self.rows(B, "", "BidNode")) if B else []
        info = {}
        try:
            titles = {r["ProjectInfoTitleID"]: r.get("Description") for r in self.rows(B, "", "ProjectInfoTitle")}
        except Exception:  # noqa: BLE001
            titles = {}
        for r in self.rows(B, "", "ProjectInfo"):
            if r.get("Content") not in (None, ""):
                info[r.get("Code")] = {"value": r.get("Content"),
                                       "desc": r.get("Description") or r.get("Code") or ""}
        return {
            "tables_parsed": len(self._idx.get(B, {})),
            "nodes": nodes,
            "project_info": info,
            "project_info_rows": self.rows(B, "", "ProjectInfo"),
            "project_info_titles": titles,
            "bid_cost_info": [{k: r.get(k) for k in ("Code", "Name", "OrdCode", "Value")}
                              for r in self.rows(B, "", "BidCostInfo")],
            "project_limited_info": [{k: r.get(k) for k in ("Code", "Name", "OrdCode", "Value")}
                                     for r in self.rows(B, "", "ProjectLimitedInfo")],
        }

    def project_name(self):
        root = next((n for n in self.bid["nodes"] if n.get("PID") in (None, 0)), None)
        if root and root.get("NodeName"):
            return root.get("NodeName")
        v = self.bid["project_info"].get("BidName", {}).get("value")
        if v:
            return v
        return self.source_info.get("name") or "未命名项目"

    def project_code(self):
        v = self.bid["project_info"].get("BidCode", {}).get("value")
        if v:
            return v
        root = next((n for n in self.bid["nodes"] if n.get("PID") in (None, 0)), {})
        return root.get("NodeCode") or ""

    @staticmethod
    def vat_base_text(expr):
        if not expr:
            return ""
        return re.sub(r"\b[A-F]\b", lambda m: VAT_NAMES.get(m.group(0), m.group(0)), str(expr))

    def unit(self, name):
        return next(u for u in self.units if u["name"] == name)

    # -- unit ---------------------------------------------------------------
    def _build_unit(self, member, name, node_id):
        U = {"member": member, "name": name, "node_id": node_id}
        type2 = [n for n in self.bid["nodes"] if n.get("NodeType") == 2]
        node = next((n for n in self.bid["nodes"] if n.get("NodeName") == name), None)
        if node is None:
            node = next((n for n in self.bid["nodes"] if n.get("BidNodeID") == node_id), None)
        if node is None and type2 and 1 <= node_id <= len(type2):
            node = type2[node_id - 1]
        U["node"] = node or {}

        pinfo = {}
        for r in self.rows(member, "", "ProjectInfo"):
            if r.get("Content") not in (None, ""):
                pinfo[r.get("Code")] = r.get("Content")
        U["project_info"] = pinfo

        titles = [r for r in self.rows(member, "FBFX", "BQItemTitle") if r.get("BQItemTitleID")]
        titles.sort(key=lambda r: (r.get("Order") or 0))
        U["titles"] = [{"id": r["BQItemTitleID"], "pid": r.get("PID"), "desc": r.get("Description"),
                        "order": r.get("Order"), "path": r.get("Path"),
                        "is_visible": r.get("IsVisible"),
                        "summed_count": r.get("SummedItemCount")} for r in titles]
        title_map = {t["id"]: t for t in U["titles"]}

        raw_items = self.rows(member, "FBFX", "BQItem")
        valid, skipped = [], []
        for r in raw_items:
            if r.get("IsRealDel") or r.get("IsPreDeleted"):
                skipped.append({"bqitem_id": r.get("BQItemID"), "title_id": r.get("BQItemTitleID"),
                                "order": r.get("Order"), "reason": "原生标记为已删除"})
            elif r.get("Code") and r.get("Description"):
                valid.append(r)
            else:
                skipped.append({"bqitem_id": r.get("BQItemID"), "title_id": r.get("BQItemTitleID"),
                                "order": r.get("Order"), "reason": "Code/Description 为空（GBQ 尾部占位行）"})
        # Official exports order items by chapter (title Order), then by the
        # stored row position inside each chapter's BQItem block.  Rows whose
        # Order is None keep their stored position (e.g. 静压箱 appended rows),
        # so a plain Order sort would misplace them.
        title_rank = {t["id"]: idx for idx, t in enumerate(U["titles"])}
        raw_pos = {r.get("BQItemID"): i for i, r in enumerate(raw_items)}
        indexed = list(enumerate(valid))
        indexed.sort(key=lambda pair: (
            title_rank.get(pair[1].get("BQItemTitleID"), 10 ** 6),
            raw_pos.get(pair[1].get("BQItemID"), 10 ** 6),
            pair[0]))
        valid = [r for _, r in indexed]
        items = []
        for i, r in enumerate(valid, 1):
            t = title_map.get(r.get("BQItemTitleID"), {})
            expr = r.get("QuantityExpr") or {}
            items.append({
                "seq": i, "bqitem_id": r.get("BQItemID"), "title_id": r.get("BQItemTitleID"),
                "chapter": t.get("desc"), "chapter_order": t.get("order"),
                "code": r.get("Code"), "description": r.get("Description"),
                "spec": (r.get("Spec") or "").strip(), "unit_raw": r.get("Unit"),
                "unit": disp_unit(r.get("Unit")), "quantity": num(r.get("Quantity")),
                "quantity_str": qty2(r.get("Quantity")),
                "expr": expr.get("expression") if isinstance(expr, dict) else None,
                "order": r.get("Order"), "esti_type": r.get("BQItemEstiType"),
                "work_scope": (r.get("WorkScope") or "").strip() or None,
            })
        U["items"] = items
        U["items_raw_count"] = len(raw_items)
        U["items_skipped"] = skipped

        # Chapter tree: every title with items plus all ancestor headings.
        # E.2.1 lists the full heading tree in title Order; E.1.2 summarises
        # only the top-level (root) headings.
        all_titles = U["titles"]
        by_id = {t["id"]: t for t in all_titles}
        relevant = set()
        for it in items:
            tid = it["title_id"]
            if tid not in by_id:
                continue
            while tid not in (None, 0) and tid in by_id and tid not in relevant:
                relevant.add(tid)
                tid = by_id[tid].get("pid")
        chapters = []
        for t in all_titles:
            if t["id"] not in relevant:
                continue
            path = t.get("path") or ""
            level = max(1, len([p for p in str(path).split("\\") if p not in ("", "0")]))
            chapters.append({"id": t["id"], "desc": t["desc"], "order": t["order"],
                             "pid": t.get("pid"), "level": level})
        U["chapters"] = chapters
        U["top_chapters"] = [c for c in chapters if c.get("pid") in (None, 0)] or chapters
        U["measures"] = self._build_measures(member)
        U["other_items"] = self._build_other(member)
        U["summary"] = self._build_summary(member)
        U["vat"] = next((s for s in U["summary"]
                         if s["desc"] == "增值税" or s.get("cost_code") == "E"), None)
        U["primary_materials"] = [
            {k: r.get(k) for k in ("PrimaryMaterialID", "Code", "Description", "Spec", "Unit",
                                   "BudgetRate", "MarketRate", "Quantity")}
            for r in self.rows(member, "", "PrimaryMaterial")
        ]
        U["resources"] = self._build_resources(member)
        U["main_materials_count"] = len(self.rows(member, "", "MainMaterial"))
        U["table_count"] = len(self._idx.get(member, {}))
        U["namespaces"] = sorted({ns or "(默认)" for ns, _ in self._idx.get(member, {})})
        return U

    def _build_measures(self, member):
        mts = [r for r in self.rows(member, "CSXM", "MeasureItemTitle") if r.get("MeasureItemTitleID")]
        mts.sort(key=lambda r: (r.get("Order") or 0))
        mi = self.rows(member, "CSXM", "MeasureItem")
        formula = {}
        for f in self.rows(member, "CSXM", "FormulaEstiItem"):
            formula[str(f.get("MeasureItemID"))] = f
        out, skip, used = [], [], set()
        tn = 0
        for mt in mts:
            tn += 1
            out.append({"seq": str(tn), "kind": "title", "level": 1,
                        "title_id": mt["MeasureItemTitleID"], "title": mt.get("Description"),
                        "code": mt.get("Code"), "name": mt.get("Description"),
                        "id": None, "pid": None, "order": mt.get("Order"), "unit": None,
                        "unit_raw": None, "quantity": None, "esti_style": None,
                        "esti_style_name": "措施项目大类", "esti_type": None,
                        "is_quantifiable": None, "remark": None, "rate": None,
                        "base_expr": None, "base_remark": None, "origin_check": None})
            rows = [r for r in mi if r.get("MeasureItemTitleID") == mt["MeasureItemTitleID"]]
            # PID==0 rows are children of the root group whose MeasureItemID is
            # 0, not top-level rows (root group id collides with root pid 0).
            group0 = next((r for r in rows if r.get("MeasureItemID") == 0
                           and r.get("PID") in (None, 0)), None)

            def is_top(r):
                pid = r.get("PID")
                if pid is None:
                    return True
                return pid == 0 and group0 is None

            tops = sorted([r for r in rows if is_top(r)],
                          key=lambda r: (r.get("Order") or 0))
            n = 0
            for r in tops:
                has_code = bool(r.get("Code"))
                has_desc = bool(r.get("Description"))
                if r.get("EstiStyle") == 4:
                    kids = sorted([c for c in rows if c.get("PID") == r.get("MeasureItemID")
                                   and c.get("Code") and c.get("Description")],
                                  key=lambda c: (c.get("Order") or 0))
                    if has_code and has_desc:
                        # 分组行带真实标题编码（如“1 脚手架工程”）：保留标题行及其子项
                        n += 1
                        seq = "%d.%d" % (tn, n)
                        out.append(self._measure_row(r, seq, "group", 2, formula))
                        used.add(r.get("MeasureItemID"))
                        for k, c in enumerate(kids, 1):
                            out.append(self._measure_row(c, "%s.%d" % (seq, k), "child", 3, formula))
                            used.add(c.get("MeasureItemID"))
                    elif kids:
                        # 无编码的分组行（如“高层建筑增加费”）：折叠为直接子项
                        for c in kids:
                            n += 1
                            out.append(self._measure_row(c, "%d.%d" % (tn, n), "item", 2, formula))
                            used.add(c.get("MeasureItemID"))
                    else:
                        skip.append({"measure_item_id": r.get("MeasureItemID"),
                                     "title": mt.get("Description"),
                                     "reason": "无编码分组行且无有效子项（未计价分组标题，官方表不列示）"})
                elif r.get("EstiStyle") in (1, 2) and has_code and has_desc:
                    n += 1
                    out.append(self._measure_row(r, "%d.%d" % (tn, n), "item", 2, formula))
                    used.add(r.get("MeasureItemID"))
                else:
                    skip.append({"measure_item_id": r.get("MeasureItemID"), "title": mt.get("Description"),
                                 "reason": "隐藏占位行（Code/Description 为空或 EstiStyle=4）"})
        # keep track of any row not covered so nothing disappears silently
        for r in mi:
            if r.get("MeasureItemID") not in used and not any(
                    s["measure_item_id"] == r.get("MeasureItemID") for s in skip):
                skip.append({"measure_item_id": r.get("MeasureItemID"), "title": None,
                             "reason": "未纳入官方措施表行（非顶层或缺少编码/名称）"})
        cur_title = None
        for row in out:
            if row["kind"] == "title":
                cur_title = row["title"]
            row["title"] = cur_title
        return {"rows": out, "skipped": skip, "raw_count": len(mi),
                "valid_count": len([r for r in mi if r.get("Code") and r.get("Description")])}

    def _measure_row(self, r, seq, kind, level, formula):
        f = formula.get(str(r.get("MeasureItemID")), {})
        return {
            "seq": seq, "kind": kind, "level": level, "id": r.get("MeasureItemID"),
            "pid": r.get("PID"), "title_id": r.get("MeasureItemTitleID"),
            "code": r.get("Code"), "name": r.get("Description"),
            "unit": disp_unit(r.get("Unit")), "unit_raw": r.get("Unit"),
            "quantity": num(r.get("Quantity")), "order": r.get("Order"),
            "esti_style": r.get("EstiStyle"),
            "esti_style_name": ESI_STYLE.get(r.get("EstiStyle"), str(r.get("EstiStyle"))),
            "esti_type": r.get("MeasureItemEstiType"),
            "is_quantifiable": r.get("IsQuantifiableBill"),
            "remark": (r.get("Remark") or "").strip() or None,
            "rate": f.get("CostRatio") or None,
            "base_expr": f.get("_BaseAmount") or None,
            "base_remark": f.get("BaseAmountRemark") or f.get("ShowBaseAmountRemark") or None,
            "origin_check": f.get("QualityControlFeeCheck_standard") or None,
        }

    def _build_other(self, member):
        types = {r["OtherItemTypeID"]: r.get("Description")
                 for r in self.rows(member, "", "OtherItemTypeDict")}
        rows = sorted(self.rows(member, "", "OtherItem"), key=lambda r: (r.get("Order") or 0))
        out, seq = [], 0
        for r in rows:
            base = r.get("BaseAmount") or {}
            desc = r.get("Description")
            hidden = (r.get("OtherItemTypeID") in (9, 20)) or desc in ("暂估价", "材料暂估价")
            reason = "标准表E.4.1不单独列示（汇总性暂估价/材料暂估价行）" if hidden else None
            if not hidden:
                seq += 1
            out.append({
                "order": r.get("Order"), "seq_native": r.get("SequenceNo"),
                "seq_display": seq if not hidden else None, "name": desc,
                "other_item_id": r.get("OtherItemID"), "type_id": r.get("OtherItemTypeID"),
                "type_name": types.get(r.get("OtherItemTypeID")),
                "amount": base.get("value") if isinstance(base, dict) else None,
                "expr": (base.get("expression") if isinstance(base, dict) else None) or None,
                "remark": (r.get("Remark") or "").strip() or None,
                "not_sum": bool(r.get("NotSumToAmount")), "hidden": hidden,
                "hidden_reason": reason,
            })
        return out

    def _build_summary(self, member):
        out = []
        for r in self.rows(member, "", "Summary"):
            base = r.get("BaseAmount") or {}
            out.append({
                "summary_id": r.get("SummaryID"), "cost_code": r.get("CostCode"),
                "desc": r.get("Description"), "amount": num(r.get("Amount")),
                "base_value": base.get("value") if isinstance(base, dict) else None,
                "base_expr": (base.get("expression") if isinstance(base, dict) else None) or None,
                "ratio": num(r.get("CostRatio")),
                "sequence_no": (r.get("SequenceNo") or "").strip() or None,
            })
        return out

    def _build_resources(self, member):
        ctypes = {r["CostTypeID"]: r.get("Description")
                  for r in self.rows(member, "", "CostTypeDict")}
        stypes = {r["SupplyTypeID"]: r.get("Description")
                  for r in self.rows(member, "", "SupplyTypeDict")}
        out = []
        for r in self.rows(member, "", "Resource"):
            out.append({
                "res_id": r.get("ResID"), "code": r.get("Code"), "desc": r.get("Description"),
                "unit": r.get("Unit"), "cost_type": ctypes.get(r.get("CostTypeID")),
                "supply_type": stypes.get(r.get("SupplyTypeID")),
                "market_rate": r.get("MarketRate"), "budget_rate": r.get("BudgetRate"),
                "quantity": r.get("Quantity"),
                "is_delta": r.get("IsDeltaRes"), "is_percent": r.get("IsPercentRes"),
                "is_placeholder_flag": bool(r.get("IsDeltaRes") or r.get("IsPercentRes")),
            })
        return out


def measure_rule_text(row):
    if row["kind"] == "title":
        return "措施项目大类"
    if row["kind"] == "group":
        return "费用项（含子目，不直接报价）"
    if row["kind"] == "child":
        return "清单子目（可计量，组价）" if row["esti_type"] == 1 else "组价子目"
    if row["esti_style"] == 1 and row["rate"]:
        return "费率计算：%s%%（基数：%s）" % (fmt_ratio(row["rate"]),
                                             row["base_remark"] or row["base_expr"])
    if row["esti_style"] == 1:
        return "费率计算（费率未计取）"
    if row["esti_style"] == 2:
        return "清单子目（组价）"
    return row["esti_style_name"] or ""


if __name__ == "__main__":
    import sys
    from gbq_native import read_gbq7
    if len(sys.argv) < 2:
        print("usage: python3 gbq_model.py <file.GBQ7>")
        raise SystemExit(2)
    data = read_gbq7(sys.argv[1])
    m = Model(data["parsed"], data)
    print("project:", m.project_name(), m.project_code())
    for u in m.units:
        print("==", u["name"], "items", len(u["items"]), "measures", len(u["measures"]["rows"]),
              "other", len(u["other_items"]), "summary", len(u["summary"]), "vet", u["vat"])
