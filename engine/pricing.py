# -*- coding: utf-8 -*-
"""Editable pricing project: quantities, quota composition and fee rollup."""
from __future__ import annotations

from copy import deepcopy


def money(v) -> float:
    try:
        return round(float(v or 0), 2)
    except (TypeError, ValueError):
        return 0.0


def qty(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def resource_index(project):
    return {r["code"]: r for u in project["units"] for r in u["resources"]}


def norm_rate(norm, resources_by_code):
    labor = material = machine = 0.0
    for line in norm.get("resources") or []:
        res = resources_by_code.get(line["code"]) or {}
        price = qty(res.get("price"))
        usage = qty(line.get("usage"))
        amount = usage * price
        kind = res.get("kind") or line.get("kind") or ""
        if kind == "人工":
            labor += amount
        elif kind == "机械":
            machine += amount
        else:
            material += amount
    labor, material, machine = money(labor), money(material), money(machine)
    return money(labor + material + machine), labor, material, machine


def recalc_unit(unit):
    resources_by_code = {r["code"]: r for r in unit["resources"]}
    section_amount = 0.0
    for chapter in unit["chapters"]:
        chapter_amount = 0.0
        for item in chapter["items"]:
            item_qty = qty(item.get("qty"))
            norms = item.get("norms") or []
            if norms and any(norm.get("resources") for norm in norms):
                labor = material = machine = 0.0
                for norm in norms:
                    rate, n_labor, n_mat, n_mach = norm_rate(norm, resources_by_code)
                    norm["rate"] = rate
                    norm["amount"] = money(rate * qty(norm.get("qty")))
                    nq = qty(norm.get("qty"))
                    labor += n_labor * nq
                    material += n_mat * nq
                    machine += n_mach * nq
                base = labor + machine
                overhead = base * qty(unit.get("overheadRatio")) / 100.0
                profit = base * qty(unit.get("profitRatio")) / 100.0
                combined = labor + material + machine + overhead + profit
                item["amount"] = money(combined)
                item["rate"] = money(combined / item_qty) if item_qty else 0.0
                item["labor"] = money(labor)
                item["material"] = money(material)
                item["machine"] = money(machine)
                item["overhead"] = money(overhead)
                item["profit"] = money(profit)
            elif norms:
                item["rate"] = money(item.get("rate"))
                item["amount"] = money(item["rate"] * item_qty)
            else:
                item["rate"] = money(item.get("rate"))
                item["amount"] = money(item["rate"] * item_qty)
                item["labor"] = money(item.get("labor"))
                item["material"] = money(item.get("material"))
                item["machine"] = money(item.get("machine"))
                item["overhead"] = money(item.get("overhead"))
                item["profit"] = money(item.get("profit"))
            chapter_amount += item["amount"]
        chapter["amount"] = money(chapter_amount)
        section_amount += chapter["amount"]

    measure_amount = 0.0
    safe_amount = 0.0
    for row in unit["measures"]:
        if row.get("kind") == "title":
            continue
        if row.get("style") == "rate":
            base = section_amount if (row.get("base") or "A") == "A" else qty(row.get("baseAmount"))
            row["baseAmount"] = money(base)
            row["amount"] = money(base * qty(row.get("ratio")) / 100.0)
        else:
            row["amount"] = money(qty(row.get("qty")) * qty(row.get("rate")))
        if row.get("safe"):
            safe_amount += row["amount"]
        measure_amount += row["amount"]

    title = None
    title_sum = 0.0
    for row in unit["measures"]:
        if row.get("kind") == "title":
            if title is not None:
                title["amount"] = money(title_sum)
            title = row
            title_sum = 0.0
        elif title is not None:
            title_sum += qty(row.get("amount"))
    if title is not None:
        title["amount"] = money(title_sum)

    other_amount = 0.0
    for row in unit["others"]:
        if row.get("notSum"):
            continue
        other_amount += qty(row.get("amount"))

    pretax = section_amount + measure_amount + other_amount
    vat_ratio = qty(unit.get("vatRatio") or 9)
    vat = pretax * vat_ratio / 100.0
    total = pretax + vat
    unit["fees"] = {
        "section": money(section_amount),
        "measure": money(measure_amount),
        "safe": money(safe_amount),
        "other": money(other_amount),
        "pretax": money(pretax),
        "vat": money(vat),
        "vatRatio": vat_ratio,
        "total": money(total),
    }
    _rollup_resources(unit)
    return unit


def _rollup_resources(unit):
    used = {}
    priced_from_norms = False
    for chapter in unit["chapters"]:
        for item in chapter["items"]:
            for norm in item.get("norms") or []:
                if not norm.get("resources"):
                    continue
                priced_from_norms = True
                nq = qty(norm.get("qty"))
                for line in norm["resources"]:
                    used[line["code"]] = used.get(line["code"], 0.0) + nq * qty(line.get("usage"))
    for res in unit["resources"]:
        if priced_from_norms:
            res["qty"] = round(used.get(res["code"], 0.0), 4)
        else:
            res["qty"] = qty(res.get("qty"))
        res["amount"] = money(qty(res.get("qty")) * qty(res.get("price")))


def recalc(project):
    total = 0.0
    for unit in project["units"]:
        recalc_unit(unit)
        total += unit["fees"]["total"]
    project["total"] = money(total)
    project["priced"] = any(
        item.get("norms") or qty(item.get("rate"))
        for unit in project["units"]
        for chapter in unit["chapters"]
        for item in chapter["items"]
    ) or project.get("priced", False)
    return project


def apply_library_price(unit, library):
    known = {r["code"] for r in unit["resources"]}
    for res in library.get("resources") or []:
        if res["code"] not in known:
            unit["resources"].append(deepcopy(res))
            known.add(res["code"])


def attach_norm(item, norm_def, library, item_qty):
    contents = [c for c in library.get("contents") or [] if c["norm"] == norm_def["code"]]
    resources = []
    for c in contents:
        resources.append({"code": c["res"], "usage": c["usage"]})
    used = {str(norm.get("id")) for norm in item.get("norms") or []}
    seq = 1
    while ("N%d" % seq) in used:
        seq += 1
    item.setdefault("norms", []).append({
        "id": "N%d" % seq,
        "code": norm_def["code"],
        "name": norm_def["name"],
        "unit": norm_def.get("unit") or item.get("unit"),
        "qty": item_qty,
        "rate": 0,
        "amount": 0,
        "resources": resources,
    })
