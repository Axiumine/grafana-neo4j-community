#!/usr/bin/env python3
"""Generate the Grafana dashboard "Neo4j (Community)".

Neo4j Community has no metrics endpoint (neo4j_* metrics need Enterprise), so the dashboard is built from the
neo4j_ce_* series that collector/neo4j-metrics and the replication scripts write for node_exporter, plus
node_exporter's own host metrics. The HAProxy and TLS probe rows need HAProxy and a blackbox_exporter probe
in front of Neo4j; their names are dashboard variables, and without them those rows show no data.

    tools/make-dashboard.py                                  # dashboards/neo4j-community.json
    tools/make-dashboard.py --haproxy bolt                   # other default for the "HAProxy proxy" variable
    tools/make-dashboard.py --tls-probe neo4j.example:7687   # default for the "TLS probe" variable
"""
import argparse
import json
import os

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("--haproxy", default="neo4j", metavar="PROXY", help="default of the \"HAProxy proxy\" variable")
ap.add_argument("--tls-probe", metavar="INSTANCE", help="default of the \"TLS probe\" variable (else: first probed instance on port 7687)")
ap.add_argument("--data-mount", default="/", metavar="PATH", help="default of the \"Data mount point\" variable")
ap.add_argument("--output", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "dashboards", "neo4j-community.json"))
args = ap.parse_args()

DS = {"type": "prometheus", "uid": "${datasource}"}
S = 'job="$job",instance=~"$instance"'


def m(name, extra=""):
    """A metric limited to the selected job and instances."""
    return name + "{" + S + ("," + extra if extra else "") + "}"


panels = []


def nid():
    return len(panels) + 1


def tgt(expr, legend="", ref="A", instant=False):
    t = {"datasource": DS, "expr": expr, "refId": ref, "legendFormat": legend}
    if instant:
        t.update({"instant": True, "range": False, "format": "table"})
    return t


def now(targets):
    """Tiles show the current value: a range query would also list nodes that ran only earlier in the time range,
    for example standbys during their nightly load."""
    return [{**t, "instant": True, "range": False} for t in targets]


def row(title, y):
    panels.append({"type": "row", "title": title, "id": nid(), "collapsed": False, "gridPos": {"h": 1, "w": 24, "x": 0, "y": y}, "panels": []})


def vmap(*pairs):
    return [{"type": "value", "options": {str(v): {"text": t, "color": c, "index": i} for i, (v, t, c) in enumerate(pairs)}}]


def steps(*pairs):
    return {"mode": "absolute", "steps": [{"color": c, "value": v} for v, c in pairs]}


def stat(title, targets, x, y, w=3, h=4, unit="none", mappings=None, th=None, text="auto", color="background", desc="", decimals=None):
    d = {"unit": unit, "mappings": mappings or [], "thresholds": th or steps((None, "green"))}
    if decimals is not None:
        d["decimals"] = decimals
    panels.append({"type": "stat", "title": title, "id": nid(), "datasource": DS, "description": desc,
                   "gridPos": {"h": h, "w": w, "x": x, "y": y}, "targets": now(targets),
                   "options": {"colorMode": color, "graphMode": "none", "textMode": text, "justifyMode": "center",
                               "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False}},
                   "fieldConfig": {"defaults": d, "overrides": []}})


def ts(title, targets, x, y, w=8, h=8, unit="short", desc="", stack=False, overrides=None, minv=None):
    custom = {"lineWidth": 2, "fillOpacity": 30, "gradientMode": "opacity", "showPoints": "never", "spanNulls": True}
    if stack:
        custom["stacking"] = {"mode": "normal", "group": "A"}
    d = {"unit": unit, "custom": custom}
    if minv is not None:
        d["min"] = minv
    panels.append({"type": "timeseries", "title": title, "id": nid(), "datasource": DS, "description": desc,
                   "gridPos": {"h": h, "w": w, "x": x, "y": y}, "targets": targets,
                   "options": {"legend": {"displayMode": "list", "placement": "bottom", "showLegend": True},
                               "tooltip": {"mode": "multi", "sort": "desc"}},
                   "fieldConfig": {"defaults": d, "overrides": overrides or []}})


def bars(title, targets, x, y, w=6, h=8, desc=""):
    panels.append({"type": "bargauge", "title": title, "id": nid(), "datasource": DS, "description": desc,
                   "gridPos": {"h": h, "w": w, "x": x, "y": y}, "targets": now(targets),
                   "options": {"orientation": "horizontal", "displayMode": "gradient", "showUnfilled": True, "minVizHeight": 10,
                               "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False}, "namePlacement": "left"},
                   "fieldConfig": {"defaults": {"unit": "short", "min": 0, "thresholds": steps((None, "blue"))}, "overrides": []}})


UPDOWN = vmap((1, "UP", "green"), (0, "DOWN", "red"))


DAY = 86400
y = 0


def section(title):
    global y
    row(title, y)
    y += 1


# ---------------------------------------------------------------- status
section("Status")
none = 'label_replace(vector(0), "instance", "none", "", "")'   # red "none" when no node runs Neo4j
stat("Active node", [tgt(m("neo4j_ce_service_active") + " == 1 or on() " + none, "{{instance}}")], 0, y, w=4, text="name",
     th=steps((None, "red"), (1, "green")), desc="Where the neo4j service runs; the others are cold standbys")
stat("Nodes running Neo4j", [tgt("sum(" + m("neo4j_ce_service_active") + ")")], 4, y, w=4,
     th=steps((None, "red"), (1, "green"), (2, "red")),
     desc="Must be 1. 2 = two active nodes (a standby load also shows 2 while it runs)")
stat("Answers queries", [tgt("max(" + m("neo4j_ce_up") + ")")], 8, y, mappings=UPDOWN)
stat("Query latency", [tgt("max(" + m("neo4j_ce_query_seconds") + ")")], 11, y, unit="s", decimals=3,
     th=steps((None, "green"), (0.2, "orange"), (1, "red")), desc="RETURN 1 over the local Query API")
stat("Active transactions", [tgt("sum(" + m("neo4j_ce_transactions_active") + ")")], 14, y, th=steps((None, "green"), (20, "orange")))
heap = 'max(' + m("neo4j_ce_jvm_heap_bytes", 'area="used"') + ' / ignoring(area) ' + m("neo4j_ce_jvm_heap_bytes", 'area="max"') + ')'
stat("Heap used", [tgt(heap)], 17, y, unit="percentunit", decimals=0, th=steps((None, "green"), (0.75, "orange"), (0.9, "red")))
stat("Collector age", [tgt("max(time() - " + m("neo4j_ce_collector_last_run_timestamp_seconds") + ")")], 20, y, w=4, unit="s",
     th=steps((None, "green"), (120, "orange"), (300, "red")), desc="Oldest last run of neo4j-metrics among the selected nodes")
y += 4

# ---------------------------------------------------------------- graph data
section("Graph data")
ts("Nodes and relationships", [tgt("max(" + m("neo4j_ce_nodes") + ")", "nodes", "A"),
                               tgt("max(" + m("neo4j_ce_relationships") + ")", "relationships", "B")], 0, y, w=12, minv=0)
bars("Nodes per label", [tgt("max by (label) (" + m("neo4j_ce_label_nodes") + ")", "{{label}}")], 12, y)
bars("Relationships per type", [tgt("max by (type) (" + m("neo4j_ce_reltype_relationships") + ")", "{{type}}")], 18, y)
y += 8
stat("Indexes / not online / constraints", [tgt("sum(max by (type, state) (" + m("neo4j_ce_indexes") + "))", "indexes", "A"),
     tgt('sum(max by (type, state) (' + m("neo4j_ce_indexes", 'state!="ONLINE"') + ')) or vector(0)', "not online", "B"),
     tgt("max(" + m("neo4j_ce_constraints") + ")", "constraints", "C")], 0, y, w=8, text="value_and_name", color="value")
stat("Databases online", [tgt("max by (database) (" + m("neo4j_ce_database_online") + ")", "{{database}}")], 8, y, w=8,
     mappings=vmap((1, "online", "green"), (0, "OFFLINE", "red")), text="value_and_name")
stat("Version", [tgt(m("neo4j_ce_version_info") + " == 1", "{{version}} {{edition}}")], 16, y, w=8, text="name", color="none")
y += 4

# ---------------------------------------------------------------- traffic (optional)
p = 'proxy="$haproxy"'
section("Traffic (HAProxy)")
stat("Backends up", [tgt(f'sum(haproxy_server_status{{{p},state="UP"}})')], 0, y, w=4, th=steps((None, "red"), (1, "green"), (2, "orange")),
     desc="Must be 1: only the active node passes the health check")
stat("Backends", [tgt(f'max by (server) (haproxy_server_status{{{p},state="UP"}})', "{{server}}")], 4, y, w=16, text="value_and_name",
     mappings=vmap((1, "UP", "green"), (0, "stopped", "blue")), desc="A cold standby is stopped, except during its nightly load")
stat("Client sessions", [tgt(f"sum(haproxy_frontend_current_sessions{{{p}}})")], 20, y, w=4, th=steps((None, "blue")))
y += 4
ts("Sessions", [tgt(f"sum(haproxy_frontend_current_sessions{{{p}}})", "listener", "A"),
                tgt(f"max by (server) (haproxy_server_current_sessions{{{p}}})", "{{server}}", "B")], 0, y, minv=0)
ts("New connections / s", [tgt(f"sum(rate(haproxy_frontend_connections_total{{{p}}}[5m]))", "connections/s")], 8, y, unit="cps", minv=0)
ts("Bytes / s", [tgt(f"sum(rate(haproxy_frontend_bytes_in_total{{{p}}}[5m]))", "from clients", "A"),
                 tgt(f"sum(rate(haproxy_frontend_bytes_out_total{{{p}}}[5m]))", "to clients", "B")], 16, y, unit="Bps", minv=0)
y += 8
panels.append({"type": "state-timeline", "title": "Server state", "id": nid(), "datasource": DS,
               "gridPos": {"h": 8, "w": 8, "x": 0, "y": y},
               "targets": [tgt(f'max by (server) (haproxy_server_status{{{p},state="UP"}})', "{{server}}")],
               "options": {"showValue": "never", "mergeValues": True, "rowHeight": 0.8, "legend": {"showLegend": False}},
               "fieldConfig": {"defaults": {"mappings": vmap((1, "UP", "green"), (0, "down / stopped", "#6e6e6e")),
                                            "thresholds": steps((None, "#6e6e6e"), (1, "green")), "color": {"mode": "thresholds"}}, "overrides": []}})
ts("Health check time per server", [tgt(f"max by (server) (haproxy_server_check_duration_seconds{{{p}}})", "{{server}}")],
   8, y, unit="s", minv=0)
ts("Errors (5 min)", [tgt(f"sum by (server) (increase(haproxy_server_check_failures_total{{{p}}}[5m]))", "check failures {{server}}", "A"),
                      tgt(f"sum by (server) (increase(haproxy_server_connection_errors_total{{{p}}}[5m]))", "connection errors {{server}}", "B"),
                      tgt(f"sum(increase(haproxy_frontend_denied_connections_total{{{p}}}[5m]))", "denied", "C")],
   16, y, minv=0, desc="Check failures of stopped standbys are normal")
y += 8

# ---------------------------------------------------------------- JVM + process
section("JVM and process (active node)")
ts("JVM heap", [tgt("max by (area) (" + m("neo4j_ce_jvm_heap_bytes") + ")", "{{area}}")], 0, y, unit="bytes", minv=0,
   desc="The page cache is outside the heap")
ts("Process memory (cgroup)", [tgt("max by (instance) (" + m("neo4j_ce_process_memory_bytes") + ")", "{{instance}}", "A"),
                               tgt("max(" + m("neo4j_ce_jvm_nonheap_used_bytes") + ")", "JVM non-heap", "B")], 8, y, unit="bytes", minv=0)
ts("CPU (cores)", [tgt("sum by (instance) (rate(" + m("neo4j_ce_process_cpu_seconds_total") + "[5m]))", "{{instance}}")], 16, y, minv=0)
y += 8
ts("GC time (share of wall time)", [tgt("sum by (gc) (rate(" + m("neo4j_ce_jvm_gc_seconds_total") + "[5m]))", "{{gc}}")], 0, y, unit="percentunit", minv=0)
ts("GC collections / s", [tgt("sum by (gc) (rate(" + m("neo4j_ce_jvm_gc_collections_total") + "[5m]))", "{{gc}}")], 8, y, minv=0)
ts("JVM threads", [tgt("max(" + m("neo4j_ce_jvm_threads") + ")", "threads")], 16, y, minv=0)
y += 8

# ---------------------------------------------------------------- storage
section("Storage and host")
ts("Disk used per database", [tgt("max by (instance, database, part) (" + m("neo4j_ce_store_bytes") + ")", "{{instance}} {{database}} {{part}}")],
   0, y, w=12, unit="bytes", minv=0, desc="Store and transaction logs (logs are preallocated in large files)")
ts("Free disk (data mount)", [tgt(m("node_filesystem_avail_bytes", 'mountpoint="$data_mount"'), "{{instance}}")], 12, y, w=6, unit="bytes", minv=0)
ts("Free memory (host)", [tgt(m("node_memory_MemAvailable_bytes"), "{{instance}}")], 18, y, w=6, unit="bytes", minv=0)
y += 8

# ---------------------------------------------------------------- replication
section("Replication: online export on the active node, load on the cold standbys")
stat("Last online export", [tgt("time() - max(" + m("neo4j_ce_backup_last_success_timestamp_seconds") + ")")], 0, y, w=4, unit="s",
     th=steps((None, "green"), (26 * 3600, "orange"), (2 * DAY, "red")), desc="Neo4j keeps running during the export")
stat("Last export holds", [tgt("max(" + m("neo4j_ce_backup_nodes") + ")", "nodes", "A"),
                           tgt("max(" + m("neo4j_ce_backup_relationships") + ")", "relationships", "B")], 4, y, w=5, text="value_and_name", color="value")
stat("Export size (gzip)", [tgt("max(" + m("neo4j_ce_backup_bytes") + ")")], 9, y, w=3, unit="bytes", color="value")
stat("Export tries", [tgt("max(" + m("neo4j_ce_backup_tries") + ")")], 12, y, w=3, th=steps((None, "green"), (2, "orange"), (3, "red")),
     desc="1 = nobody wrote during the export; more = it was repeated because the counts changed")
stat("Pushes to standbys", [tgt("min by (target) (" + m("neo4j_ce_backup_push_ok") + ")", "{{target}}")], 15, y, w=9, text="value_and_name",
     mappings=vmap((1, "OK", "green"), (0, "FAILED", "red")))
y += 4
stat("Time since each standby was loaded", [tgt("time() - " + m("neo4j_ce_standby_loaded_timestamp_seconds"), "{{instance}}")], 0, y, w=24,
     unit="s", text="value_and_name", th=steps((None, "green"), (30 * 3600, "orange"), (2 * DAY, "red")),
     desc="Loaded into a fresh store, counts checked, then stopped")
y += 4
ts("Live vs export vs standbys (nodes)", [tgt("max(" + m("neo4j_ce_nodes") + ")", "live", "A"),
                                          tgt("max(" + m("neo4j_ce_backup_nodes") + ")", "last export", "B"),
                                          tgt("min(" + m("neo4j_ce_standby_nodes") + ")", "oldest standby", "C")], 0, y, w=12, minv=0)
ts("Export size and run time", [tgt("max(" + m("neo4j_ce_backup_bytes") + ")", "size", "A"),
                                tgt("max(" + m("neo4j_ce_backup_duration_seconds") + ")", "run time", "B")], 12, y, w=12, unit="bytes", minv=0,
   overrides=[{"matcher": {"id": "byName", "options": "run time"}, "properties": [{"id": "unit", "value": "s"}, {"id": "custom.axisPlacement", "value": "right"}]}])
y += 8

# ---------------------------------------------------------------- TLS probe (optional)
i = 'instance="$tls_probe"'
section("TLS probe (blackbox_exporter)")
ts("Probe time", [tgt(f"probe_duration_seconds{{{i}}}", "probe")], 0, y, w=16, unit="s", minv=0)
stat("Probe", [tgt(f"probe_success{{{i}}}")], 16, y, w=4, h=8, mappings=UPDOWN)
stat("Certificate days left", [tgt(f"(probe_ssl_earliest_cert_expiry{{{i}}} - time()) / 86400")], 20, y, w=4, h=8, unit="d", decimals=0,
     th=steps((None, "red"), (7, "orange"), (20, "green")))


def var(name, label, query, **kw):
    v = {"name": name, "label": label, "type": "query", "datasource": DS, "query": query, "definition": query, "refresh": 2,
         "sort": 1, "hide": 0}
    v.update(kw)
    return v


templating = [
    {"name": "datasource", "label": "Datasource", "type": "datasource", "query": "prometheus", "hide": 0, "current": {}},
    var("job", "Job", "label_values(neo4j_ce_up, job)"),
    var("instance", "Instance", 'label_values(neo4j_ce_up{job="$job"}, instance)', multi=True, includeAll=True,
        current={"text": "All", "value": "$__all"}),
    {"name": "data_mount", "label": "Data mount point", "type": "textbox", "query": args.data_mount, "hide": 0,
     "current": {"text": args.data_mount, "value": args.data_mount}},
    {"name": "haproxy", "label": "HAProxy proxy", "type": "textbox", "query": args.haproxy, "hide": 0,
     "current": {"text": args.haproxy, "value": args.haproxy}},
    var("tls_probe", "TLS probe", "label_values(probe_ssl_earliest_cert_expiry, instance)", regex="/:7687$/",
        current={"text": args.tls_probe, "value": args.tls_probe} if args.tls_probe else {}),
]
d = {"uid": "neo4j-community", "title": "Neo4j (Community)", "tags": ["Axiumine", "neo4j"], "editable": True,
     "description": "Neo4j Community: one active node and cold standbys. Metrics from neo4j-metrics and the replication "
                    "scripts through node_exporter. https://github.com/Axiumine/grafana-neo4j-community",
     "timezone": "browser", "refresh": "30s", "time": {"from": "now-6h", "to": "now"}, "schemaVersion": 41, "version": 1,
     "templating": {"list": templating}, "annotations": {"list": []}, "panels": panels}
with open(args.output, "w") as f:
    json.dump(d, f, indent=1)
    f.write("\n")
print(f"{os.path.normpath(args.output)}: {len(panels)} panels")
