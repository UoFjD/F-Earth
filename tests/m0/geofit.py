"""Build a nested multilevel interpolant from Natural Earth land, for M0 only."""
from hashlib import sha256
from pathlib import Path
import sys

import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import distance_transform_edt
import shapefile

W, H = 8192, 4096
DIGEST = "e547d749445eaa0964aba76738090ec88f5e63c4585122170f98c67a7ea922dc"


def target(path):
    if sha256(path.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Unexpected Natural Earth archive; verify version first")
    canvas = Image.new("L", (W, H))
    draw = ImageDraw.Draw(canvas)
    rings = []
    with shapefile.Reader(str(path)) as shapes:
        for shape in shapes.iterShapes():
            for start, end in zip(shape.parts, list(shape.parts[1:]) + [len(shape.points)]):
                ring = shape.points[start:end]
                xy = np.asarray(ring)[:, :2]
                x, y = xy.T
                area = np.sum(x * np.roll(y, -1) - y * np.roll(x, -1))
                points = np.column_stack(((x+180)*W/360, (90-y)*H/180)).astype(int)
                rings.append((abs(area), int(area < 0), points))
    for _, land, points in sorted(rings, key=lambda t: -t[0]):
        draw.polygon(points.ravel().tolist(), fill=land)
    mask = np.asarray(canvas).astype(bool)
    print("land fraction", mask.mean(), flush=True)
    if not 0.25 < mask.mean() < 0.45:
        raise ValueError("Unexpected land coverage")
    # Only distances within eight pixels matter. Longitude wraps, latitude does not.
    mask = np.pad(mask, ((0, 0), (8, 8)), mode="wrap")
    d = distance_transform_edt(mask).astype("f")
    d -= distance_transform_edt(~mask).astype("f")
    return np.clip(d[:, 8:-8], -8, 8)


def fit(d):
    parts = []
    for h in (256, 128, 64, 32, 16, 8, 4, 2, 1):
        grid = d[::h, ::h]
        grid = np.vstack((grid, d[-1, ::h]))
        if h == 256:
            delta = grid
        else:
            # Exact interpolation of the previous lattice at new midpoints.
            approx = grid.copy()
            approx[::2, 1::2] = (grid[::2, ::2] + np.roll(grid[::2, ::2], -1, axis=1))/2
            approx[1::2] = (approx[:-1:2] + approx[2::2])/2
            delta = grid - approx
        j, i = np.nonzero(abs(delta) > 1e-5)
        c = delta[j, i]
        score = np.abs(c) * h
        parts.append(np.column_stack((score, i*h, j*h, np.full(len(c), h), c)))
        print(h, len(c), flush=True)
    a = np.vstack(parts)
    return a[np.argsort(-a[:, 0], kind="stable"), 1:]


if __name__ == "__main__":
    archive = Path(sys.argv[1])
    d = target(archive)
    np.save(archive.with_name("terms.npy"), fit(d))
    np.save(archive.with_name("sdf.npy"), d)
