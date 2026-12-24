#!/usr/bin/env python3
"""Run every query of the dashboard against a live Prometheus and report errors and empty panels.

    tools/verify-queries.py --prom http://prometheus:9090 --job node_exporter --data-mount /
"""
import argparse
import json
import os
import re
import urllib.parse
import urllib.request

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("--prom", required=True)
ap.add_argument("--dashboard", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "dashboards", "neo4j-community.json"))
ap.add_argument("--job", default="node_exporter")
ap.add_argument("--instance", default=".*")
ap.add_argument("--data-mount", default="/")
ap.add_argument("--haproxy", default="neo4j")
ap.add_argument("--tls-probe", default=".*:7687")
args = ap.parse_args()
values = {"job": args.job, "instance": args.instance, "data_mount": args.data_mount, "haproxy": args.haproxy,
          "tls_probe": args.tls_probe}

dash = json.load(open(args.dashboard))
queries = [(p.get("title"), t["expr"]) for p in dash["panels"] for t in p.get("targets", [])]
errors, empty = [], []
for title, expr in queries:
    q = re.sub(r"\$(\w+)", lambda g: values.get(g.group(1), g.group(0)), expr.replace('instance="$tls_probe"', 'instance=~"$tls_probe"'))
    try:
        url = args.prom.rstrip("/") + "/api/v1/query?" + urllib.parse.urlencode({"query": q})
        if not json.load(urllib.request.urlopen(url, timeout=30))["data"]["result"]:
            empty.append(title)
    except Exception as e:  # report and go on
        errors.append((title, str(e)[:120]))
print(f"{len(queries)} queries: {len(queries) - len(errors) - len(empty)} with data, {len(empty)} empty, {len(errors)} errors")
for title in sorted(set(empty)):
    print("  empty:", title)
for title, e in errors:
    print("  error:", title, e)
raise SystemExit(1 if errors else 0)
