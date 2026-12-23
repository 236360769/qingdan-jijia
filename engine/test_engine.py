# -*- coding: utf-8 -*-
import json
import tempfile
import unittest
from pathlib import Path

from export_book import export_workbooks
from library import demo_library, import_library_xlsx, write_library_template
from pricing import recalc
from project_io import mutate, new_project, project_from_gbq7, save_gbq7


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
            self.assertEqual(main(["new", "--session", str(session), "--name", "撤销工程", "--code", "U-1"]), 0)
            project = __import__("project_io").load_project(session / "project.json")
            unit = project["units"][0]
            action = {"type": "add_item", "unitId": unit["id"], "chapterId": unit["chapters"][0]["id"], "bill": lib["bills"][0], "qty": 3}
            self.assertEqual(main(["mutate", "--session", str(session), "--action", json.dumps(action)]), 0)
            self.assertEqual(main(["undo", "--session", str(session)]), 0)
            again = __import__("project_io").load_project(session / "project.json")
            self.assertEqual(again["units"][0]["chapters"][0]["items"], [])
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
            report, data = export_workbooks(project, Path(td))
            self.assertTrue(report.exists() and data.exists())


if __name__ == "__main__":
    unittest.main()
