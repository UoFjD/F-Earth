"""Collect raw logs into a portable JSONL file, or summarize that file."""
from collections import defaultdict
from pathlib import Path
import hashlib
import json
import math
import re
import statistics
import sys


def collect(folder):
    for group in ("pilot", "repeat", "controls"):
        for line in (folder/group/"metrics.jsonl").read_text().splitlines():
            item = json.loads(line)
            if "failure" in item:
                raise RuntimeError(item)
            path = folder/group/f"{item['run']}-{item['mode']}"
            log = (path/"preview.log").read_text()
            item["render_s"] = float(re.search(r"Map preview generation time: ([\d.]+)", log)[1])
            item["png_sha256"] = hashlib.sha256((path/"preview.png").read_bytes()).hexdigest()
            item["group"] = group
            print(json.dumps(item))


def summarize(path):
    samples = defaultdict(list)
    for line in path.read_text().splitlines():
        item = json.loads(line)
        if item["group"] != "pilot":
            samples[item["mode"]].append(item)
    for mode, rows in samples.items():
        def med(field):
            return statistics.median(x[field] for x in rows)
        rates = [x["chunks_s"] for x in rows]
        batches = sorted(t for x in rows for t in x["batch_s"])
        sites = [round(statistics.median(v), 3) for v in zip(*(x["batch_s"] for x in rows))]
        print(mode, len(rows), "init/create/preview/render", *(med(k) for k in
              ("init_s", "create_s", "preview_s", "render_s")),
              "chunks/s", min(rates), med("chunks_s"), max(rates), "MiB", round(med("bench_kib")/1024),
              "p95", batches[math.ceil(0.95*len(batches))-1], "sites", sites,
              "png variants", len({x["png_sha256"] for x in rows}))


if __name__ == "__main__":
    arg = Path(sys.argv[1])
    if arg.is_dir():
        collect(arg)
    else:
        summarize(arg)
