"""Grid-node sign error of the retained coefficients, before game tile selection."""
import json
from pathlib import Path
import sys

import numpy as np


def reconstruct(terms):
    # Subdivide the previous interpolant then add the retained detail coefficients.
    image = None
    for step in (256, 128, 64, 32, 16, 8, 4, 2, 1):
        layer = np.empty((4096//step + 1, 8192//step), dtype="f")
        if image is None:
            layer.fill(0)
        else:
            layer[::2, ::2] = image
            layer[::2, 1::2] = (image + np.roll(image, -1, axis=1)) / 2
            layer[1::2] = (layer[::2][:-1] + layer[2::2])/2
        x, y, _, c = terms[terms[:, 2] == step].T
        layer[y.astype(int)//step, x.astype(int)//step] += c
        image = layer
    return image[:-1]


if __name__ == "__main__":
    d = Path(sys.argv[1])
    sdf = np.load(d/"sdf.npy", mmap_mode="r")
    terms = np.load(d/"terms.npy", mmap_mode="r")
    coast = np.abs(sdf) <= 2
    for n in (10000, 30000, 50000, 100000, len(terms)):
        output = reconstruct(terms[:n])
        errors = (output > 0) != (sdf > 0)
        print(json.dumps(dict(n=n, errors=int(errors.sum()), pixels=sdf.size,
                              coastal_errors=int(errors[coast].sum()), coastal_pixels=int(coast.sum()))))
        if n == len(terms):
            np.testing.assert_allclose(output, sdf, atol=0.0001)
