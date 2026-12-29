"""Summarize paired resource counts and estimate spatial sampling error."""
import argparse
import json
from pathlib import Path

import numpy as np

from resource_census import bounds, partition, sample

COLUMNS = ("land", "iron-ore", "copper-ore", "coal", "stone", "uranium-ore",
           "wells", "oil_start", "oil_floor")


def estimates(groups, weights, x, y=None):
    """Inverse-probability total or ratio, with a linearized standard error."""
    total = weights @ x
    residual = x
    if y is not None:
        denom = weights @ y
        total /= denom
        residual = (x - total*y) / denom
    variance = 0.
    for h in np.unique(groups):
        mask = groups == h
        n = mask.sum()
        weight = weights[mask][0]
        if weight > 1:
            variance += n*weight*(weight-1)*residual[mask].var(ddof=1)
    return float(total), float(variance**.5)


def summarize(directory, scale):
    plan = sample(partition(bounds(scale)), full=scale == 30)
    groups = np.array([g for w, g, p in plan])
    weights = np.array([p for w, g, p in plan])
    data = {}
    for key in ("base", "land", "final"):
        path = directory/f"{scale}-{key}.json"
        record = json.loads(path.read_bytes())
        if (record["mode"] != ("atlas" if key == "final" else key)
                or record["scale"] != scale or record["seed"] != 42):
            raise ValueError(f"Unexpected run settings in {path}")
        rows = record["rows"]
        for row, (w, g, p) in zip(rows, plan, strict=True):
            if (row["box"], row["group"], row["weight"]) != (list(w), g, p):
                raise ValueError(f"Unpaired sample in {path}")
        data[key] = {k: np.array([r[k] for r in rows], dtype=float) for k in COLUMNS}
        data[key]["oil_start"] /= 30000
        data[key]["oil_floor"] /= 150000
    if not np.array_equal(data["final"]["land"], data["land"]["land"]):
        raise ValueError("Land masks differ between the two Earth runs")

    def result(x, y=None):
        value, se = estimates(groups, weights, x, y)
        return [round(value, 5), round(se, 5)]

    def stats(values):
        return {"totals": {k: result(x) for k, x in values.items()},
                "stone_per_coal": result(values["stone"], values["coal"]),
                "stone_per_copper": result(values["stone"], values["copper-ore"]),
                "per_million_land_tiles": {
                    k: result(x*1e6, values["land"]) for k, x in values.items() if k != "land"}}

    a, b, c, d = bounds(scale)
    return {"blocks": len(plan), "frame_tiles": (c-a)*(d-b),
            "sampled_tiles": sum(r["tiles"] for r in rows),
            "by_mode": {k: stats(v) for k, v in data.items()},
            "final_divided_by_land": {
                k: result(data["final"][k], data["land"][k]) for k in COLUMNS}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    directory = parser.parse_args().directory
    print(json.dumps({n: summarize(directory, n) for n in (30, 450)}, indent=2))
