# -*- coding: utf-8 -*-
"""Compilation checks for an editable pricing project."""
from __future__ import annotations


def project_checks(project):
    issues = []
    for unit in project.get("units") or []:
        seen = {}
        for chapter in unit.get("chapters") or []:
            for item in chapter.get("items") or []:
                code = str(item.get("code") or "").strip()
                loc = {
                    "unitId": unit["id"],
                    "unitName": unit.get("name") or "",
                    "itemId": item["id"],
                    "code": code,
                    "name": item.get("name") or "",
                    "chapter": chapter.get("name") or "",
                }
                qty = float(item.get("qty") or 0)
                rate = float(item.get("rate") or 0)
                norms = item.get("norms") or []
                if qty == 0:
                    issues.append({**loc, "kind": "工程量为零", "detail": "工程量为 0"})
                if not norms and rate == 0:
                    issues.append({**loc, "kind": "未组价", "detail": "尚未套定额，综合单价为 0"})
                elif rate == 0:
                    issues.append({**loc, "kind": "综合单价为零", "detail": "综合单价为 0"})
                if code:
                    seen.setdefault(code, []).append(loc)
        for code, rows in seen.items():
            if len(rows) < 2:
                continue
            for loc in rows:
                issues.append({**loc, "kind": "编码重复", "detail": "编码 %s 在本单位工程中出现 %d 次" % (code, len(rows))})
    return issues
