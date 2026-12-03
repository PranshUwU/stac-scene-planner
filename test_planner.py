import json
import unittest
from pathlib import Path

from planner import covers, plan


ROOT = Path(__file__).resolve().parent


class PlannerTests(unittest.TestCase):
    def setUp(self):
        self.catalog = json.loads((ROOT / "scenes.json").read_text())
        self.request = json.loads((ROOT / "request.json").read_text())

    def test_demo_uses_same_budget_and_finds_eastern_sites(self):
        result = plan(self.catalog, self.request)
        self.assertEqual(result["plan"]["slots_covered"], 6)
        self.assertEqual(result["clearest_first"]["slots_covered"], 2)
        self.assertEqual(result["plan"]["quality_score"], 5.22)
        for report in (result["plan"], result["clearest_first"]):
            self.assertEqual(report["bytes_used"], self.request["budget_bytes"])

    def test_reverse_catalog_preserves_selection(self):
        expected = plan(self.catalog, self.request)
        self.catalog["features"].reverse()
        self.assertEqual(plan(self.catalog, self.request), expected)

    def test_empty_budget_exposes_every_gap(self):
        self.request["budget_bytes"] = 0
        report = plan(self.catalog, self.request)["plan"]
        self.assertEqual(len(report["gaps"]), 6)
        self.assertEqual(report["selected"], [])

    def test_month_uses_utc_and_assets_with_unknown_cost_are_excluded(self):
        scene = self.catalog["features"][0]
        scene["properties"]["datetime"] = "2026-06-01T01:00:00+05:00"
        del self.catalog["features"][1]["assets"]["reflectance"]["file:size"]
        exclusions = plan(self.catalog, self.request)["excluded"]
        self.assertEqual(exclusions[scene["id"]], "outside requested months")
        self.assertIn("size", exclusions["jun-west-09"])

    def test_footprint_holes_and_disjoint_polygons(self):
        outer = [[0,0],[4,0],[4,4],[0,4],[0,0]]
        hole = [[1,1],[1,2],[2,2],[2,1],[1,1]]
        other = [[5,0],[6,0],[6,1],[5,1],[5,0]]
        shape = [[outer, hole], [other]]
        self.assertFalse(covers((1.5,1.5), shape))
        self.assertTrue(covers((1,1.5), shape))
        self.assertTrue(covers((5.5,0.5), shape))
        self.assertFalse(covers((4.5,0.5), shape))

    def test_duplicate_ids_fail_explicitly(self):
        self.catalog["features"].append(self.catalog["features"][0])
        with self.assertRaisesRegex(ValueError, "duplicate scene id"):
            plan(self.catalog, self.request)

    def test_cost_never_exceeds_fractional_scene_budget(self):
        self.request["budget_bytes"] = 2_500_000
        for mode in ("plan", "clearest_first"):
            self.assertLessEqual(plan(self.catalog, self.request)[mode]["bytes_used"], 2_500_000)


if __name__ == "__main__":
    unittest.main()
