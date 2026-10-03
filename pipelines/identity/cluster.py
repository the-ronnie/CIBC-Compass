"""L1-08 — Match pass 3: cluster pass-1 exact links + pass-2 auto-links into golden IDs, with validation.

Connected components of all accepted links are checked so that every pair of identity records in
a cluster is compatible (pair_compatible below) and no cluster exceeds MAX_NODES. Components that
fail are re-built with a constrained union-find: links are added strongest first (exact keys, then
Splink probability) and two groups merge only if every cross pair is compatible and the result
stays under the cap — so a weak record ('SMITH J', no DOB) can never chain a mother and daughter
into one customer. Pairs kept apart, joint account holders and co-borrowers, and Splink's 'related'
pairs become gold.identity_relationships: linked, never merged.

Writes gold.identity_links v1 (same columns as v0) and gold.identity_relationships.
"""

from __future__ import annotations

import json
import time

import duckdb

from pipelines.identity import records

MAX_NODES = 12
MANUAL = 2.0  # edge strength of a human-accepted link

COMPAT_MACROS = """
CREATE OR REPLACE TEMP MACRO dob_compatible(d1, d2) AS
    d1 IS NULL OR d2 IS NULL OR d1 = d2
    OR (day(d1::DATE) = month(d2::DATE) AND month(d1::DATE) = day(d2::DATE) AND year(d1::DATE) = year(d2::DATE))
    OR levenshtein(d1::DATE::VARCHAR, d2::DATE::VARCHAR) = 1
    OR abs(date_diff('day', d1::DATE, d2::DATE)) <= 3;
CREATE OR REPLACE TEMP MACRO given_compatible(g1, i1, k1, g2, i2, k2) AS CASE
    WHEN g1 IS NULL OR g2 IS NULL THEN i1 IS NULL OR i2 IS NULL OR i1 = i2
    ELSE g1 = g2
         OR split_part(g1, ' ', 1) = split_part(g2, ' ', 1)          -- MARY ~ MARY GRACE
         OR coalesce(list_has_any(k1, k2), false)                      -- BILL ~ WILLIAM
         OR jaro_winkler_similarity(g1, g2) >= 0.92 END;
CREATE OR REPLACE TEMP MACRO pair_compatible(d1, g1, i1, k1, d2, g2, i2, k2) AS
    dob_compatible(d1, d2) AND given_compatible(g1, i1, k1, g2, i2, k2);
"""


class _Groups:
    """Union-find that refuses merges creating an incompatible pair or an oversized group."""

    def __init__(self, nodes, incompatible: set[frozenset], max_nodes: int):
        self.parent = {n: n for n in nodes}
        self.members = {n: {n} for n in nodes}
        self.bad = incompatible
        self.max_nodes = max_nodes

    def find(self, n):
        while self.parent[n] != n:
            self.parent[n] = self.parent[self.parent[n]]
            n = self.parent[n]
        return n

    def try_union(self, a, b, force: bool = False) -> bool:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return True
        A, B = self.members[ra], self.members[rb]
        if not force and len(A) + len(B) > self.max_nodes:
            return False
        if not force and any(frozenset((x, y)) in self.bad for x in A for y in B):
            return False
        self.parent[rb] = ra
        A |= B
        del self.members[rb]
        return True


def split_component(nodes, edges, incompatible, max_nodes=MAX_NODES) -> dict:
    """edges: [(a, b, strength)] -> {node: label}; label = min node of its final group."""
    g = _Groups(nodes, incompatible, max_nodes)
    # A person's accepted review decision (strength MANUAL) is applied first and overrides the automatic
    # compatibility rules; their rejections stay in `incompatible` and are never overridden by a model.
    for a, b, strength in sorted(edges, key=lambda e: (-e[2], e[0], e[1])):
        g.try_union(a, b, force=strength >= MANUAL)
    out = {}
    for root, members in g.members.items():
        label = min(members)
        for n in members:
            out[n] = label
    return out


def run(con: duckdb.DuckDBPyConnection) -> dict:
    t0 = time.time()
    con.execute(COMPAT_MACROS)
    records.build(con, db=con.execute("SELECT current_database()").fetchone()[0])

    # Nodes from pass 1 (every key in every system); links from pass 1 (exact) and pass 2 (auto_link).
    con.execute("""CREATE OR REPLACE TEMP TABLE id_nodes AS
                   SELECT source_system || ':' || source_key AS node, source_system, source_key,
                          (evidence->>'in_crm_extract')::BOOLEAN AS in_crm_extract
                   FROM gold.identity_links""")
    con.execute("""CREATE OR REPLACE TEMP TABLE all_edges AS
                   SELECT node_a AS a, node_b AS b, 1.0 AS strength, 'exact' AS method, via || ':' || rule AS how
                   FROM gold.identity_edges_pass1 WHERE accepted
                   UNION ALL
                   SELECT unique_id_l, unique_id_r, match_probability, 'probabilistic', 'splink:' || band
                   FROM gold.identity_candidates_pass2 WHERE band = 'auto_link'""")
    # Human review decisions (L1-09): accepted pairs are links applied first; rejected pairs may never share a customer.
    from pipelines.identity.review import decided_pairs
    accepted, rejected = decided_pairs(con)
    if accepted:
        con.executemany(f"INSERT INTO all_edges VALUES (?, ?, {MANUAL}, 'manual', 'manual:review_accepted')",
                        [list(p) for p in accepted])
    con.execute("CREATE OR REPLACE TEMP TABLE rejected_pairs (x VARCHAR, y VARCHAR)")
    if rejected:
        con.executemany("INSERT INTO rejected_pairs VALUES (least(?, ?), greatest(?, ?))",
                        [[a, b, a, b] for a, b in rejected])
    con.execute("CREATE OR REPLACE TEMP TABLE und AS SELECT a AS x, b AS y FROM all_edges UNION SELECT b, a FROM all_edges")
    con.execute("CREATE OR REPLACE TEMP TABLE lbl AS SELECT node, node AS label FROM id_nodes")
    iterations = _propagate(con)

    # Incompatible pairs inside each component, and oversized components.
    con.execute("""CREATE OR REPLACE TEMP TABLE bad_pairs AS
                   SELECT a.label, a.unique_id AS x, b.unique_id AS y
                   FROM (SELECT l.label, r.* FROM lbl l JOIN id_records r ON r.unique_id = l.node) a
                   JOIN (SELECT l.label, r.* FROM lbl l JOIN id_records r ON r.unique_id = l.node) b
                     ON a.label = b.label AND a.unique_id < b.unique_id
                   WHERE NOT pair_compatible(a.dob, a.given_name, a.given_initial, a.given_groups,
                                             b.dob, b.given_name, b.given_initial, b.given_groups)
                   UNION
                   SELECT la.label, rp.x, rp.y FROM rejected_pairs rp
                   JOIN lbl la ON la.node = rp.x JOIN lbl lb ON lb.node = rp.y WHERE la.label = lb.label""")
    con.execute(f"""CREATE OR REPLACE TEMP TABLE invalid AS
                    SELECT label FROM bad_pairs
                    UNION SELECT label FROM lbl GROUP BY label HAVING count(*) > {MAX_NODES}""")
    n_invalid = con.execute("SELECT count(*) FROM invalid").fetchone()[0]

    nodes = con.execute("SELECT label, node FROM lbl WHERE label IN (SELECT label FROM invalid)").fetchall()
    edges = con.execute("""SELECT l.label, e.a, e.b, e.strength FROM all_edges e JOIN lbl l ON l.node = e.a
                           WHERE l.label IN (SELECT label FROM invalid)""").fetchall()
    bad = con.execute("SELECT label, x, y FROM bad_pairs").fetchall()
    by_comp: dict = {}
    for label, n in nodes:
        by_comp.setdefault(label, {"nodes": [], "edges": [], "bad": set()})["nodes"].append(n)
    for label, a, b, s in edges:
        by_comp[label]["edges"].append((a, b, s))
    for label, x, y in bad:
        by_comp[label]["bad"].add(frozenset((x, y)))
    relabel = []
    for comp in by_comp.values():
        relabel.extend(split_component(comp["nodes"], comp["edges"], comp["bad"]).items())
    con.execute("CREATE OR REPLACE TEMP TABLE relabel (node VARCHAR, label VARCHAR)")
    if relabel:
        con.executemany("INSERT INTO relabel VALUES (?, ?)", relabel)
    con.execute("""CREATE OR REPLACE TEMP TABLE final AS
                   SELECT l.node, coalesce(r.label, l.label) AS label, r.node IS NOT NULL AS from_split
                   FROM lbl l LEFT JOIN relabel r USING (node)""")

    _publish(con)
    m = _metrics(con)
    m.update(cc_iterations=iterations, components_failing_validation=n_invalid, seconds=round(time.time() - t0, 1))
    con.execute("CREATE OR REPLACE TABLE ops.identity_metrics_pass3 AS SELECT ? AS metrics_json, now() AS run_ts", [json.dumps(m)])
    return m


def _propagate(con) -> int:
    for i in range(1, 100):
        con.execute("""CREATE OR REPLACE TEMP TABLE lbl2 AS
                       SELECT l.node, least(l.label, coalesce(min(n.label), l.label)) AS label
                       FROM lbl l LEFT JOIN und u ON u.x = l.node LEFT JOIN lbl n ON n.node = u.y
                       GROUP BY l.node, l.label""")
        changed = con.execute("SELECT count(*) FROM lbl2 JOIN lbl USING (node) WHERE lbl2.label <> lbl.label").fetchone()[0]
        con.execute("CREATE OR REPLACE TEMP TABLE lbl AS SELECT * FROM lbl2")
        if not changed:
            return i
    raise RuntimeError("connected components did not converge")


def _publish(con) -> None:
    con.execute("""CREATE OR REPLACE TEMP TABLE kept_edges AS
                   SELECT e.* FROM all_edges e JOIN final fa ON fa.node = e.a JOIN final fb ON fb.node = e.b
                   WHERE fa.label = fb.label""")
    con.execute(
        """CREATE OR REPLACE TABLE gold.identity_links AS
           WITH inc AS (
               SELECT node, method, strength, how FROM (
                   SELECT a AS node, method, strength, how FROM kept_edges UNION ALL
                   SELECT b, method, strength, how FROM kept_edges)),
           per_node AS (
               SELECT node, bool_or(method = 'manual') AS any_manual, bool_or(method = 'exact') AS any_exact,
                      max(strength) FILTER (WHERE method = 'probabilistic') AS best,
                      list(DISTINCT how ORDER BY how) AS how FROM inc GROUP BY 1),
           sizes AS (SELECT label, count(*) AS n FROM final GROUP BY 1)
           SELECT n.source_system, n.source_key,
                  'G' || upper(left(md5(f.label), 11)) AS golden_id,
                  CASE WHEN s.n = 1 THEN 'unlinked' WHEN p.any_manual THEN 'manual' WHEN p.any_exact THEN 'exact'
                       ELSE 'probabilistic' END AS match_method,
                  CASE WHEN s.n = 1 THEN NULL WHEN p.any_manual OR p.any_exact THEN 1.0 ELSE p.best END AS match_probability,
                  to_json({'linked_by': coalesce(p.how, []), 'in_crm_extract': n.in_crm_extract,
                           'split_by_validation': f.from_split}) AS evidence,
                  s.n AS cluster_nodes,
                  'pass3_clustered' AS link_pass,
                  now() AS linked_at
           FROM id_nodes n JOIN final f USING (node) JOIN sizes s USING (label) LEFT JOIN per_node p USING (node)"""
    )
    con.execute("""CREATE OR REPLACE VIEW gold.crm_golden_id AS
                   SELECT source_key AS crm_customer_id, golden_id FROM gold.identity_links WHERE source_system = 'crm'""")
    # Linked, not merged.
    con.execute(
        """CREATE OR REPLACE TABLE gold.identity_relationships AS
           WITH g AS (SELECT source_system || ':' || source_key AS node, golden_id FROM gold.identity_links),
           rel AS (
               SELECT 'core_banking:' || d.std_source_customer_key AS a, 'core_banking:' || d.joint_holder_ref AS b,
                      'joint_account_holder' AS relationship, 'deposit ' || d.deposit_account_id AS evidence
               FROM curated.deposit_accounts d WHERE d.joint_holder_ref IS NOT NULL
               UNION ALL
               SELECT 'lending:' || l.std_source_customer_key, 'lending:' || l.co_borrower_ref,
                      'co_borrower', 'loan ' || l.loan_id
               FROM curated.loan_accounts l WHERE l.co_borrower_ref IS NOT NULL
               UNION ALL
               SELECT unique_id_l, unique_id_r, 'probable_household_or_relative',
                      'splink related p=' || round(match_probability, 3)
               FROM gold.identity_candidates_pass2 WHERE band = 'related'
               UNION ALL
               SELECT e.a, e.b, 'kept_apart_by_validation', e.how FROM all_edges e
               JOIN final fa ON fa.node = e.a JOIN final fb ON fb.node = e.b WHERE fa.label <> fb.label)
           -- Most joint holders / co-borrowers are not customers anywhere themselves (only 1,492 of
           -- 140,521 joint-holder CIFs exist as a customer), so the other party is kept by its key and
           -- golden_id_b is NULL when it has none.
           SELECT ga.golden_id AS golden_id_a, gb.golden_id AS golden_id_b,
                  split_part(rel.b, ':', 1) AS related_source_system,
                  substr(rel.b, strpos(rel.b, ':') + 1) AS related_source_key,
                  relationship, min(evidence) AS evidence, count(*) AS evidence_count
           FROM rel JOIN g ga ON ga.node = rel.a LEFT JOIN g gb ON gb.node = rel.b
           WHERE gb.golden_id IS DISTINCT FROM ga.golden_id
           GROUP BY 1, 2, 3, 4, 5"""
    )


def _metrics(con) -> dict:
    m: dict = {}
    m["golden_ids"] = con.execute("SELECT count(DISTINCT golden_id) FROM gold.identity_links").fetchone()[0]
    m["cluster_size_hist"] = dict(con.execute(
        "SELECT cluster_nodes, count(DISTINCT golden_id) FROM gold.identity_links GROUP BY 1 ORDER BY 1").fetchall())
    m["nodes_by_method"] = dict(con.execute(
        "SELECT match_method, count(*) FROM gold.identity_links GROUP BY 1 ORDER BY 1").fetchall())
    m["linked_pct_by_system"] = {s: round(p, 2) for s, p in con.execute(
        "SELECT source_system, 100.0 * avg((match_method <> 'unlinked')::INT) FROM gold.identity_links GROUP BY 1 ORDER BY 1").fetchall()}
    m["crm_records_per_golden"] = dict(con.execute(
        """SELECT k, count(*) FROM (SELECT golden_id, count(*) k FROM gold.identity_links
           WHERE source_system = 'crm' AND (evidence->>'in_crm_extract')::BOOLEAN GROUP BY 1) GROUP BY 1 ORDER BY 1""").fetchall())
    # Pairs of CRM records merged into one golden ID, and how many share a national-ID hash
    # (= same person). Counted per golden ID by aggregation: a self-join here once planned a
    # 1M x 1.3M inequality join and filled the disk with spill files.
    n, same = con.execute(
        """WITH c AS (SELECT g.golden_id, c.national_id_hash AS h FROM gold.crm_golden_id g
                      JOIN curated.customers c USING (crm_customer_id) WHERE c.national_id_hash IS NOT NULL),
                per_g AS (SELECT golden_id, count(*) AS k FROM c GROUP BY 1),
                per_h AS (SELECT golden_id, h, count(*) AS k FROM c GROUP BY 1, 2)
           SELECT (SELECT coalesce(sum(k * (k - 1) / 2), 0) FROM per_g),
                  (SELECT coalesce(sum(k * (k - 1) / 2), 0) FROM per_h)""").fetchone()
    m["merged_crm_pairs_with_both_hashes"] = n
    m["merged_crm_pairs_same_person_pct"] = round(100.0 * same / n, 2) if n else None
    lab, hit = con.execute(
        """SELECT count(*), count_if(g1.golden_id = g2.golden_id) FROM curated.customers c
           JOIN gold.crm_golden_id g1 ON g1.crm_customer_id = c.crm_customer_id
           JOIN gold.crm_golden_id g2 ON g2.crm_customer_id = c.duplicate_of_crm_id
           WHERE c.duplicate_of_crm_id IS NOT NULL""").fetchone()
    m["labelled_duplicates_merged_pct"] = round(100.0 * hit / lab, 2) if lab else None
    m["clusters_still_incompatible"] = con.execute(
        """SELECT count(DISTINCT a.golden_id) FROM
             (SELECT l.golden_id, r.* FROM gold.identity_links l JOIN id_records r ON r.unique_id = l.source_system || ':' || l.source_key) a
           JOIN (SELECT l.golden_id, r.* FROM gold.identity_links l JOIN id_records r ON r.unique_id = l.source_system || ':' || l.source_key) b
             ON a.golden_id = b.golden_id AND a.unique_id < b.unique_id
           WHERE NOT pair_compatible(a.dob, a.given_name, a.given_initial, a.given_groups,
                                     b.dob, b.given_name, b.given_initial, b.given_groups)""").fetchone()[0]
    m["relationships"] = {r: {"rows": n, "other_party_is_a_customer": k} for r, n, k in con.execute(
        """SELECT relationship, count(*), count(golden_id_b) FROM gold.identity_relationships
           GROUP BY 1 ORDER BY 1""").fetchall()}
    m["open_cases_linked_beyond_crm_pct"] = con.execute(
        """SELECT round(100.0 * avg((l.cluster_nodes > 2)::INT), 2) FROM curated.collections_cases cc
           JOIN gold.identity_links l ON l.source_system = 'crm' AND l.source_key = cc.coll_customer_ref
           WHERE cc.outcome IS NULL""").fetchone()[0]
    return m
