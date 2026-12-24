<p align="center">
  <img src="docs/images/logo.svg" alt="Neo4j Community monitoring and replication logo" width="160" height="160">
</p>

# Neo4j Community: monitoring and cold-standby replication

[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](LICENSE)

Neo4j **Community** has no metrics endpoint (the `neo4j_*` metrics need Enterprise), no online backup and no
clustering. This repo gives you what you can have anyway:

* a **collector** that asks Neo4j over its local Query API and writes `neo4j_ce_*` series for node_exporter,
* a **Grafana dashboard** built from them,
* **replication to cold standbys** by online APOC export (no downtime), loaded and checked every night,
* a one-command **manual failover**,
* **Ansible** playbooks that install all of it.

```
            02:15 UTC                                   03:45 UTC
  active ── online APOC export ── rsync (write-only) ──> standby 1..n: load into a fresh store,
  (neo4j running)                                        check counts, stop again
```

Tested with Neo4j Community 2026.10.2 on Debian 13, five nodes.

## What you get, and what you do not

* A standby holds the data of the **last nightly export**. Failing over loses what was written since (up to 24 h).
* **Users and passwords are not replicated** (they live in the `system` database, which the export does not include):
  create them on every node. The playbook gives all nodes the same `neo4j` admin password.
* Bolt is **not encrypted**. Keep it on a private network or put a TLS proxy in front.
* The export is logical (APOC, `cypher-shell` format). It suits small and medium graphs, not very large ones.

## Contents

| Path | What it is |
|---|---|
| `collector/` | `neo4j-metrics` and its systemd service and timer (every 30 s) |
| `replication/` | `neo4j-export`, `neo4j-standby-load`, `neo4j-promote`, units, `neo4j-repl.conf.example` |
| `dashboards/neo4j-community.json` | the Grafana dashboard, ready to import or provision |
| `tools/make-dashboard.py` | generates it |
| `tools/verify-queries.py` | runs every panel query against your Prometheus |
| `ansible/` | `neo4j.yml`, `neo4j-metrics.yml`, `inventory.example.ini` |
| `examples/prometheus.yml` | the scrape job |

## Install with Ansible

```sh
cp ansible/inventory.example.ini inventory.ini    # your hosts, each with neo4j_ip
ansible-playbook -i inventory.ini ansible/neo4j.yml
ansible-playbook -i inventory.ini ansible/neo4j-metrics.yml
```

Debian, root over `become`. The first run makes the first node of the group active (`-e first_active=node2` to choose);
later runs never change the roles. Useful variables of `neo4j.yml`: `base`, `data_dir`, `import_dir`, `ssh_port`,
`sync_network`, `heap`, `pagecache`, `neo4j_version`. If you move `data_dir`, pass the same to `neo4j-metrics.yml`.

The Neo4j apt repository key pinned in `neo4j.yml` **expires on 2026-12-31**: update `key_fpr` then.

## Monitoring only

Already running Neo4j Community and only want the dashboard?

1. Neo4j's HTTP connector must listen locally (`server.http.listen_address=127.0.0.1:7474`).
2. Put the admin password in `/root/secrets/neo4j-admin.pass` (mode 600), or set `NEO4J_PASSWORD_FILE`.
3. Install `collector/neo4j-metrics` in `/usr/local/sbin`, the two units in `/etc/systemd/system`, then
   `systemctl enable --now neo4j-metrics.timer`. Set `NEO4J_DATA` in the unit if your data folder is elsewhere.
4. Run node_exporter with `--collector.textfile --collector.textfile.directory=/var/lib/node_exporter/textfile`
   (with `--collector.disable-defaults`, the dashboard also needs `filesystem` and `meminfo`).

The replication panels stay empty without the replication scripts.

## Dashboard

Import `dashboards/neo4j-community.json`, or provision it from a file. Variables: **Datasource**, **Job** (your
node_exporter job), **Instance** (one or all nodes), **Data mount point** (for the free-disk panel),
**HAProxy proxy** (name of the proxy in front of Neo4j, default `neo4j`) and **TLS probe** (a blackbox_exporter
instance on port 7687).

The *Traffic (HAProxy)* and *TLS probe* rows are optional: without HAProxy or a blackbox probe they show no data.

Check it against your Prometheus (empty panels are listed by name):

```sh
tools/verify-queries.py --prom http://prometheus:9090 --job node_exporter --data-mount /
```

On an empty database, *Nodes per label* and *Relationships per type* are empty. The HTTP and Bolt connections panel
counts the collector's own connection too.

## Replication

Settings are in `/etc/neo4j-repl.conf` (see the example). Every node has the same scripts and timers; the **role is
whether the `neo4j` service is enabled**.

| Timer | When | Active node | Standby |
|---|---|---|---|
| `neo4j-export` | 02:15 UTC | export, check counts, push to all others | does nothing |
| `neo4j-standby-load` | 03:45 UTC | does nothing | fresh store, import, check counts, stop |

While a standby loads, a temporary nftables rule lets only the node itself reach Bolt, so no client meets a half
loaded database. The export keeps 14 copies on the active node, standbys keep 3. If another node also serves Neo4j,
the export refuses to run.

### Failover

```sh
# on the standby that takes over (the old active node is down)
neo4j-promote
```

Point your clients at it. **Before the old node serves again**, run there `systemctl disable --now neo4j`; it then
becomes a standby and is reloaded that night. Writes made on the old node after its last export are only on its disk:
export them first if you need them.

### Restore by hand

Into an empty database:

```sh
zcat <base>/backup/<time>/neo4j.cypher.gz > /var/tmp/restore.cypher
cypher-shell -a bolt://<node>:7687 -u neo4j -d neo4j -f /var/tmp/restore.cypher
```

## Metrics

| Series | From |
|---|---|
| `neo4j_ce_up`, `_service_active`, `_query_seconds`, `_version_info`, `_database_online` | collector |
| `neo4j_ce_nodes`, `_relationships`, `_label_nodes`, `_reltype_relationships`, `_indexes`, `_constraints` | collector |
| `neo4j_ce_transactions_active`, `_connections` | collector |
| `neo4j_ce_jvm_*`, `neo4j_ce_process_*`, `neo4j_ce_store_bytes` | collector |
| `neo4j_ce_collector_seconds`, `_collector_last_run_timestamp_seconds`, `_collector_errors` | collector |
| `neo4j_ce_backup_*` | `neo4j-export` (active node) |
| `neo4j_ce_standby_*` | `neo4j-standby-load` (standbys) |

## License

GPL-3.0-or-later.
