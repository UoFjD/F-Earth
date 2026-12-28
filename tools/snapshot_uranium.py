"""Normalize a Wikidata Query Service result to a pinned CC0 mine snapshot."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import re

QUERY = """SELECT DISTINCT ?site ?coord ?country WHERE {
  VALUES ?out {wd:Q1542864 wd:Q1098}
  ?site wdt:P1056 ?out ; wdt:P31/wdt:P279* wd:Q820477 ; wdt:P625 ?coord .
  OPTIONAL { ?site wdt:P17 ?country }
}
ORDER BY ?site
"""


def normalize(bindings):
    points = defaultdict(set)
    for r in bindings:
        site = r["site"]["value"].rsplit("/", 1)[-1]
        coord = re.fullmatch(r"Point\(([-.0-9]+) ([-.0-9]+)\)", r["coord"]["value"])
        if re.fullmatch("Q[0-9]+", site) and coord:
            x, y = map(float, coord.groups())
            if -180 <= x <= 180 and -90 <= y <= 90:
                points[site].add((round(x, 6), round(y, 6)))
    # An item with conflicting point locations must not count as several mines.
    rows = [[site, *next(iter(p))] for site, p in sorted(points.items()) if len(p) == 1]
    if not rows:
        raise ValueError("No unambiguous Wikidata mine coordinates")
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path, help="SPARQL JSON from https://query.wikidata.org/")
    parser.add_argument("date", help="date the source was queried (YYYY-MM-DD)")
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    rows = normalize(json.loads(args.result.read_bytes())["results"]["bindings"])
    snapshot = dict(source="https://query.wikidata.org/", license="CC0-1.0", date=args.date,
                    query=QUERY, columns=["item", "longitude", "latitude"], mines=rows)
    args.out.write_text(json.dumps(snapshot, separators=(",", ":"))+"\n", encoding="utf-8")
