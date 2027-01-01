#!/usr/bin/env python3
"""Approved search-only staging derivative; no new assertions or production writes."""
import argparse
import csv
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import stage_pilot_v22 as v22

v21 = v22.v21
require = v21.require
# Explicitly reviewed routes, never ontology hierarchy traversal.
ROUTES = {
    ("phenotype", "Partial AVSD"): ("HP:0006695", "Atrioventricular canal defect", "broadMatch"),
    ("phenotype", "Complete unbalanced AV canal"): ("HP:0006695", "Atrioventricular canal defect", "broadMatch"),
    ("phenotype", "Bilateral SVC"): ("HP:0005301", "Persistent left superior vena cava", "broadMatch"),
    ("laterality", "Dextrocardia"): ("HP:0001651", "Dextrocardia", "closeMatch"),
}

def search_links(data, policy):
    require(policy["approval"] and policy["approval_locator"], "missing scientific approval")
    assertions = v21.index(data["source_assertions"], "assertion_id")
    laterality = v21.index(data["laterality_observations"], "observation_id")
    output = []
    seen = set()
    for item in policy["reviewed_links"]:
        axis, sid = item["axis"], item["source_id"]
        require(axis in {"phenotype", "laterality"}, "unknown axis")
        require((axis, sid) not in seen, "duplicate reviewed source")
        seen.add((axis,sid))
        source = (assertions if axis=="phenotype" else laterality)[sid]
        subject = source["subject"] if axis=="phenotype" else source["mapping_subject"]
        require((axis,subject) in ROUTES, "route not approved")
        term, label, relation = ROUTES[axis,subject]
        require(item["subject"]==subject and item["term_id"]==term
                and item["relation"]==relation and item["source_wording"]==source["source_wording"]
                and item["person_id"]==source["person_id"] and item["review_locator"],
                "reviewed search source mismatch")
        if axis=="laterality":
            require(source["polarity"]=="positive" and source["compartment"]=="cardiac position"
                    and source["source_wording"].strip().lower()=="dextrocardia"
                    and source["note"]=="Orientation not stated",
                    "close match requires explicitly reported dextrocardia, not displacement")
        require(any(m["id"]==term and m["system"]=="HP" and m["label"]==label
                    for m in data["term_map"]), "target label absent from checked pinned map")
        output.append(dict(item, label=label, system="HP", release=v21.PINS["HP"][0],
                           authority_sha256=v21.PINS["HP"][1], policy="search_only",
                           approval_locator=policy["approval_locator"], observation_id=source["observation_id"]))
    # No silently omitted eligible source from the frozen reviewed pilot.
    eligible={("phenotype",s["assertion_id"]) for s in assertions.values()
              if ("phenotype",s["subject"]) in ROUTES}
    eligible|={("laterality",s["observation_id"]) for s in laterality.values()
               if ("laterality",s["mapping_subject"]) in ROUTES and s["polarity"]=="positive"
               and s["compartment"]=="cardiac position" and s["source_wording"].strip().lower()=="dextrocardia"
               and s["note"]=="Orientation not stated"}
    require(seen==eligible, "missing or extra reviewed search source")
    return output

def derive(data, config, authority, review_dir):
    staged=v22.derive(data,config,authority,review_dir)
    staged["version"]="pilot_v2.3"
    staged["status"]="staging_only_approved_search_policy"
    staged["search_only_links"]=search_links(staged,config["search_policy"])
    staged["limitations"]=[
        "Search-only routes are explicitly reviewed against the frozen pilot; no automatic hierarchy traversal.",
        "GO annotation evidence: recovered dated original structured lookup, no recorded release.",
        "Staging only: no central row, grade, production schema, or historical backfill."]
    return staged

def add_search_views(data, filename):
    with sqlite3.connect(filename) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript("""
        CREATE TABLE phenotype_search_only(assertion_id TEXT NOT NULL REFERENCES assertions(assertion_id),
           term_id TEXT NOT NULL, relation TEXT NOT NULL CHECK(relation='broadMatch'), detail TEXT NOT NULL,
           PRIMARY KEY(assertion_id,term_id));
        CREATE TABLE laterality_search_only(observation_id TEXT NOT NULL REFERENCES laterality(observation_id),
           term_id TEXT NOT NULL, relation TEXT NOT NULL CHECK(relation='closeMatch'), detail TEXT NOT NULL,
           PRIMARY KEY(observation_id,term_id));
        CREATE VIEW phenotype_search AS
          SELECT assertion_id,observation_id,person_id,term_id,relation,'original_mapping' AS search_origin
          FROM phenotype_term_retrieval
          UNION ALL
          SELECT a.assertion_id,a.observation_id,a.person_id,s.term_id,s.relation,'reviewed_search_only'
          FROM phenotype_search_only s JOIN assertions a USING(assertion_id);
        CREATE VIEW laterality_search AS
          SELECT observation_id,person_id,term_id,relation,'original_mapping' AS search_origin
          FROM laterality_term_retrieval
          UNION ALL
          SELECT l.observation_id,l.person_id,s.term_id,s.relation,'reviewed_search_only'
          FROM laterality_search_only s JOIN laterality l USING(observation_id);
        """)
        for r in data["search_only_links"]:
            table="phenotype_search_only" if r["axis"]=="phenotype" else "laterality_search_only"
            db.execute(f"INSERT INTO {table} VALUES(?,?,?,?)",
                       (r["source_id"],r["term_id"],r["relation"],json.dumps(r,sort_keys=True)))
        require(not db.execute("PRAGMA foreign_key_check").fetchall(),"foreign key integrity failure")
        require(db.execute("PRAGMA integrity_check").fetchone()[0]=="ok","database integrity failure")

def regression(filename, expectations):
    checks={}
    with sqlite3.connect(filename) as db:
        for entry in expectations:
            axis=entry["axis"]
            view={"phenotype":"phenotype_search","laterality":"laterality_search"}[axis]
            term=entry["term_id"]
            people=sorted(r[0] for r in db.execute(f"SELECT DISTINCT person_id FROM {view} WHERE term_id=?",(term,)))
            original=sorted(r[0] for r in db.execute(f"SELECT DISTINCT person_id FROM {view} WHERE term_id=? AND search_origin='original_mapping'",(term,)))
            require(people==sorted(entry["people"]) and original==sorted(entry["original_people"]),
                    f"reviewed search population mismatch: {term}")
            families=db.execute(f"SELECT COUNT(DISTINCT p.family_id) FROM {view} s JOIN persons p USING(person_id) WHERE term_id=?",(term,)).fetchone()[0]
            require(families==entry["families"],f"reviewed family population mismatch: {term}")
            require(not set(people) & set(entry.get("excluded_people",[])),f"excluded person appeared: {term}")
            checks[term]={"people":people,"original_people":original,"families":families}
        require(db.execute("SELECT COUNT(*) FROM laterality_search_only s JOIN laterality l USING(observation_id) WHERE json_extract(l.detail,'$.polarity')<>'positive'").fetchone()[0]==0,
                "nonpositive laterality became searchable as positive")
    return checks

def main():
    ap=argparse.ArgumentParser(__doc__)
    for name in ("input","manifest","authorities","agentb-review","output"):
        ap.add_argument("--"+name,type=Path,required=True)
    a=ap.parse_args()
    require(not a.output.exists(),"output already exists")
    cfg=json.loads(a.manifest.read_text())
    source=v21.read_frozen(a.input,cfg["sha256"])
    authority=v21.check_authorities(source,a.authorities)
    data=derive(source,cfg,authority,a.agentb_review)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".v23-stage-",dir=a.output.parent) as temporary:
        path=Path(temporary)/"complete";path.mkdir()
        (path/"pilot_v2.3.json").write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n")
        for name in (*v21.TABLES,"source_assertions","coverage","go_annotation_records","non_go_evidence_sources","search_only_links"):
            rows=data[name]
            if rows:
                with (path/(name+"_v2.3.tsv")).open("w",encoding="utf-8",newline="") as f:
                    w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)),delimiter="\t",lineterminator="\n")
                    w.writeheader();w.writerows(rows)
        db=path/"staging.sqlite"
        checks=v22.make_db(data,db)
        add_search_views(data,db)
        queries=regression(db,cfg["search_policy"]["expected_queries"])
        audit={"status":data["status"],"production_import":False,"checks":checks,"search_only_links":len(data["search_only_links"]),
               "search_regression":queries,"manifest_sha256":v21.sha(a.manifest),"authority":authority,"go_provenance":data["go_provenance"]}
        (path/"audit.json").write_text(json.dumps(audit,indent=2)+"\n")
        (path/"SHA256SUMS.txt").write_text("".join(f"{v21.sha(f)}  {f.name}\n" for f in sorted(path.iterdir())))
        require(not a.output.exists(),"output appeared during staging")
        os.rename(path,a.output)
    print(json.dumps(audit,indent=2))

if __name__=="__main__":
    main()
