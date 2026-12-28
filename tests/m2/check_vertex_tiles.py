"""Scan for warped integer grid points near vertices, then compare both real ZIPs."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import tempfile

import numpy as np

from check_equivalence import (NATIVE_SCENARIOS, prepare_case, run_factorio,
                               run_snapshot, validate_snapshot)
from check_winding import (fast_winding, vector_model, vector_version, winding)
import vertex_winding


def scan(game, folder, package, name, scenario, source):
    case, config, mods = prepare_case(
        folder, name, game, package, {}, Path(__file__).with_name("vertices.lua"))
    (mods/"fe-probe_0.1.0/vertices.lua").write_text(source)
    gen = case/"map.json"
    gen.write_text(json.dumps({"property_expression_names": scenario["options"]}))
    run_factorio(game, config, mods, ["--create", case/"save.zip", "--map-gen-settings", gen,
                                      "--map-gen-seed", scenario["seed"]], "scan")
    data = json.loads((case/"script-output/scan.json").read_text())
    if (not np.isclose(data["scale"], scenario["expected"]["fe_scale"], rtol=2e-7)
            or data["seed"] != scenario["seed"] or data["queries"] <= 0):
        raise ValueError("Unexpected scan settings")
    points = sorted(set(map(tuple, data.pop("hits"))))
    data["inside"] = len(points)
    return data, np.asarray(points, dtype=np.int64).reshape(-1, 2)


def compare(game, root, baseline, candidate, edges):
    if (fast_winding.winding_expression(edges, rebase=True) != winding(baseline)
            or vertex_winding.winding_expression(edges) != winding(candidate)):
        raise ValueError("Rebuilt coastlines differ from archived expressions")
    vertices = sorted({(fast_winding._norm(x, 11), fast_winding._norm(y, 11))
                       for a, b, c, d in edges for x, y in ((a, b), (c, d))})
    radius = vertex_winding.VERTEX_RADIUS
    coords = json.dumps(vertices).replace("[", "{").replace("]", "}")
    source = "return {radius=" + str(radius) + ", vertices=" + coords + "}"
    cases = {}
    for name, spec in NATIVE_SCENARIOS.items():
        result, points = scan(game, root, candidate, name, spec, source)
        # A small map can have zero or one hit. Validate the two ZIPs with
        # separate inland Australia and Pacific controls, then exclude both.
        scale = result["scale"]
        control = np.rint(np.array([[-12.33, -17.88], [62.67, -22.88]]) * scale)
        queries = np.vstack((points, control.astype(np.int64)))
        fields = []
        for label, package in (("baseline", baseline), ("candidate", candidate)):
            meta, values = run_snapshot(game, root, name, label, package, spec["seed"],
                                        {}, queries, options=spec["options"])
            validate_snapshot(meta, values, spec["expected"], queries, min_samples=2,
                              native=True, expected_version=vector_version(package))
            if values[-2:, 0].tolist() != [1, -1]:
                raise ValueError("Land and sea controls failed")
            fields.append(values[:-2])
        a, b = fields
        changed = a[:, 0] != b[:, 0]
        result.update(fine_changed=int(changed.sum()), positions=points[changed].tolist(),
                      elevation_sign_changed=int(((a[:, 1] > 0) != (b[:, 1] > 0)).sum()),
                      coarse_changed=int((a[:, 2] != b[:, 2]).sum()))
        cases[name] = result
        print(name, result["queries"], result["inside"], result["fine_changed"], flush=True)
    return dict(baseline=sha256(baseline.read_bytes()).hexdigest(),
                candidate=sha256(candidate.read_bytes()).hexdigest(),
                vertices=len(vertices), radius=radius, cases=cases)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("game", "data", "baseline", "candidate", "output"):
        parser.add_argument("--"+key, type=Path, required=True)
    args = parser.parse_args()
    edges = vector_model.build_playable_model(args.data, refine_triangles=True)["vector_edges"]
    with tempfile.TemporaryDirectory(prefix="fe-vertices-") as tmp:
        report = compare(args.game.resolve(), Path(tmp), args.baseline, args.candidate, edges)
    args.output.write_text(json.dumps(report, indent=2)+"\n")
