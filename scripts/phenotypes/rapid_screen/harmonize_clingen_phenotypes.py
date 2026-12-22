#!/usr/bin/env python3
"""Harmonize frozen ClinGen condition records to HPO disease annotations.

Inputs: staged.json with {"cg": expanded rows, "central": existing rows}, as
exported from the approved ClinGen screen. Each cg row has gene, condition,
mondo, classification, moi, phenotype, crosswalk (comma-separated disease
IDs), url, notion, date. Use the SAME HPO release for hp.obo,
phenotype.hpoa and genes_to_phenotype.txt.

This performs no gene-disease re-arbitration and no case-level adjudication.
Output gives proposed external tier only, not clinical attribution or
recurrence. Restrict to Definitive and manually sourced disease annotations
where the HPO disease-gene mapping is unique to the queried gene.
"""
import collections
import csv
import json
import pathlib
import re
import sys


def run(base):
    data = json.loads((base / "staged.json").read_text())
    names = collections.defaultdict(set)
    for block in (base / "hp.obo").read_text().split("[Term]")[1:]:
        ident = re.search(r"^id: (HP:\d+)", block, re.M)
        name = re.search(r"^name: (.+)$", block, re.M)
        if ident and name and "is_obsolete: true" not in block:
            names[name.group(1)].add(ident.group(1))
    annotations = collections.defaultdict(list)
    with (base / "phenotype.hpoa").open() as f:
        for row in csv.DictReader((line for line in f if not line.startswith("#")), delimiter="\t"):
            if row["qualifier"] != "NOT" and row["aspect"] == "P":
                annotations[row["database_id"], row["hpo_id"]].append(row)
    genes = collections.defaultdict(set)
    triples = set()
    with (base / "genes_to_phenotype.txt").open() as f:
        for row in csv.DictReader(f, delimiter="\t"):
            genes[row["disease_id"]].add(row["gene_symbol"])
            triples.add((row["disease_id"], row["gene_symbol"], row["hpo_id"]))
    output = []
    seen = set()
    for r in data["cg"]:
        ids = names.get(r["phenotype"], set())
        hp = next(iter(ids)) if len(ids) == 1 else None
        anns = [a for d in r["crosswalk"].split(",") if d.strip()
                for a in annotations[d.strip(), hp]]
        manual = [a for a in anns if a["evidence"] in {"PCS", "TAS"}]
        unique = [a for a in manual if genes[a["database_id"]] == {r["gene"]}
                  and (a["database_id"], r["gene"], hp) in triples]
        key = (r["gene"], r["mondo"], r["moi"], hp or r["phenotype"])
        if key in seen:
            raise ValueError(f"Duplicate input: {key}")
        seen.add(key)
        existing = [c["Review ID"] for c in data["central"]
                    if c["Gene"] == r["gene"] and hp
                    and hp in (c["HPO assignment"] or "")
                    and c["Syndrome MONDO ID"] == r["mondo"]]
        if not anns:
            status = "Hold: unresolved HPO term/annotation"
        elif r["classification"] != "Definitive":
            status = "Hold: classification"
        elif not manual:
            status = "Hold: IEA only"
        elif not unique:
            status = "Hold: shared or unresolved disease-gene mapping"
        elif existing:
            status = "Existing exact phenotype: reconcile, do not duplicate"
        else:
            status = "Candidate external tier"
        output.append(dict(r, hpo=hp, anns=anns, manual=manual,
                           unique_manual=unique, existing=existing, status=status,
                           disease_gene_sets={a["database_id"]: sorted(genes[a["database_id"]])
                                               for a in anns}))
    (base / "harmonized_candidates.json").write_text(json.dumps(output, indent=2))
    print(collections.Counter(r["status"] for r in output))
    selected = [r for r in output if r["status"] == "Candidate external tier"]
    print("Candidate genes:", len({r["gene"] for r in selected}))


if __name__ == "__main__":
    run(pathlib.Path(sys.argv[1]))
