import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent / "m4"))
from resource_demand import requirements, unlock


class MaterialCostTests(unittest.TestCase):
    def test_shared_prerequisite_once_and_no_cost_for_trigger(self):
        techs = {"a": {"unit": {"count": 10, "ingredients": [["red", 2]]}},
                 "b": {"prerequisites": ["a"]}, "c": {"prerequisites": ["a"]},
                 "d": {"prerequisites": ["b", "c"]}}
        self.assertEqual(unlock(techs, "d"), {"red": 20})

    def test_batch_sizes_are_used_recursively(self):
        recipes = {
            "brick": {"ingredients": [{"name": "stone", "amount": 2}],
                      "results": [{"name": "brick", "amount": 1}]},
            "road": {"ingredients": [{"name": "brick", "amount": 5}],
                     "results": [{"name": "road", "amount": 10}]}}
        self.assertEqual(requirements(recipes, {"road": 100})["stone"], 100)
