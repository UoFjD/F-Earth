"""Offline validation of candidate ranking with disjoint, single-term corrections.

The reference map provides labels. No in-game surface or geographic landmark
definitions are involved. Each prediction is made by a model trained on the
other three longitude bands. Counting only useful new terms separates expression
cost from the number of candidates evaluated by the offline compiler.
"""
import argparse
import json
import os
from pathlib import Path
import sys

for key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[key] = "1"

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from coast_rank import crossfit_scores
import earth_source
from generalize import generalize
from multires import fit_base, render_terms

STEP = 16
SIDE = STEP * 2
COEFFICIENTS = (-4, -2, -1, -.5, -.25, .25, .5, 1, 2, 4)
GOAL = 75000


def windows(strip):
    return strip.reshape(SIDE, -1, SIDE).transpose(1, 0, 2)


def totals(values):
    return values.sum(axis=(1, 2))


def descriptors(target, base, tent):
    # Only one in four pixels is available to the ranker.
    error = (base > 0) != target
    sign = target.astype(float) * 2 - 1
    magnitude = np.abs(base)
    return np.column_stack([
        totals(error),
        abs(totals(error * sign * tent)),
        abs(totals(np.maximum(1 - sign * base, 0) * sign * tent)),
        totals(error * tent), totals(error * tent * tent),
        totals(error * magnitude), totals((magnitude < .25) * tent),
        totals(target), totals(base > 0), abs(totals(error * sign)),
        totals(error * (magnitude > .7)), totals(error * (magnitude < .2)),
        totals(error * (magnitude > 1.5)), magnitude.mean(axis=(1, 2)),
    ])


def observations(target, model):
    height, width = target.shape
    used = np.zeros((height // SIDE, width // SIDE), dtype=bool)
    for step, row, col, _ in model["fine_terms"]:
        if step == STEP and row % 2 == col % 2 == 1:
            used[row // 2, col // 2] = True
    axis = 1 - np.abs(np.arange(SIDE) - STEP) / STEP
    tent = np.outer(axis, axis)
    features, gains, groups, terms = [], [], [], []
    for start in range(0, height, SIDE):
        strip = slice(start, start + SIDE)
        actual = windows(target[strip])
        base = windows(model["field"][strip])
        sample = np.s_[:, ::2, ::2]
        coarse = actual[sample]
        predicted = base[sample]
        errors = (predicted > 0) != coarse
        keep = errors.any(axis=(1, 2)) & ~used[start // SIDE]
        if not keep.any():
            continue
        features.append(descriptors(coarse[keep], predicted[keep], tent[::2, ::2]))
        columns = np.flatnonzero(keep)
        groups.append(columns * 4 // used.shape[1])

        # Exact grid benefit for this coefficient menu, including new errors.
        actual, base = actual[keep], base[keep]
        before = totals((base > 0) != actual)
        best = np.zeros(len(actual))
        weights = np.zeros(len(actual))
        for coeff in COEFFICIENTS:
            gain = before - totals((base + coeff * tent > 0) != actual)
            weights[gain > best] = coeff
            best = np.maximum(best, gain)
        gains.append(best)
        terms.extend((STEP, start // STEP + 1, int(x * 2 + 1), float(a))
                     for x, a in zip(columns, weights))
    return np.vstack(features), np.concatenate(gains), np.concatenate(groups), terms


def compare(target, model):
    x, y, bands, terms = observations(target, model)
    rankings = {
        "pixel_count": x[:, 0], "tent_weighted": x[:, 1], "gradient": x[:, 2],
        "linear": crossfit_scores(x, y, bands, method="linear"),
        "mlp": crossfit_scores(x, y, bands, method="mlp"),
        "exact": y,
    }
    results = {}
    for name, scores in rankings.items():
        order = np.argsort(-scores, kind="stable")
        useful = order[y[order] > 0]
        cumulative = np.cumsum(y[useful])
        if len(useful) < 2000 or cumulative[-1] < GOAL:
            raise ValueError("Not enough positive-gain candidates for this benchmark")
        count = int(np.searchsorted(cumulative, GOAL)) + 1
        # Validate that summing non-overlapping gains matches the actual field.
        if name in ("mlp", "exact"):
            chosen = [terms[k] for k in useful[:count]]
            full = render_terms(model["width"], model["fine_terms"] + chosen)
            delta = (np.count_nonzero((model["field"] > 0) != target)
                     - np.count_nonzero((full > 0) != target))
            if int(cumulative[count - 1]) != delta:
                raise ValueError("Incremental and rendered gains disagree")
            del full
        # Simulate screening. The benchmark computes all labels once, including
        # those used for training. These counts are not end-to-end timings.
        evaluated, per_band = 0, []
        for band in range(4):
            local = order[bands[order] == band]
            if name != "exact":
                local = local[:len(local) // 4]
            evaluated += len(local)
            per_band.append(int(np.sort(y[local])[-250:].sum()))
        results[name] = {
            "gain_at_terms": {n: int(cumulative[n - 1]) for n in (500, 1000, 2000)},
            "terms_for_75000": count,
            "screened_candidates": evaluated,
            "screened_gain_at_250_per_band": per_band,
            "screened_gain": sum(per_band),
        }
    return dict(base_digest=model["digest"], base_terms=model["count"],
                candidates=len(y), positive=int(np.count_nonzero(y)),
                band_sizes=np.bincount(bands).tolist(), results=results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    args = parser.parse_args()
    raw = earth_source.build_raw_mask(args.data, width=16384)
    target, _ = generalize(raw)
    base = fit_base(earth_source.signed_distance(target))
    print(json.dumps(compare(target, base), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
