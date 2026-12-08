#!/usr/bin/env python3
"""Resolve a reviewer-supplied Griffin Table 1 crosswalk against pinned HPO.

Produces provisional normalization only. Structural scope uses the existing
STENOSIS-001 classifier. Original labels are retained, never overwritten.
"""
import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

from structural_coverage_stenosis_v01 import (
    classification, digest, parse_obo, PINNED, RELEASE,
)

STATUSES = {"proposed_exact", "review_context", "hold", "disease_label"}
SOURCE = "https://pmc.ncbi.nlm.nih.gov/articles/PMC10121846/#T1"


def read(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def write(path, data):
    with path.open("x", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, list(data[0]), delimiter="\t", lineterminator="\n")
        w.writeheader()
        w.writerows(data)


def build(registry, griffin, decisions, obo, out):
    for p, key in [(registry, "registry"), (obo, "hp_obo")]:
        if digest(p) != PINNED[key]:
            raise ValueError(f"{key} disagrees with STENOSIS-001 pin")
    reg = {r["hgnc_id"]: r["approved_hgnc_symbol"] for r in read(registry)}
    source = read(griffin)
    if len(reg) != 662 or len(source) != 99 or len({r['hgnc_id'] for r in source}) != 99:
        raise ValueError("Unexpected registry or Griffin Table 1 denominator")
    terms, alt = parse_obo(obo)
    structural, _ = classification(terms, alt)
    mapping = {}
    for r in read(decisions):
        key, raw_id, status = r["label_key"], r["candidate_hpo_id"], r["status"]
        if key in mapping or status not in STATUSES or status == "proposed_exact" and not raw_id:
            raise ValueError(f"Invalid or repeated decision: {r}")
        if status in {"hold", "disease_label"} and raw_id:
            raise ValueError(f"Unexpected HPO ID for unresolved label: {key}")
        hpo = alt.get(raw_id, raw_id)
        if hpo and (hpo not in terms or terms[hpo]["obsolete"]):
            raise ValueError(f"No current HPO term for {key}: {raw_id}")
        mapping[key] = dict(
            input_hpo_id=raw_id, candidate_hpo_id=hpo, status=status,
            basis=r["basis"], canonical_hpo_label=terms[hpo]["name"] if hpo else "",
            structural_membership=structural[hpo]["membership_route"] if hpo in structural
            else "outside_structural_scope" if hpo else "",
            hpo_url="https://hpo.jax.org/browse/term/" + hpo if hpo else "",
        )

    rows, labels = [], defaultdict(list)
    for r in source:
        hgnc, sym = r["hgnc_id"], r["canonical_symbol"]
        if reg.get(hgnc) != sym:
            raise ValueError(f"Griffin gene not in frozen registry: {sym}, {hgnc}")
        for token in r["publication_checked_phenotype"].split(","):
            raw = token.strip()
            key = " ".join(raw.replace(r"\n", " ").split()).upper()
            if key not in mapping:
                raise ValueError(f"Unreviewed source label: {sym} {raw!r}")
            rows.append(dict(hgnc_id=hgnc, gene=sym, original_label=raw,
                             label_key=key, source_rubric=r["source_arm"], **mapping[key],
                             source=SOURCE, disposition="pending_claude_and_owner_review"))
            labels[key].append((raw, sym))
    if set(labels) != set(mapping):
        raise ValueError(f"Unused mapping entries: {sorted(set(mapping)-set(labels))}")
    crosswalk = []
    for key in sorted(mapping):
        vals = labels[key]
        crosswalk.append(dict(label_key=key, source_labels=" | ".join(sorted({r for r, _ in vals})),
                              n_source_rows=len(vals), n_genes=len({s for _,s in vals}),
                              **mapping[key]))
    out.mkdir(parents=True, exist_ok=False)
    write(out/"griffin_label_to_hpo_review.tsv", crosswalk)
    write(out/"griffin_gene_label_to_hpo_review.tsv", rows)
    audit = dict(
        scope="Provisional lexical HPO crosswalk; does not promote gene-phenotype evidence",
        hpo_release=RELEASE, registry_genes=len(reg), griffin_genes=len(source),
        structural_scope_hpo_terms=len(structural), normalized_label_keys=len(labels),
        source_gene_label_rows=len(rows),
        label_counts_by_status=dict(Counter(r["status"] for r in crosswalk)),
        gene_label_counts_by_status=dict(Counter(r["status"] for r in rows)),
        genes_with_candidate_exact=len({r["gene"] for r in rows if r["status"]=="proposed_exact"}),
        input_hashes={k:digest(p) for k,p in [("registry",registry),("griffin",griffin),("decisions",decisions),("obo",obo)]},
    )
    (out/"audit.json").write_text(json.dumps(audit, indent=2, sort_keys=True)+"\n")
    print(json.dumps(audit, sort_keys=True))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for arg in ["registry", "griffin", "decisions", "obo", "out"]:
        cli.add_argument("--"+arg, required=True, type=Path)
    build(**vars(cli.parse_args()))
