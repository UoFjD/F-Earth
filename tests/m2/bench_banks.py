"""Build matched vector packages with and without bank correction for timing."""
import argparse
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import package_mod
import vector_detail
from bench_models import run


def unchanged(simplified, reference, **kwargs):
    return simplified, dict(eligible_pairs=0, accepted_pairs=0,
                            added_edges=0, rejections={})


def compare(data, others):
    with tempfile.TemporaryDirectory(prefix="fe-vector-compare-") as tmp:
        base = Path(tmp)
        with patch.object(vector_detail, "restore_banks", side_effect=unchanged):
            off = package_mod.build_vector_package(data, out_dir=base / "without-banks")
        on = package_mod.build_vector_package(data, out_dir=base / "with-banks")
        if on["terms"] - off["terms"] != on["detail"]["added_edges"]:
            raise ValueError("Inconsistent bank correction accounting")
        samples = run([Path(off["path"]), Path(on["path"]), *others])
        return dict(edges_without=off["terms"], edges_with=on["terms"],
                    coarse=on["coarse_terms"], cases=samples)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("others", nargs="*", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(args.data, args.others), indent=2))
