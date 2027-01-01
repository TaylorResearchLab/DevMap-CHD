#!/usr/bin/env python3
"""Staging hardening following independent v2.1 review.
Pending broader-search and dextrocardia-close-match policies are not enabled.
"""
import argparse
import collections
import csv
import json
from pathlib import Path
import re
import sqlite3
import tempfile
import os
import stage_pilot as v21

require = v21.require
MAP_FIELDS=("axis","code","subject","system","id","label","relation","status")
LINK_FIELDS=("link_id","person_id","family_id","record_id","phenotype","mapping_subject",
             "domain_codes","counting_role","source_wording")
OBS_FIELDS=("observation_id","person_id","compartment","polarity","source_wording","mapping_subject")
GO_FIELDS=("gene_product_db","gene_product_id","symbol","qualifier","go_id","go_name","go_aspect",
           "eco_id","go_evidence","reference","with_from","taxon_id","date","assigned_by","annotation_extension")

def signatures(rows, fields):
    return collections.Counter(tuple(str(r[k]) for k in fields) for r in rows)

def validate_review_contract(data, config):
    """Compare semantic assignments with a separately frozen, explicitly reviewed contract.
    Changing source wording, row scope or a mapping requires updating that contract after review.
    The runtime never creates its own approval contract from an incoming dataset.
    """
    for name,fields in (("term_map",MAP_FIELDS),("phenotype_links",LINK_FIELDS),
                        ("laterality_observations",OBS_FIELDS)):
        actual=signatures(data[name],fields)
        expected=collections.Counter(tuple(r) for r in config["semantic_contract"][name])
        require(actual==expected,f"reviewed semantic contract mismatch: {name}")
    ipccc=signatures([r for r in data["term_map"] if r["system"]=="IPCCC"],MAP_FIELDS)
    expected=collections.Counter(tuple(r["signature"]) for r in config["ipccc_semantic_review"])
    require(ipccc==expected and all(r["review_locator"] for r in config["ipccc_semantic_review"]),
            "IPCCC code existence is not documented semantic review")

def validate_laterality(persons, observations):
    by=collections.defaultdict(list)
    for o in observations:
        require(o["polarity"] in {"positive","negative","unknown","recorded","partly_evaluated"},
                "unknown observation polarity")
        by[o["person_id"]].append(o)
    for p in persons:
        obs=by[p["person_id"]]
        pols={r["polarity"] for r in obs}
        status=p["laterality_status"]
        if status=="abnormal_documented":
            require("positive" in pols,"documented abnormal lacks positive observation")
        elif status=="negative_as_reported":
            require("negative" in pols and "positive" not in pols,
                    "negative status inconsistent with observation polarity")
        elif status=="partly_evaluated":
            require("partly_evaluated" in pols and "positive" not in pols,
                    "partial status requires explicit laterality assessment")
        elif status=="not_reported":
            require(not pols & {"positive","negative","partly_evaluated"},
                    "unknown status inconsistent with assessed or positive observation")
        else:
            raise ValueError("unexpected laterality status")

def read_tsv(path):
    with path.open(encoding="utf-8",newline="") as f: return list(csv.DictReader(f,delimiter="\t"))

def recover_go(data, review_dir, config):
    files=config["review_files_sha256"]
    for filename,digest in files.items():
        require(v21.sha(review_dir / filename)==digest, f"review artifact hash mismatch: {filename}")
    snapshot=json.loads((review_dir/"quickgo_original_snapshot_20261231.json").read_text())
    rows=read_tsv(review_dir/"go_annotation_records_original.tsv")
    evidence=v21.index(data["mechanism_evidence"],"evidence_id")
    expected=collections.Counter((e["evidence_id"],e["gene"],*m.groups()) for e in evidence.values()
        for m in re.finditer(r"(GO:\d{7}) ([A-Z]{2,3}) (\S+?)(?=;|$)",e["gene_role_evidence"]))
    observed=collections.Counter((t["evidence_id"],t["gene"],t["go_id"],t["go_evidence"],t["reference"]) for t in rows)
    require(expected==observed,"GO evidence lines and recovered records differ")
    for t in rows:
        match=[r for r in snapshot[t["gene"]]["records"]
               if all(str(r[k] if r[k] is not None else "")==t[k] for k in GO_FIELDS)]
        require(len(match)==1 and t["taxon_id"]=="9606" and t["is_negated"]=="no"
                and not t["qualifier"].startswith("NOT"), "annotation row does not uniquely match human original")
        require(t["record_origin"]=="original snapshot" and t["snapshot_saved_utc"]
                and "release not recorded" in t["release_provenance"],"invalid snapshot provenance")
    non_go=read_tsv(review_dir/"non_GO_evidence_sources.tsv")
    for row in non_go:
        for eid in row["evidence_ids"].split(";"):
            require(eid in evidence and evidence[eid]["gene"]==row["gene"],"unlinked non-GO source")
    return rows,non_go,{"snapshot_sha256":files["quickgo_original_snapshot_20261231.json"],
                       "annotation_count":sum(len(v["records"]) for v in snapshot.values()),
                       "matched_rows":len(rows),"release":"not recorded; dated structured lookup only",
                       "fresh_comparison_sha256":files["quickgo_fresh_20270101.json"]}

def derive(data, config, authority, review_dir):
    validate_review_contract(data, config)
    validate_laterality(data["persons"],data["laterality_observations"])
    r=v21.derive(data,config,authority)
    r["version"]="pilot_v2.2_predecision"
    r["status"]="staging_only_search_policy_decisions_pending"
    # Preserve frozen row and append the separately reviewed site observation.
    obs=v21.index(r["laterality_observations"],"observation_id")
    added=[]
    for row in config["laterality_addenda"]:
        old=obs[row["source_observation_id"]]
        require(row["person_id"]==old["person_id"] and row["source_wording"].lower() in old["source_wording"].lower(),
                "laterality addendum does not match source")
        require(row["polarity"]==old["polarity"] and row["observation_id"] not in obs,
                "laterality addendum inconsistent")
        added.append(dict(row))
    r["laterality_observations"]=r["laterality_observations"]+added
    v21.index(r["laterality_observations"],"observation_id")
    validate_laterality(r["persons"],r["laterality_observations"])
    links=v21.index(r["phenotype_links"],"link_id")
    require(set(config["component_links"])=={k for k,l in links.items() if l["counting_role"]=="component"},
            "every component link must point to existing observation")
    for key,value in config["component_links"].items():
        target=links[value]
        require(target["person_id"]==links[key]["person_id"] and target["counting_role"]=="index",
                "invalid component attachment")
        links[key]["observation_id"]=target["observation_id"]

    for m in r["term_map"]:
        original=m["note"]
        m["old_note"]=original
        if m["id"]=="UBERON:0005989" and m["axis"]=="anatomy_domain" and m["code"]=="A04":
            m["note"]="Excluded from AVSD mapping by approved atrioventricular region rule; specific membranous RA-LV wall only."
        if m["id"]=="HP:0001642" and m["subject"]=="Pulmonary valve stenosis, stated":
            m["note"]="Approved as broader parent only; use HP:0034350 for the explicit valve-level finding."
        if m["system"]=="IPCCC":
            m["semantic_review"]="reviewed with source-level restrictions in separate contract"
    # Both numerator and denominator are typed per reviewed unit, not guessed from strings.
    cover=[]
    summaries=v21.index(r["pair_summary"],"record_id")
    require(set(config["coverage_totals"])=={k for k,v in summaries.items() if v["coverage_status"]=="partial"},
            "each partial summary needs reviewed typed denominators")
    for k,s in summaries.items():
        if s["coverage_status"]=="complete":
            units={unit:{"total":s[unit],"locator":"reviewed complete pilot row"} for unit in ("people","families")}
        else:
            units=config["coverage_totals"][k]
        for unit,c in units.items():
            require(unit in {"people","families"} and isinstance(c["total"],int),
                    "invalid coverage unit or total")
            require(c["total"]>=s[unit] and c["locator"],"invalid coverage denominator/provenance")
            cover.append({"record_id":k,"unit":unit,"numerator":s[unit],"denominator":c["total"],
                          "locator":c["locator"]})
    r["coverage"]=cover
    go,non_go,meta=recover_go(data,review_dir,config)
    r["go_annotation_records"]=go
    r["non_go_evidence_sources"]=non_go
    r["go_provenance"]=meta
    seen={x["evidence_id"] for x in go}
    for m in r["mechanism_evidence"]:
        m["annotation_provenance"]="dated_original_lookup_verified_release_unrecorded" if m["evidence_id"] in seen else "literature_only_no_positive_GO_record"
    r["limitations"]=["Broader reviewed retrieval paths and the source-reported dextrocardia HPO close match await approval.",
                      "GO annotation evidence: recovered dated original structured lookup, no recorded release.",
                      "Staging only: no central row, grade, production schema, or historical backfill."]
    return r

def make_db(data,file):
    v21.make_db(data,file)
    # Re-run old guard against original term-only views before widening.
    checks=v21.regress(file,data)
    with sqlite3.connect(file) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript("""
        DROP VIEW phenotype_retrieval;
        DROP VIEW laterality_retrieval;
        CREATE VIEW phenotype_term_retrieval AS
          SELECT a.assertion_id,a.observation_id,a.person_id,m.term_id,m.relation
          FROM assertions a JOIN assertion_mapping am USING(assertion_id) JOIN mapping m USING(mapping_id);
        CREATE VIEW phenotype_retrieval AS
          SELECT a.assertion_id,a.observation_id,a.person_id,a.subject,m.term_id,m.relation,
                 CASE WHEN m.term_id IS NULL THEN 'unmapped_assertion' ELSE 'mapped' END AS mapping_status
          FROM assertions a LEFT JOIN assertion_mapping am USING(assertion_id) LEFT JOIN mapping m USING(mapping_id);
        CREATE VIEW laterality_term_retrieval AS
          SELECT l.observation_id,l.person_id,m.term_id,m.relation
          FROM laterality l JOIN laterality_mapping lm USING(observation_id) JOIN mapping m USING(mapping_id);
        CREATE VIEW laterality_retrieval AS
          SELECT p.person_id,p.laterality_status,l.observation_id,
             json_extract(l.detail,'$.polarity') AS polarity,
             json_extract(l.detail,'$.compartment') AS compartment,
             json_extract(l.detail,'$.source_wording') AS source_wording,
             json_extract(p.detail,'$.cardiac_scope') AS cardiac_scope,
             json_extract(p.detail,'$.extracardiac_scope') AS extracardiac_scope,
             m.term_id,m.relation,
             CASE WHEN m.term_id IS NOT NULL THEN 'mapped_positive'
                  WHEN json_extract(l.detail,'$.polarity')='positive' THEN 'unmapped_positive'
                  WHEN l.observation_id IS NULL THEN p.laterality_status
                  ELSE json_extract(l.detail,'$.polarity') END AS mapping_status
          FROM persons p LEFT JOIN laterality l USING(person_id)
          LEFT JOIN laterality_mapping lm USING(observation_id) LEFT JOIN mapping m USING(mapping_id);
        CREATE TABLE coverage(record_id TEXT REFERENCES pair_summary(record_id), unit TEXT,
             numerator INTEGER NOT NULL, denominator INTEGER NOT NULL, locator TEXT NOT NULL,
             PRIMARY KEY(record_id,unit), CHECK(numerator>=0 AND denominator>=numerator));
        CREATE TABLE go_annotation(annotation_id INTEGER PRIMARY KEY, evidence_id TEXT NOT NULL REFERENCES mechanism(evidence_id),
             gene TEXT NOT NULL, go_id TEXT NOT NULL, evidence_code TEXT NOT NULL, reference TEXT NOT NULL,
             snapshot_saved_utc TEXT NOT NULL, detail TEXT NOT NULL);
        CREATE TABLE non_go_source(source_id INTEGER PRIMARY KEY, evidence_id TEXT NOT NULL REFERENCES mechanism(evidence_id),
             evidence_scope TEXT NOT NULL, doi TEXT NOT NULL, detail TEXT NOT NULL);
        """)
        db.executemany("INSERT INTO coverage VALUES(?,?,?,?,?)",[(r["record_id"],r["unit"],r["numerator"],r["denominator"],r["locator"]) for r in data["coverage"]])
        db.executemany("INSERT INTO go_annotation(evidence_id,gene,go_id,evidence_code,reference,snapshot_saved_utc,detail) VALUES(?,?,?,?,?,?,?)",
            [(r["evidence_id"],r["gene"],r["go_id"],r["go_evidence"],r["reference"],r["snapshot_saved_utc"],json.dumps(r,sort_keys=True)) for r in data["go_annotation_records"]])
        for row in data["non_go_evidence_sources"]:
            for eid in row["evidence_ids"].split(";"):
                db.execute("INSERT INTO non_go_source(evidence_id,evidence_scope,doi,detail) VALUES(?,?,?,?)",
                           (eid,row["evidence_scope"],row["doi"],json.dumps(row,sort_keys=True)))
        require(not db.execute("PRAGMA foreign_key_check").fetchall(),"foreign key integrity failure")
        require(db.execute("PRAGMA integrity_check").fetchone()[0]=="ok","database integrity failure")
        require(db.execute("SELECT COUNT(DISTINCT assertion_id) FROM phenotype_retrieval").fetchone()[0]==len(data["source_assertions"]),
                "phenotype assertion disappeared")
        require(db.execute("SELECT COUNT(DISTINCT person_id) FROM laterality_retrieval").fetchone()[0]==len(data["persons"]),
                "person disappeared from laterality retrieval")
        require(db.execute("SELECT COUNT(DISTINCT observation_id) FROM laterality_retrieval").fetchone()[0]==len(data["laterality_observations"]),
                "laterality observation disappeared")
        checks.update({"visible_phenotype_assertions":len(data["source_assertions"]),
            "visible_laterality_people":len(data["persons"]),"visible_laterality_observations":len(data["laterality_observations"]),
            "go_annotation_rows":len(data["go_annotation_records"]),"typed_coverage_rows":len(data["coverage"])})
    return checks

def main():
    ap=argparse.ArgumentParser(__doc__)
    ap.add_argument("--input",type=Path,required=True)
    ap.add_argument("--manifest",type=Path,required=True)
    ap.add_argument("--authorities",type=Path,required=True)
    ap.add_argument("--agentb-review",type=Path,required=True)
    ap.add_argument("--output",type=Path,required=True)
    a=ap.parse_args()
    require(not a.output.exists(),"output already exists")
    config=json.loads(a.manifest.read_text())
    source=v21.read_frozen(a.input,config["sha256"])
    authority=v21.check_authorities(source,a.authorities)
    revised=derive(source,config,authority,a.agentb_review)
    # No public-looking output directory survives a failed run.
    a.output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".v22-stage-",dir=a.output.parent) as temporary:
        path=Path(temporary)/"complete"
        path.mkdir()
        (path/"pilot_v2.2_predecision.json").write_text(json.dumps(revised,ensure_ascii=False,indent=2)+"\n")
        for name in (*v21.TABLES,"source_assertions","coverage","go_annotation_records","non_go_evidence_sources"):
            rows=revised[name]
            if rows:
                with (path/(name+"_v2.2.tsv")).open("w",encoding="utf-8",newline="") as f:
                    w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)),delimiter="\t",lineterminator="\n")
                    w.writeheader(); w.writerows(rows)
        checks=make_db(revised,path/"staging.sqlite")
        audit={"status":revised["status"],"production_import":False,"checks":checks,
               "go_provenance":revised["go_provenance"],"authority":authority,"manifest_sha256":v21.sha(a.manifest)}
        (path/"audit.json").write_text(json.dumps(audit,indent=2)+"\n")
        (path/"SHA256SUMS.txt").write_text("".join(f"{v21.sha(f)}  {f.name}\n" for f in sorted(path.iterdir())))
        require(not a.output.exists(),"output appeared during staging")
        os.rename(path,a.output)
    print(json.dumps(audit,indent=2))

if __name__=="__main__":
    main()
