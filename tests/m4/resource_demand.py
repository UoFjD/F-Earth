"""Compare material budgets using a local Factorio Base --dump-data export."""
import argparse
from collections import Counter
import json
from pathlib import Path

from scipy.optimize import linprog

OIL = ("heavy-oil", "light-oil", "petroleum-gas", "solid-fuel")
PROCESS = ("advanced-oil-processing", "heavy-oil-cracking", "light-oil-cracking",
           "solid-fuel-from-heavy-oil", "solid-fuel-from-light-oil",
           "solid-fuel-from-petroleum-gas")
SOLIDS = ("iron-ore", "copper-ore", "coal", "stone", "uranium-ore")


def unlock(techs, target):
    seen, totals = set(), Counter()

    def visit(key):
        if key in seen:
            return
        seen.add(key)
        tech = techs[key]
        for prereq in tech.get("prerequisites", []):
            visit(prereq)
        if "unit" in tech:
            unit = tech["unit"]
            for pack, count in unit["ingredients"]:
                totals[pack] += unit["count"] * count

    visit(target)
    return totals


def crude(recipes, totals):
    # Use the same refinery outputs together. Linear rates allow fractional
    # crafts and storage of any surplus, with no coal liquefaction.
    def net(name, item):
        def amount(side):
            return sum(v["amount"] for v in recipes[name][side] if v["name"] == item)
        return amount("ingredients") - amount("results")

    result = linprog([net(k, "crude-oil") for k in PROCESS],
                     A_ub=[[net(k, item) for k in PROCESS] for item in OIL],
                     b_ub=[-totals[item] for item in OIL])
    if not result.success:
        raise ValueError(result.message)
    return result.fun


def requirements(recipes, outputs):
    totals = Counter()

    def expand(item, quantity):
        if item == "water":
            return
        if item in SOLIDS or item in OIL:
            totals[item] += quantity
            return
        recipe = recipes[item]
        product, = recipe["results"]
        if product["name"] != item:
            raise ValueError(f"Expected a single output for {item}")
        for ingredient in recipe["ingredients"]:
            expand(ingredient["name"], quantity * ingredient["amount"] / product["amount"])

    for key, count in outputs.items():
        expand(key, count)
    result = {k: round(totals[k], 3) for k in SOLIDS}
    result["crude-oil"] = round(crude(recipes, totals), 3) if any(totals[k] for k in OIL) else 0
    return result


def budgets(data):
    techs, recipes = data["technology"], data["recipe"]
    packs = unlock(techs, "rocket-silo")
    parts = data["rocket-silo"]["rocket-silo"]["rocket_parts_required"]
    launch = {"rocket-part": parts}
    space, = data["item"]["satellite"]["rocket_launch_products"]
    if space["name"] != "space-science-pack":
        raise ValueError("Expected Base satellite science output")
    rate = 100 / space["amount"]
    science = {k: 100 for k in packs} | {"rocket-part": parts * rate, "satellite": rate}
    return {
        "silo_research_packs": packs,
        "research_silo_and_one_rocket": requirements(recipes, packs | launch | {"rocket-silo": 1}),
        "spm100_six": requirements(recipes, science),
        "spm100_seven": requirements(recipes, science | {"military-science-pack": 100}),
        "landfill": requirements(recipes, {"landfill": 1}),
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("dump", type=Path)
    print(json.dumps(budgets(json.loads(cli.parse_args().dump.read_bytes())), indent=2))
