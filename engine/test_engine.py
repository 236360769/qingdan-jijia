# -*- coding: utf-8 -*-
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from export_book import export_workbooks
from library import demo_library, import_library_xlsx, write_library_template
from pricing import recalc
from project_io import mutate, new_project, project_from_gbq7, reuse_pricing, save_gbq7


class EngineTests(unittest.TestCase):
    def test_demo_pricing(self):
        lib = demo_library()
        project = new_project("测试工程", "T-1")
        unit = project["units"][0]
        project = mutate(project, lib, {
            "type": "add_item", "unitId": unit["id"], "chapterId": unit["chapters"][0]["id"],
            "bill": lib["bills"][1], "qty": 10,
        })
        item = next(it for c in project["units"][0]["chapters"] for it in c["items"])
        self.assertEqual(next(c["name"] for c in project["units"][0]["chapters"] if c["items"]), "砌筑工程")
        project = mutate(project, lib, {
            "type": "apply_norm", "unitId": unit["id"], "itemId": item["id"], "normCode": "4-1",
        })
        item = next(it for c in project["units"][0]["chapters"] for it in c["items"])
        # 1.25*135 + 5.24*48 + 0.236*320 = 168.75 + 251.52 + 75.52 = 495.79
        self.assertAlmostEqual(item["norms"][0]["rate"], 495.79, places=2)
        self.assertAlmostEqual(item["amount"], 4957.90, places=2)
        self.assertGreater(project["total"], item["amount"])

    def test_library_import_rejects_duplicate(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "lib.xlsx"
            write_library_template(path)
            lib = import_library_xlsx(path)
            self.assertEqual(lib["bills"][0]["code"], "010101001")
            import openpyxl
            wb = openpyxl.load_workbook(path)
            wb["清单库"].append(["010101001", "重复", "m2", "", ""])
            wb.save(path)
            wb.close()
            with self.assertRaises(ValueError):
                import_library_xlsx(path)

    def test_gsp_version_19_round_trip(self):
        from gsp_writer import write_gsp
        from gsp_reader import parse_gsp
        parsed = {"tables": [{
            "database": "BusinessDB", "namespace": "FBFX", "name": "BQItem",
            "schema": [
                {"name": "Code", "caption": "编码", "kind": 0, "data_type": 0, "type_flag": 0,
                 "base_attributes": ["", "编码", "", "", ""]},
                {"name": "Quantity", "caption": "量", "kind": 0, "data_type": 8, "type_flag": 0,
                 "base_attributes": ["", "量", "", "", ""]},
            ],
            "rows": [{"Code": "011601001001", "Quantity": 52.02}],
        }], "errors": [], "coverage": {"status": "complete", "model_version": 19}}
        again = parse_gsp(write_gsp(parsed))
        self.assertEqual(again["coverage"]["model_version"], 19)
        self.assertEqual(again["coverage"]["status"], "complete")
        self.assertEqual(again["tables"][0]["rows"][0]["Code"], "011601001001")
        self.assertAlmostEqual(again["tables"][0]["rows"][0]["Quantity"], 52.02)

    def test_export_stays_in_output_dir(self):
        project = new_project("../outside/escape", "T-2")
        self.assertNotIn("..", project["name"])
        self.assertNotIn("/", project["name"])
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "export"
            report, data = export_workbooks(project, out)
            self.assertEqual(report.parent.resolve(), out.resolve())
            self.assertEqual(data.parent.resolve(), out.resolve())
            self.assertTrue(report.is_file() and data.is_file())

    def test_pricing_tools(self):
        import openpyxl
        from bill_import import project_from_bill_workbook
        from checks import project_checks

        lib = demo_library()
        project = new_project("组价工程", "T-3")
        unit = project["units"][0]
        project = mutate(project, lib, {
            "type": "add_item", "unitId": unit["id"], "chapterId": unit["chapters"][0]["id"],
            "bill": lib["bills"][1], "qty": 10,
        })
        project = mutate(project, lib, {
            "type": "add_item", "unitId": unit["id"],
            "bill": {**lib["bills"][1], "code": "010401001002"}, "qty": 2,
        })
        first = next(it for c in project["units"][0]["chapters"] for it in c["items"] if it["code"] == "010401001")
        project = mutate(project, lib, {
            "type": "apply_norm", "unitId": unit["id"], "itemId": first["id"], "normCode": "4-1",
        })
        item = next(it for c in project["units"][0]["chapters"] for it in c["items"] if it["id"] == first["id"])
        labor = next(r for r in project["units"][0]["resources"] if r["code"] == "R001")
        self.assertAlmostEqual(labor["qty"], 12.5, places=3)
        project = mutate(project, lib, {"type": "reuse_item", "unitId": unit["id"], "itemId": item["id"]})
        second = next(it for c in project["units"][0]["chapters"] for it in c["items"] if it["code"] == "010401001002")
        self.assertEqual(second["norms"][0]["code"], "4-1")
        self.assertAlmostEqual(second["amount"], 991.58, places=2)
        source = new_project("源工程", "S-1")
        source_unit = source["units"][0]
        source = mutate(source, lib, {
            "type": "add_item", "unitId": source_unit["id"], "chapterId": source_unit["chapters"][0]["id"],
            "bill": lib["bills"][1], "qty": 10,
        })
        source_item = next(it for c in source["units"][0]["chapters"] for it in c["items"])
        source = mutate(source, lib, {
            "type": "apply_norm", "unitId": source_unit["id"], "itemId": source_item["id"], "normCode": "4-1",
        })
        source = mutate(source, lib, {
            "type": "update_resource", "unitId": source_unit["id"], "code": "R001", "price": 200,
        })
        source_item = next(it for c in source["units"][0]["chapters"] for it in c["items"])
        target = new_project("目标工程", "T-4")
        target_unit = target["units"][0]
        target = mutate(target, lib, {
            "type": "add_item", "unitId": target_unit["id"], "chapterId": target_unit["chapters"][0]["id"],
            "bill": lib["bills"][1], "qty": 10,
        })
        target = reuse_pricing(target, source)
        reused = next(it for c in target["units"][0]["chapters"] for it in c["items"])
        labor = next(row for row in target["units"][0]["resources"] if row["code"] == "R001")
        self.assertEqual(labor["price"], 200)
        self.assertAlmostEqual(reused["rate"], source_item["rate"], places=2)
        self.assertAlmostEqual(reused["amount"], source_item["amount"], places=2)
        project = mutate(project, lib, {"type": "update_fees", "unitId": unit["id"], "overheadRatio": 10, "profitRatio": 5})
        item = next(it for c in project["units"][0]["chapters"] for it in c["items"] if it["id"] == first["id"])
        # 人工 1687.50，管理费 168.75，利润 84.38，直接费 4957.90
        self.assertAlmostEqual(item["overhead"], 168.75, places=2)
        self.assertAlmostEqual(item["profit"], 84.38, places=2)
        self.assertAlmostEqual(item["amount"], 5211.02, places=2)
        project = mutate(project, lib, {
            "type": "convert_norm", "unitId": unit["id"], "itemId": item["id"],
            "normId": item["norms"][0]["id"], "laborFactor": 1.2,
        })
        item = next(it for c in project["units"][0]["chapters"] for it in c["items"] if it["id"] == first["id"])
        self.assertAlmostEqual(item["norms"][0]["resources"][0]["usage"], 1.5, places=4)
        self.assertAlmostEqual(item["amount"], 5599.15, places=2)
        self.assertIn("人工×1.2", item["norms"][0]["conversion"])
        project = mutate(project, lib, {
            "type": "replace_norm_resource", "unitId": unit["id"], "itemId": item["id"],
            "normId": item["norms"][0]["id"], "fromCode": "C002", "toCode": "C003",
        })
        item = next(it for c in project["units"][0]["chapters"] for it in c["items"] if it["id"] == first["id"])
        codes = [row["code"] for row in item["norms"][0]["resources"]]
        self.assertNotIn("C002", codes)
        self.assertIn("C003", codes)
        self.assertAlmostEqual(item["amount"], 5941.35, places=2)
        project = mutate(project, lib, {
            "type": "delete_norm", "unitId": unit["id"], "itemId": item["id"], "normId": item["norms"][0]["id"],
        })
        item = next(it for c in project["units"][0]["chapters"] for it in c["items"] if it["id"] == first["id"])
        self.assertEqual(item["norms"], [])
        self.assertAlmostEqual(item["amount"], 0, places=2)
        project = mutate(project, lib, {
            "type": "apply_norm", "unitId": unit["id"], "itemId": item["id"], "normCode": "4-1",
        })
        item = next(it for c in project["units"][0]["chapters"] for it in c["items"] if it["id"] == first["id"])
        kinds = {row["kind"] for row in project_checks(project)}
        self.assertNotIn("未组价", kinds)

        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "bills.xlsx"
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "F-15-1"
            ws.append(["工程名称：样板房"])
            ws.append(["序号", "项目编码", "项目名称", "项目特征", None, "计量单位", "工程量"])
            ws.append([None, None, "门窗工程", None, None, None, None])
            ws.append([1, "010805005001", "卧室门", "成品木门", None, "樘", 2])
            wb.save(path)
            wb.close()
            imported = project_from_bill_workbook(path)
            got = imported["units"][0]["chapters"][0]["items"][0]
            self.assertEqual(imported["units"][0]["name"], "样板房")
            self.assertEqual(got["code"], "010805005001")
            self.assertAlmostEqual(got["qty"], 2)
            self.assertEqual(imported["units"][0]["chapters"][0]["name"], "门窗工程")

    def test_undo_restores_previous_quantity(self):
        from cli import main
        lib = demo_library()
        with tempfile.TemporaryDirectory() as td:
            session = Path(td)
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main(["new", "--session", str(session), "--name", "撤销工程", "--code", "U-1"]), 0)
            project = __import__("project_io").load_project(session / "project.json")
            unit = project["units"][0]
            action = {"type": "add_item", "unitId": unit["id"], "chapterId": unit["chapters"][0]["id"], "bill": lib["bills"][0], "qty": 3}
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main(["mutate", "--session", str(session), "--action", json.dumps(action)]), 0)
                self.assertEqual(main(["undo", "--session", str(session)]), 0)
            again = __import__("project_io").load_project(session / "project.json")
            self.assertEqual(again["units"][0]["chapters"][0]["items"], [])
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main(["redo", "--session", str(session)]), 0)
            redone = __import__("project_io").load_project(session / "project.json")
            self.assertEqual(redone["units"][0]["chapters"][0]["items"][0]["qty"], 3)

    def test_gbq7_round_trip(self):
        lib = demo_library()
        project = new_project("回环工程", "R-1")
        unit = project["units"][0]
        project = mutate(project, lib, {
            "type": "add_item", "unitId": unit["id"], "chapterId": unit["chapters"][0]["id"],
            "bill": lib["bills"][0], "qty": 20,
        })
        item = project["units"][0]["chapters"][0]["items"][0]
        project = mutate(project, lib, {
            "type": "apply_norm", "unitId": unit["id"], "itemId": item["id"], "normCode": "1-1",
        })
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / "out.GBQ7"
            save_gbq7(project, dest)
            again = project_from_gbq7(dest)
            got = again["units"][0]["chapters"][0]["items"][0]
            self.assertEqual(got["code"], "010101001")
            self.assertAlmostEqual(float(got["qty"]), 20)
            import openpyxl
            original = project["units"][0]["resources"][0]["code"]
            project["units"][0]["resources"][0]["code"] = original + "\x1f"
            report, data = export_workbooks(project, Path(td))
            self.assertTrue(report.exists() and data.exists())
            exported = openpyxl.load_workbook(data)
            codes = [row[1] for row in exported["09_人材机资源"].iter_rows(min_row=2, values_only=True)]
            exported.close()
            self.assertIn(original, codes)
            self.assertNotIn(original + "\x1f", codes)
            self.assertEqual(len(got.get("norms") or []), 1)
            self.assertEqual(got["norms"][0]["code"], "1-1")
            self.assertAlmostEqual(got["norms"][0]["resources"][0]["usage"], 0.045, places=4)
            kinds = {row["code"]: row["kind"] for row in again["units"][0]["resources"]}
            self.assertEqual(kinds.get("R001"), "人工")
            self.assertEqual(kinds.get("J001"), "机械")
            self.assertGreater(got.get("labor") or 0, 0)
            self.assertGreater(got.get("machine") or 0, 0)

    def test_quota_ids_validation_and_blank_quantity(self):
        import openpyxl
        from bill_import import project_from_bill_workbook

        lib = demo_library()
        project = new_project("编号工程", "ID-1")
        unit = project["units"][0]
        project = mutate(project, lib, {
            "type": "add_item", "unitId": unit["id"], "chapterId": unit["chapters"][0]["id"],
            "bill": lib["bills"][1], "qty": 10,
        })
        item = project["units"][0]["chapters"][-1]["items"][0]
        project = mutate(project, lib, {"type": "apply_norm", "unitId": unit["id"], "itemId": item["id"], "normCode": "4-1"})
        project = mutate(project, lib, {"type": "apply_norm", "unitId": unit["id"], "itemId": item["id"], "normCode": "1-1"})
        item = next(it for c in project["units"][0]["chapters"] for it in c["items"] if it["id"] == item["id"])
        project = mutate(project, lib, {"type": "delete_norm", "unitId": unit["id"], "itemId": item["id"], "normId": item["norms"][0]["id"]})
        project = mutate(project, lib, {"type": "apply_norm", "unitId": unit["id"], "itemId": item["id"], "normCode": "5-1"})
        item = next(it for c in project["units"][0]["chapters"] for it in c["items"] if it["id"] == item["id"])
        ids = [norm["id"] for norm in item["norms"]]
        self.assertEqual(len(ids), len(set(ids)))
        kept = item["norms"][0]["id"]
        project = mutate(project, lib, {"type": "delete_norm", "unitId": unit["id"], "itemId": item["id"], "normId": item["norms"][1]["id"]})
        item = next(it for c in project["units"][0]["chapters"] for it in c["items"] if it["id"] == item["id"])
        self.assertEqual([norm["id"] for norm in item["norms"]], [kept])

        project = mutate(project, lib, {
            "type": "add_item", "unitId": unit["id"], "chapterId": unit["chapters"][0]["id"],
            "bill": lib["bills"][0], "qty": 1,
        })
        project = mutate(project, lib, {
            "type": "add_item", "unitId": unit["id"], "chapterId": unit["chapters"][0]["id"],
            "bill": lib["bills"][2], "qty": 1,
        })
        chapter = next(c for c in project["units"][0]["chapters"] if c["id"] == unit["chapters"][0]["id"])
        project = mutate(project, lib, {"type": "delete_item", "unitId": unit["id"], "itemId": chapter["items"][0]["id"]})
        project = mutate(project, lib, {
            "type": "add_item", "unitId": unit["id"], "chapterId": unit["chapters"][0]["id"],
            "bill": lib["bills"][3], "qty": 1,
        })
        item_ids = [it["id"] for c in project["units"][0]["chapters"] for it in c["items"]]
        self.assertEqual(len(item_ids), len(set(item_ids)))

        with self.assertRaises(ValueError):
            mutate(project, lib, {"type": "update_item", "unitId": unit["id"], "itemId": item_ids[0], "qty": "abc"})
        with self.assertRaises(ValueError):
            mutate(project, lib, {"type": "update_resource", "unitId": unit["id"], "code": "R001", "price": -1})
        with self.assertRaises(ValueError):
            mutate(project, lib, {"type": "convert_norm", "unitId": unit["id"], "itemId": item["id"], "normId": kept, "laborFactor": "abc"})

        project = mutate(project, lib, {
            "type": "convert_norm", "unitId": unit["id"], "itemId": item["id"], "normId": kept, "laborFactor": 1.2,
        })
        item = next(it for c in project["units"][0]["chapters"] for it in c["items"] if it["id"] == item["id"])
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / "converted.GBQ7"
            save_gbq7(project, dest)
            again = project_from_gbq7(dest)
            got = next(it for c in again["units"][0]["chapters"] for it in c["items"] if it["code"] == "010401001")
            self.assertAlmostEqual(got["norms"][0]["resources"][0]["usage"], 0.054, places=4)
            self.assertAlmostEqual(got["amount"], item["amount"], places=2)

        landscape = Path("/tmp/gbq-samples/rar/丽江翔鹭文旅项目（翔鹭水岸社区）- A1-B-1样板区室外景观、室外水电管网工程、室外绿化工程-工程量清单.GBQ6")
        round20 = Path("/tmp/gbq-samples/round20.GBQ6")
        if landscape.is_file():
            opened_titles = project_from_gbq7(landscape)
            title = next(row for row in opened_titles["units"][0]["measures"] if row["kind"] == "title")
            self.assertEqual(title["style"], "")
            counts = [sum(len(chapter["items"]) for chapter in unit["chapters"]) for unit in opened_titles["units"]]
            self.assertEqual(counts, [12, 15, 29, 49])

        if round20.is_file():
            opened = project_from_gbq7(round20)
            unit = opened["units"][0]
            bill = next(it for c in unit["chapters"] for it in c["items"])
            opened = mutate(opened, lib, {"type": "apply_norm", "unitId": unit["id"], "itemId": bill["id"], "normCode": "1-1"})
            bill = next(it for c in opened["units"][0]["chapters"] for it in c["items"] if it["id"] == bill["id"])
            opened = mutate(opened, lib, {
                "type": "convert_norm", "unitId": unit["id"], "itemId": bill["id"],
                "normId": bill["norms"][0]["id"], "laborFactor": 1.2,
            })
            with tempfile.TemporaryDirectory() as td:
                dest = Path(td) / "opened.GBQ6"
                save_gbq7(opened, dest, round20)
                again = project_from_gbq7(dest)
                got = next(it for c in again["units"][0]["chapters"] for it in c["items"] if it["id"] == bill["id"])
                self.assertEqual(len(got.get("norms") or []), 1)
                self.assertAlmostEqual(got["norms"][0]["resources"][0]["usage"], 0.054, places=4)

        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "blank.xlsx"
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "F-15-1"
            ws.append(["项目编码", "项目名称", "项目特征", "计量单位", "工程量"])
            ws.append(["031001006008", "塑料管", "DN100", "m", None])
            wb.save(path)
            wb.close()
            imported = project_from_bill_workbook(path)
            got = imported["units"][0]["chapters"][0]["items"][0]
            self.assertEqual(got["code"], "031001006008")
            self.assertEqual(got["qty"], 0)

    def test_rounded_quota_matches_bill_and_measure_title(self):
        lib = demo_library()
        project = new_project("取整工程", "R-2")
        unit = project["units"][0]
        project = mutate(project, lib, {
            "type": "add_item", "unitId": unit["id"], "chapterId": unit["chapters"][0]["id"],
            "bill": lib["bills"][0], "qty": 100,
        })
        item = project["units"][0]["chapters"][0]["items"][0]
        project = mutate(project, lib, {
            "type": "apply_norm", "unitId": unit["id"], "itemId": item["id"], "normCode": "1-1",
        })
        item = project["units"][0]["chapters"][0]["items"][0]
        # 0.045*135 = 6.075 → 6.08，0.002*28 = 0.056 → 0.06，综合单价按分项合计 6.14
        self.assertAlmostEqual(item["norms"][0]["rate"], 6.14, places=2)
        self.assertAlmostEqual(item["norms"][0]["amount"], 614.00, places=2)
        self.assertAlmostEqual(item["rate"], 6.14, places=2)
        self.assertAlmostEqual(item["amount"], 614.00, places=2)
        self.assertAlmostEqual(item["labor"], 608.00, places=2)
        self.assertAlmostEqual(item["machine"], 6.00, places=2)

        unit = project["units"][0]
        project = mutate(project, lib, {
            "type": "update_measure", "unitId": unit["id"], "id": "M2", "rate": 100,
        })
        measures = {row["id"]: row for row in project["units"][0]["measures"]}
        self.assertAlmostEqual(measures["M1"]["amount"], 21.49, places=2)
        self.assertAlmostEqual(measures["M2"]["amount"], 100.00, places=2)
        self.assertAlmostEqual(measures["M0"]["amount"], 121.49, places=2)
        self.assertAlmostEqual(project["units"][0]["fees"]["measure"], 121.49, places=2)

    def test_rejects_negative_quantity_and_formula_export(self):
        import openpyxl
        from bill_import import project_from_bill_workbook

        lib = demo_library()
        project = new_project("=1+1", "+cmd")
        unit = project["units"][0]
        project = mutate(project, lib, {
            "type": "add_item", "unitId": unit["id"], "chapterId": unit["chapters"][0]["id"],
            "bill": {**lib["bills"][0], "name": '=HYPERLINK("http://evil.example","点击")'}, "qty": 1,
        })
        item = next(it for c in project["units"][0]["chapters"] for it in c["items"])
        with self.assertRaises(ValueError):
            mutate(project, lib, {"type": "update_item", "unitId": unit["id"], "itemId": item["id"], "qty": -3})
        with self.assertRaises(ValueError):
            mutate(project, lib, {
                "type": "add_item", "unitId": unit["id"], "chapterId": unit["chapters"][0]["id"],
                "bill": lib["bills"][0], "qty": -8,
            })
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "neg.xlsx"
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "F-15-1"
            ws.append(["项目编码", "项目名称", "项目特征", "计量单位", "工程量"])
            ws.append(["031001006008", "塑料管", "DN100", "m", -8])
            wb.save(path)
            wb.close()
            with self.assertRaises(ValueError):
                project_from_bill_workbook(path)
            report, data = export_workbooks(project, Path(td) / "export")
            for book in (report, data):
                loaded = openpyxl.load_workbook(book)
                try:
                    for sheet in loaded.worksheets:
                        for row in sheet.iter_rows():
                            for cell in row:
                                self.assertNotEqual(cell.data_type, "f", cell.value)
                finally:
                    loaded.close()
            loaded = openpyxl.load_workbook(data)
            try:
                names = [cell.value for row in loaded["04_分部分项清单"].iter_rows(min_row=2) for cell in row]
            finally:
                loaded.close()
            self.assertTrue(any(isinstance(value, str) and "HYPERLINK" in value for value in names))

    def test_rejects_unsafe_and_oversized_zip(self):
        import zipfile
        import gbq_native
        from gbq_native import NativeReadError, read_gbq7

        with tempfile.TemporaryDirectory() as td:
            slip = Path(td) / "slip.GBQ6"
            with zipfile.ZipFile(slip, "w") as archive:
                archive.writestr("../qingdan-slip.txt", "slip")
                archive.writestr("..\\qingdan-slip-win.txt", "slip")
                archive.writestr("GSPFiles/Bid.GSP", b"not-gsp")
            with self.assertRaises(NativeReadError):
                read_gbq7(slip)
            with self.assertRaises(NativeReadError):
                save_gbq7(new_project("保存检查", "S-9"), Path(td) / "saved.GBQ6", slip)

            huge = Path(td) / "huge.GBQ6"
            previous = gbq_native.MAX_MEMBER_BYTES
            gbq_native.MAX_MEMBER_BYTES = 32
            try:
                with zipfile.ZipFile(huge, "w") as archive:
                    archive.writestr("GSPFiles/Bid.GSP", b"x" * 64)
                with self.assertRaises(NativeReadError):
                    read_gbq7(huge)
            finally:
                gbq_native.MAX_MEMBER_BYTES = previous

    def test_long_spec_uses_action_file(self):
        from cli import main

        lib = demo_library()
        with tempfile.TemporaryDirectory() as td:
            session = Path(td)
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main(["new", "--session", str(session), "--name", "长特征", "--code", "L-1"]), 0)
            project = json.loads((session / "project.json").read_text(encoding="utf-8"))
            unit = project["units"][0]
            project = mutate(project, lib, {
                "type": "add_item", "unitId": unit["id"], "chapterId": unit["chapters"][0]["id"],
                "bill": lib["bills"][0], "qty": 1,
            })
            (session / "project.json").write_text(json.dumps(project, ensure_ascii=False), encoding="utf-8")
            item = next(it for c in project["units"][0]["chapters"] for it in c["items"])
            spec = "特征" * 20000
            action = session / "action.json"
            action.write_text(json.dumps({
                "type": "update_item", "unitId": unit["id"], "itemId": item["id"], "spec": spec,
            }, ensure_ascii=False), encoding="utf-8")
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main(["mutate", "--session", str(session), "--action-file", str(action)]), 0)
            saved = json.loads((session / "project.json").read_text(encoding="utf-8"))
            got = next(it for c in saved["units"][0]["chapters"] for it in c["items"])
            self.assertEqual(got["spec"], spec)


if __name__ == "__main__":
    unittest.main()
