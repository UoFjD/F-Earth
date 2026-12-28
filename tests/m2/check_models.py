"""Compare raw-reference error and global component coverage of M2 model families."""
import argparse
import json
import os
from pathlib import Path
import sys

for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[name] = "1"

import numpy as np
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import coast_shapes
import earth_source
from generalize import generalize, periodic_labels
from hybrid import refine
from multires import fit_base


def coverage(reference, output, connectivity):
    """Count entire components with no overlap at all, in each direction."""
    source, n = periodic_labels(reference, connectivity)
    actual, m = periodic_labels(output, connectivity)
    source_area = np.zeros(n + 1, dtype=np.int64)
    seen = np.zeros(n + 1, dtype=bool)
    supported = np.zeros(m + 1, dtype=bool)
    for i in range(0, len(reference), 128):
        region = slice(i, i + 128)
        left, right = source[region], actual[region]
        source_area += np.bincount(left.ravel(), minlength=n + 1)
        seen[left[output[region]]] = True
        supported[right[reference[region]]] = True
    missing = source_area[1:][~seen[1:]]
    return dict(source=n, fitted=m, missed=len(missing),
                missed_pixels=int(missing.sum()), missed_ge64=int((missing >= 64).sum()),
                unsupported=int((~supported[1:]).sum()))


def blocked_water(target, fitted):
    """Count local water disconnections from patches of spurious land.

    In a 32-pixel margin, the patch must touch at least two correctly
    classified water regions of 128+ pixels that cannot reach each other
    through the fitted water. This measures gaps, not named straits.
    """
    labels, count = periodic_labels(fitted & ~target, 4)
    if not count:
        return 0
    y, x = np.where(labels)
    ids = labels[y, x]
    order = np.argsort(ids, kind="stable")
    cuts = np.bincount(ids)[1:].cumsum()[:-1]
    del labels
    height, width = target.shape
    total = 0
    for indices in np.split(order, cuts):
        yy, xx = y[indices], x[indices]
        xx = (xx - xx[0] + width // 2) % width - width // 2 + xx[0]
        top = max(0, yy.min() - 32)
        rows = slice(top, min(height, yy.max() + 33))
        left = xx.min() - 32
        cols = np.arange(left, xx.max() + 33) % width
        dry = fitted[rows][:, cols]
        patch = np.zeros_like(dry)
        patch[yy - top, xx - left] = True
        boundary = ndimage.binary_dilation(patch)
        water, _ = ndimage.label(~(dry | target[rows][:, cols]))
        neighbors = np.unique(water[boundary])
        neighbors = neighbors[neighbors != 0]
        if len(neighbors) < 2:
            continue
        sizes = np.bincount(water.ravel())
        keep = neighbors[sizes[neighbors] >= 128]
        if len(keep) < 2:
            continue
        routes, _ = ndimage.label(~dry)
        points = boundary & np.isin(water, keep)
        total += int(np.unique(routes[points]).size > 1)
    return total


def measure(raw, coast, target, model):
    fitted = model["field"] > 0
    error = fitted != raw
    return dict(digest=model["digest"], terms=model["count"],
                coarse=len(model["coarse_terms"]),
                raw_agreement=1 - float(error.mean()),
                target_agreement=1 - float((fitted != target).mean()),
                blocked_water=blocked_water(target, fitted),
                coast_errors=int((error & coast).sum()),
                coast_error_rate=float((error & coast).sum() / coast.sum()),
                land=coverage(raw, fitted, 8), water=coverage(~raw, ~fitted, 4))


def compare(data, base_terms, residual_terms, fit_width, rankings):
    if base_terms < 544 or residual_terms < 0 or base_terms + residual_terms + 544 >= 20000:
        raise ValueError("Expected at least 544 base terms and fewer than 20000 including 544 coarse")
    raw = earth_source.build_raw_mask(data, width=16384)
    coast = np.abs(earth_source.signed_distance(raw)) <= 6
    target, stats = generalize(raw)
    sdf = earth_source.signed_distance(target)
    common = dict(fit_width=fit_width, iterations=20)
    control = fit_base(sdf, terms=base_terms + residual_terms, **common)
    control = refine(control, target, [], residual_terms=0)
    report = {"tent": measure(raw, coast, target, control)}
    del control
    base = fit_base(sdf, terms=base_terms, **common)
    del sdf
    options = coast_shapes.candidates(target, base["field"] > 0) if residual_terms else []
    for ranking in rankings:
        result = refine(base, target, options, residual_terms=residual_terms, ranking=ranking)
        report[ranking] = measure(raw, coast, target, result)
        report[ranking]["selection"] = result["selection"]
        del result
    stats.pop("removed_component_ids", None)
    return dict(base_terms=base_terms, residual_terms=residual_terms,
                generalization=stats, coast_pixels=int(coast.sum()),
                grid_size=raw.size, models=report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--base-terms", type=int, default=11500)
    parser.add_argument("--residual-terms", type=int, default=2500)
    parser.add_argument("--fit-width", type=int, default=4096)
    parser.add_argument("--ranking", choices=("exact", "mlp", "area", "linear"),
                        nargs="+", default=("exact", "mlp"))
    args = parser.parse_args()
    result = compare(args.data, args.base_terms, args.residual_terms,
                     args.fit_width, args.ranking)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
