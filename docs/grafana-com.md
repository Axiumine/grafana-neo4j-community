# Neo4j (Community)

Monitoring for Neo4j **Community** edition, which has no metrics endpoint (the `neo4j_*` metrics need Enterprise).
The dashboard reads `neo4j_ce_*` series written by a small collector for node_exporter, so **it needs that collector**:
it does not work with Neo4j's own metrics.

Collector, replication scripts and Ansible playbooks: [github.com/Axiumine/grafana-neo4j-community](https://github.com/Axiumine/grafana-neo4j-community)

## Panels

* **Status**: active node, nodes running Neo4j (two means two active nodes), query latency, transactions, heap.
* **Graph data**: nodes and relationships over time, per label and per type, indexes, constraints, databases online.
* **JVM and process**: heap, process memory, CPU, garbage collection, threads.
* **Storage and host**: store and transaction log size, free disk and memory.
* **Replication**: last online export, pushes to the cold standbys, age of each standby's last load.
* **Traffic (HAProxy)**, optional: backends up, sessions, connections, bytes, server state, health checks, errors.
* **TLS probe**, optional: blackbox_exporter probe time, result and certificate days left.

## Setup

1. Make Neo4j's HTTP connector listen locally: `server.http.listen_address=127.0.0.1:7474`.
2. Put the admin password in `/root/secrets/neo4j-admin.pass` (mode 600).
3. Install `collector/neo4j-metrics` in `/usr/local/sbin` and its two units, then
   `systemctl enable --now neo4j-metrics.timer`.
4. Run node_exporter with the textfile collector reading `/var/lib/node_exporter/textfile`.

Pick your Prometheus data source, the node_exporter job, the instances and the data mount point.
If HAProxy is in front of Neo4j, set **HAProxy proxy** to its proxy name; a blackbox_exporter probe on port 7687
shows up in **TLS probe**. Without them, those two rows show no data.

The replication panels stay empty without the replication scripts.

Tested with Neo4j Community 2026.10.2 on Debian 13.
