"""Reconstruct the vector winding field and compare it to the 10m reference."""
import argparse
import json
from pathlib import Path

from check_models import coverage, blocked_water, generalize, earth_source
import numpy as np
import vector_model


def scanlines(edges, width):
    """Evaluate the directed edge crossings at every pixel center.

    An edge contributes its sign to the open prefix west of its crossing.
    Horizontal edges are absent. No rasterized coast is read by this evaluator.
    """
    height = width // 2
    mask = np.zeros((height, width), dtype=bool)
    if len(edges) == 0:
        return mask
    x0, y0, x1, y1 = np.asarray(edges, dtype=np.float64).T
    slopes = (x1 - x0) / (y1 - y0)
    sign = np.sign(y1 - y0)
    longitude = (np.arange(width) + 0.5) * (360 / width) - 180
    for row in range(height):
        lat = 90 - (row + 0.5) * (180 / height)
        active = (lat >= y0) != (lat >= y1)
        where = x0[active] + (lat - y0[active]) * slopes[active]
        ends = longitude.searchsorted(where)
        delta = np.bincount(ends, weights=sign[active], minlength=width + 1)
        values = delta[:0:-1].cumsum()[::-1]
        if np.any((values < 0) | (values > 1)) or delta.sum() != 0:
            raise ValueError(f"Non-simple or open ring on scanline {row}")
        mask[row] = values > 0
    return mask


def audit(data):
    model = vector_model.build_playable_model(data)
    raw = earth_source.build_raw_mask(data, width=16384)
    fitted = scanlines(model["vector_edges"], raw.shape[1])
    coast = np.abs(earth_source.signed_distance(raw)) <= 6
    target, _ = generalize(raw)
    errors = raw != fitted
    return dict(reference="Natural Earth 1:10m", width=raw.shape[1],
                digest=model["digest"], detail=model["detail"],
                edges=model["count"], coarse=len(model["coarse_terms"]),
                raw_agreement=1 - float(errors.mean()),
                coast_error_rate=float(np.sum(coast & errors) / coast.sum()),
                land=coverage(raw, fitted, 8), water=coverage(~raw, ~fitted, 4),
                blocked_water=blocked_water(target, fitted))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    options = parser.parse_args()
    print(json.dumps(audit(options.data), indent=2))
