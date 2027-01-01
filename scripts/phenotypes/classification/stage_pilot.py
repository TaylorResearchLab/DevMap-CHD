#!/usr/bin/env python3
"""Create an immutable-input, local SQLite staging import of a three-axis pilot.

No production connection, network, Notion writes, or inference through SKOS maps.
"""
import argparse
import collections
import csv
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess

TABLES = ("term_map", "persons", "laterality_observations", "phenotype_links",
          "mechanism_evidence", "pair_summary")
PINS = {
    "HP": ("2026-09-01", "93dace952fcb3ec4728818857f6ba76bc2d5312f4d83266519b8694b8e798f22"),
    "UBERON": ("2026-11-05", "b25b9fdf585bb31ea381abd61188711866a5255690f16216718a90368979ea7a"),
    "GO": ("2026-07-26", "b08d45b268b8c24ccb2513dbbbc7d4df9f6521c099b413f79eb31e06e0fa3bcc"),
    "MONDO": ("2026-12-01", "925a531c463303ea2c00e00ba9c9b36a9651ffcea288134f0bc5c40ee50d65b9"),
    "IPCCC": ("2021-07", "dca4ce5ae6ef2c6964d4c0b68d4da0b4d03300451cdae955f91e64257fbd691f"),
}
STATES = {"abnormal_documented":"abnormal", "negative_as_reported":"negative_as_reported",
          "partly_evaluated":"partly_evaluated", "not_reported":"not_reported"}
COMBINED = "Partial AVSD or primum ASD"
def require(condition, message):
    if not condition:
        raise ValueError(message)

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def read_frozen(directory, hashes):
    names = {"pilot_v2.json", *(name + "_v2.tsv" for name in TABLES)}
    require(set(hashes) == names, "manifest must name the seven frozen files")
    for name in names:
        require(sha(directory / name) == hashes[name], f"hash mismatch: {name}")
    data = json.loads((directory / "pilot_v2.json").read_text())
    for name in TABLES:
        with (directory / (name + "_v2.tsv")).open(newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f, delimiter="\t"))
        require(rows == [{k:str(v) for k,v in row.items()} for row in data[name]],
                f"JSON/TSV mismatch: {name}")
    return data

def index(rows, key):
    result = {r[key]: r for r in rows}
    require(len(result)==len(rows), f"duplicate {key}")
    return result

def counts(ids, persons):
    out = {"people":len(ids), "families":len({persons[i]["family_id"] for i in ids})}
    for state, key in STATES.items():
        ps = {i for i in ids if persons[i]["laterality_status"]==state}
        out["people_"+key] = len(ps)
        out["families_"+key] = len({persons[i]["family_id"] for i in ps})
    return out

def parse_obo(path):
    terms = {}
    term = None
    for line in path.read_text(encoding="utf-8").splitlines()+["[EOF]"]:
        if line.startswith("["):
            if term and "id" in term:
                terms[term["id"]] = term
            term = {} if line == "[Term]" else None
        elif term is not None and ": " in line:
            k,v = line.split(": ", 1)
            if k in {"id","name","is_obsolete"}:
                term[k] = v
    return terms

def check_authorities(data, authority_dir):
    """Recheck available pinned bytes. Prior GO/MONDO cross-check != current GO GAF evidence."""
    result = {}
    files = {"HP":"hp.obo","UBERON":"uberon.obo","GO":"go-basic.obo","MONDO":"mondo.obo"}
    for system, filename in files.items():
        path = authority_dir / filename
        require(path.exists() or system in {"GO","MONDO"}, f"missing {filename}")
        if not path.exists():
            result[system] = "previous independent versioned identifier check; bytes not supplied"
            continue
        require(sha(path)==PINS[system][1], f"wrong pinned {system} authority")
        terms = parse_obo(path)
        for row in data["term_map"]:
            if row["system"]==system and row["id"]:
                term = terms.get(row["id"])
                require(term is not None and term.get("is_obsolete")!="true",
                        f"unknown/obsolete {row['id']}")
                require(term.get("name")==row["label"], f"label mismatch: {row['id']}")
        result[system] = "pinned bytes and canonical labels verified"
    pdf = authority_dir / "ipccc.pdf"
    require(pdf.exists() and sha(pdf)==PINS["IPCCC"][1],"wrong pinned IPCCC PDF")
    text = subprocess.check_output(["pdftotext","-layout",str(pdf),"-"], text=True)
    import re
    codes = {r["id"] for r in data["term_map"] if r["system"]=="IPCCC"}
    require(all(re.search(r"(?<![\d.])"+re.escape(code)+r"(?![\d.])", text) for code in codes),
            "IPCCC code absent from pinned PDF")
    result["IPCCC"] = {"status":"all codes located in pinned PDF; semantics remain source-specific",
                        "distinct_codes":len(codes)}
    return result

def derive_map(rows):
    """Do not turn a disjunctive subject into an exact-match equivalence."""
    out = []
    for i, original in enumerate(rows, 1):
        row = dict(original, origin_row=i, original_status=original["status"],
                   original_subject=original["subject"], original_relation=original["relation"])
        system, subject, ident = row["system"], row["subject"], row["id"]
        if system in PINS:
            row["release"] = PINS[system][0]
            row["authority_sha256"] = PINS[system][1]
        else:
            row["authority_sha256"] = ""
        if system=="IPCCC":
            row["identifier_check"] = "code_found_in_pinned_pdf"
            if row["status"]=="needs_pdf_check":
                row["status"] = "verified_code"
        else:
            row["identifier_check"] = ("versioned_identifier_checked" if system in PINS
                                       else "not_applicable")
        if subject==COMBINED:
            if ident=="HP:0010445":
                row["subject"]="Primum ASD"
            elif ident=="HP:0011577":
                row["subject"]="Partial AVSD"
                row["relation"]="exactMatch"
            elif ident=="06.06.01":
                row["subject"]="Primum ASD"
                row["status"]="conditional"
                row["note"] += "; require explicit eligible atrial-only communication"
            else:
                raise ValueError("unexpected combined label mapping")
        if subject=="Atrioventricular junction and valves" and ident=="UBERON:0005989":
            row["status"]="excluded_for_avsd"
            row["note"] += "; approved generic AV region instead"
        if subject=="Atrioventricular junction and valves" and ident=="UBERON:0011820":
            row["note"] += "; approved broad regional context, not exact defect"
        if subject=="Pulmonary valve stenosis, stated":
            if ident=="HP:0034350":
                row["status"],row["relation"]="verified","exactMatch"
                row["note"] += "; approved explicit valvar mapping"
            elif ident=="HP:0001642":
                row["status"]="verified"
                row["note"] += "; broader parent only, not valve-level assertion"
        # Only source-specific exact mappings and explicitly safe broad parent retrieval are emitted.
        row["policy"]="reference_only"
        if row["axis"] in ("phenotype","laterality") and row["status"] in ("verified","verified_code"):
            if row["relation"]=="exactMatch" and ident:
                row["policy"]="explicit_exact"
            elif row["relation"]=="broadMatch" and ident:
                row["policy"]="explicit_broad"
        out.append(row)
    return out

def derive(data, config, authority):
    persons=index(data["persons"],"person_id")
    links=index(data["phenotype_links"],"link_id")
    summaries=index(data["pair_summary"],"record_id")
    index(data["laterality_observations"],"observation_id")
    index(data["mechanism_evidence"],"evidence_id")
    require(all(p["laterality_status"] in STATES for p in persons.values()), "unknown laterality state")
    require(all(o["person_id"] in persons for o in data["laterality_observations"]), "orphan laterality")
    mapping=derive_map(data["term_map"])
    known={r["subject"] for r in mapping}
    source_groups=config["parent_links"]
    changed_subjects=config["subject_overrides"]
    require(set(source_groups)=={k for k,r in links.items() if r["counting_role"]=="parent_class"},
            "explicit observation group required for every parent link")
    require(set(changed_subjects)=={k for k,r in links.items() if r["mapping_subject"]==COMBINED},
            "split every disjunctive link explicitly")
    staged_links=[]
    for k, source in links.items():
        r=dict(source)
        p=persons[r["person_id"]]
        require(r["family_id"]==p["family_id"] and p["chd_present"]=="yes", f"invalid link {k}")
        r["observation_id"]=source_groups.get(k,k)
        if k in source_groups:
            target=links[source_groups[k]]
            require(target["counting_role"]=="index" and target["person_id"]==r["person_id"],
                    f"invalid parent link {k}")
        r["original_mapping_subject"]=r["mapping_subject"]
        r["mapping_subject"]=changed_subjects.get(k,r["mapping_subject"])
        require(r["mapping_subject"] in known, f"unknown subject {k}")
        require(r["record_id"] in summaries or r["record_id"]=="", f"unknown accepted record {k}")
        if r["record_id"]:
            require(summaries[r["record_id"]]["gene"]==p["gene"], f"gene mismatch {k}")
        staged_links.append(r)
    assertions=[]
    for r in staged_links:
        if r["counting_role"] not in {"index","pilot_only"}:
            continue
        assertions.append(dict(assertion_id=r["link_id"], observation_id=r["observation_id"],
                               person_id=r["person_id"], subject=r["mapping_subject"],
                               source_wording=r["source_wording"], domain_codes=r["domain_codes"],
                               provenance="frozen_v2", source_locator=persons[r["person_id"]]["locator"]))
    for item in config["additional_source_assertions"]:
        anchor=links[item["observation_id"]]
        require(anchor["counting_role"]=="index" and item["subject"] in known and item["source_locator"],
                "invalid separately verified assertion")
        assertions.append(dict(item, person_id=anchor["person_id"], provenance="source_reconciliation",
                               domain_codes=anchor["domain_codes"]))
    index(assertions,"assertion_id")
    pair_rows=[]
    require({r["record_id"] for r in staged_links if r["record_id"]}==set(summaries),
            "summary coverage mismatch")
    require(set(config["coverage_overrides"]) <= set(summaries), "unknown coverage override")
    for record,r in summaries.items():
        ids={l["person_id"] for l in staged_links if l["record_id"]==record}
        require(ids==set(r["person_ids"].split(";")),f"person list mismatch {record}")
        require(all(r[k]==v for k,v in counts(ids,persons).items()),f"count mismatch {record}")
        row=dict(r, original_coverage=r["coverage_of_accepted_row"])
        if record in config["coverage_overrides"]:
            override=config["coverage_overrides"][record]
            require(override["reported_families"]>r["families"] and
                    override["source_locator"] and r["coverage_of_accepted_row"].startswith("partial"),
                    f"invalid coverage override {record}")
            row["coverage_of_accepted_row"]=f"partial: {r['families']} of {override['reported_families']} families"
            row["coverage_source"]=override["source_locator"]
        else:
            row["coverage_source"]="frozen_v2"
        row["coverage_status"]="complete" if row["coverage_of_accepted_row"]=="complete" else "partial"
        pair_rows.append(row)
    mech=[dict(r, annotation_provenance=("original_annotation_rows_not_supplied"
              if "GO:" in r["gene_role_evidence"] else "not_a_positive_GO_annotation"))
          for r in data["mechanism_evidence"]]
    return {"version":"pilot_v2.1","status":"staging_only_not_production",
            "source_version":data["version"], "authority":authority,
            "pins":{k:{"release":v[0],"sha256":v[1]} for k,v in PINS.items()},
            "term_map":mapping,"persons":data["persons"],
            "laterality_observations":data["laterality_observations"],"phenotype_links":staged_links,
            "mechanism_evidence":mech,"pair_summary":pair_rows,"source_assertions":assertions,
            "limitations":["Original per-annotation QuickGO/GAF rows unavailable; mechanism notes staged only.",
                           "No central row/grade/clinical recurrence changes; no historical backfill."]}

def make_db(data, filename):
    """Actual local import, retaining source assertions and qualified mappings as relations."""
    with sqlite3.connect(filename) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript("""
        CREATE TABLE persons(person_id TEXT PRIMARY KEY, family_id TEXT NOT NULL, gene TEXT NOT NULL,
            laterality_status TEXT NOT NULL, chd_present TEXT NOT NULL, detail TEXT NOT NULL);
        CREATE TABLE observation(observation_id TEXT PRIMARY KEY, person_id TEXT NOT NULL REFERENCES persons(person_id));
        CREATE TABLE links(link_id TEXT PRIMARY KEY, observation_id TEXT NOT NULL REFERENCES observation(observation_id),
            person_id TEXT NOT NULL REFERENCES persons(person_id), record_id TEXT, counting_role TEXT NOT NULL, detail TEXT NOT NULL);
        CREATE TABLE assertions(assertion_id TEXT PRIMARY KEY, observation_id TEXT NOT NULL REFERENCES observation(observation_id),
            person_id TEXT NOT NULL REFERENCES persons(person_id), subject TEXT NOT NULL, detail TEXT NOT NULL);
        CREATE TABLE domains(observation_id TEXT NOT NULL REFERENCES observation(observation_id), domain TEXT NOT NULL,
            PRIMARY KEY(observation_id,domain));
        CREATE TABLE mapping(mapping_id INTEGER PRIMARY KEY, axis TEXT NOT NULL, subject TEXT NOT NULL, system TEXT,
            term_id TEXT, relation TEXT NOT NULL, policy TEXT NOT NULL, detail TEXT NOT NULL);
        CREATE TABLE assertion_mapping(assertion_id TEXT NOT NULL REFERENCES assertions(assertion_id),
            mapping_id INTEGER NOT NULL REFERENCES mapping(mapping_id), PRIMARY KEY(assertion_id,mapping_id));
        CREATE TABLE pair_summary(record_id TEXT PRIMARY KEY, coverage TEXT NOT NULL, detail TEXT NOT NULL);
        CREATE TABLE laterality(observation_id TEXT PRIMARY KEY, person_id TEXT NOT NULL REFERENCES persons(person_id), detail TEXT NOT NULL);
        CREATE TABLE mechanism(evidence_id TEXT PRIMARY KEY, gene TEXT NOT NULL, mechanism_code TEXT NOT NULL,
            gene_role TEXT NOT NULL, human_disease_mechanism TEXT NOT NULL, specific_chd_link TEXT NOT NULL,
            annotation_provenance TEXT NOT NULL, detail TEXT NOT NULL);
        CREATE TABLE laterality_mapping(observation_id TEXT NOT NULL REFERENCES laterality(observation_id),
            mapping_id INTEGER NOT NULL REFERENCES mapping(mapping_id), PRIMARY KEY(observation_id,mapping_id));
        CREATE VIEW phenotype_retrieval AS SELECT a.assertion_id,a.observation_id,a.person_id,m.term_id,m.relation
            FROM assertions a JOIN assertion_mapping am USING(assertion_id) JOIN mapping m USING(mapping_id);
        CREATE VIEW domain_retrieval AS SELECT d.domain,o.observation_id,o.person_id FROM domains d JOIN observation o USING(observation_id);
        CREATE VIEW pair_people AS SELECT DISTINCT l.record_id,p.person_id,p.family_id,p.gene,p.laterality_status
            FROM links l JOIN persons p USING(person_id) WHERE l.record_id<>'';
        CREATE VIEW laterality_retrieval AS SELECT l.observation_id,l.person_id,m.term_id,m.relation
            FROM laterality l JOIN laterality_mapping lm USING(observation_id) JOIN mapping m USING(mapping_id);
        CREATE VIEW mechanism_retrieval AS SELECT gene,mechanism_code,gene_role,human_disease_mechanism,
            specific_chd_link,annotation_provenance FROM mechanism;
        """)
        js=lambda r:json.dumps(r,ensure_ascii=False,sort_keys=True)
        db.executemany("INSERT INTO persons VALUES(?,?,?,?,?,?)",[(p["person_id"],p["family_id"],p["gene"],p["laterality_status"],p["chd_present"],js(p)) for p in data["persons"]])
        for r in data["phenotype_links"]:
            db.execute("INSERT OR IGNORE INTO observation VALUES(?,?)",(r["observation_id"],r["person_id"]))
            db.execute("INSERT INTO links VALUES(?,?,?,?,?,?)",(r["link_id"],r["observation_id"],r["person_id"],r["record_id"],r["counting_role"],js(r)))
        for r in data["source_assertions"]:
            db.execute("INSERT INTO assertions VALUES(?,?,?,?,?)",(r["assertion_id"],r["observation_id"],r["person_id"],r["subject"],js(r)))
            for domain in r["domain_codes"].split(";"):
                if domain: db.execute("INSERT OR IGNORE INTO domains VALUES(?,?)",(r["observation_id"],domain))
        for i,r in enumerate(data["term_map"],1):
            db.execute("INSERT INTO mapping VALUES(?,?,?,?,?,?,?,?)",(i,r["axis"],r["subject"],r["system"],r["id"],r["relation"],r["policy"],js(r)))
        db.execute("""INSERT INTO assertion_mapping SELECT a.assertion_id,m.mapping_id FROM assertions a JOIN mapping m
          ON a.subject=m.subject WHERE m.axis='phenotype' AND m.policy IN ('explicit_exact','explicit_broad')""")
        db.executemany("INSERT INTO pair_summary VALUES(?,?,?)",[(r["record_id"],r["coverage_status"],js(r)) for r in data["pair_summary"]])
        db.executemany("INSERT INTO laterality VALUES(?,?,?)",[(r["observation_id"],r["person_id"],js(r)) for r in data["laterality_observations"]])
        for r in data["laterality_observations"]:
            # Recorded position, explicit negatives, and silence are not positive abnormalities.
            if r["polarity"]=="positive" and r["mapping_subject"]:
                db.execute("""INSERT INTO laterality_mapping SELECT ?,mapping_id FROM mapping
                    WHERE axis='laterality' AND subject=? AND policy IN ('explicit_exact','explicit_broad')""",
                    (r["observation_id"],r["mapping_subject"]))
        db.executemany("INSERT INTO mechanism VALUES(?,?,?,?,?,?,?,?)",[(r["evidence_id"],r["gene"],r["mechanism_code"],r["gene_role"],
            r["human_disease_mechanism"],r["specific_chd_link"],r["annotation_provenance"],js(r)) for r in data["mechanism_evidence"]])
        require(not db.execute("PRAGMA foreign_key_check").fetchall(),"foreign key violation")
        require(db.execute("PRAGMA integrity_check").fetchone()[0]=="ok","SQLite integrity failure")

def regress(db, data):
    """Execute retrieval against the imported database, not against the original TSV."""
    checks=collections.Counter()
    with sqlite3.connect(db) as c:
        for a in data["source_assertions"]:
            terms={r[0] for r in c.execute("SELECT term_id FROM phenotype_retrieval WHERE assertion_id=?",(a["assertion_id"],))}
            subject=a["subject"]
            if subject=="DORV with reported TGA":
                require("HP:0001719" in terms and not terms & {"HP:0001669","01.05.01","01.01.18","HP:0011658"},
                        "combined DORV/TGA unsafe retrieval")
                checks["combined_dorv"]+=1
            elif subject=="Partial AVSD":
                require("HP:0011577" in terms and not terms & {"HP:0010445","06.06.01"},"partial AVSD incorrectly expanded")
                checks["partial_avsd"]+=1
            elif subject=="Primum ASD":
                require("HP:0010445" in terms and not terms & {"HP:0011577","06.06.01"},"primum incorrectly expanded")
                domains={r[0] for r in c.execute("SELECT domain FROM domain_retrieval WHERE observation_id=?",(a["observation_id"],))}
                require({"A03","A04"}<=domains,"missing dual domain")
                require(c.execute("SELECT COUNT(DISTINCT observation_id) FROM domain_retrieval WHERE observation_id=? AND domain IN ('A03','A04')",(a["observation_id"],)).fetchone()[0]==1,"double count")
                checks["primum"]+=1
            elif subject=="Pulmonary stenosis, site unspecified":
                require(terms=={"HP:0001642"},"unspecified pulmonary stenosis inferred subtype")
                require(c.execute("SELECT domain FROM domain_retrieval WHERE observation_id=?",(a["observation_id"],)).fetchall()==[("A12",)],"NOS wrong domain")
                checks["pulmonary_nos"]+=1
            elif subject=="Pulmonary valve stenosis, stated":
                require("HP:0034350" in terms,"explicit valve mapping lost")
                checks["pulmonary_valvar"]+=1
            require("UBERON:0005989" not in terms and "UBERON:0011820" not in terms,"anatomical region treated as exact phenotype")
        checks["all_assertions_region_guard"]=len(data["source_assertions"])
        for r in data["pair_summary"]:
            people=c.execute("SELECT person_id,family_id,laterality_status FROM pair_people WHERE record_id=?",(r["record_id"],)).fetchall()
            ids={x[0] for x in people}
            require(len({x[1] for x in people})==r["families"],"staged family count mismatch")
            for state,key in STATES.items():
                matched=[x for x in people if x[2]==state]
                require(len(matched)==r["people_"+key] and len({x[1] for x in matched})==r["families_"+key],
                        "staged laterality summary mismatch")
            require(ids==set(r["person_ids"].split(";")), "staged row count mismatch")
            checks["pair_counts"]+=1
        for o in data["laterality_observations"]:
            mappings=c.execute("SELECT term_id FROM laterality_retrieval WHERE observation_id=?",(o["observation_id"],)).fetchall()
            if o["polarity"]!="positive":
                require(not mappings,"negative or recorded-only laterality became positive")
                checks["laterality_nonpositive_guard"]+=1
        require(c.execute("SELECT COUNT(*) FROM mechanism_retrieval").fetchone()[0]==len(data["mechanism_evidence"]),
                "mechanism evidence row loss")
        checks["mechanism_scope_preserved"]=len(data["mechanism_evidence"])
        return dict(checks)

def main():
    ap=argparse.ArgumentParser(__doc__)
    ap.add_argument("--input",type=Path,required=True)
    ap.add_argument("--manifest",type=Path,required=True,help="private JSON: checksums, parent links, source-specific overrides")
    ap.add_argument("--authorities",type=Path,required=True)
    ap.add_argument("--output",type=Path,required=True)
    args=ap.parse_args()
    require(not args.output.exists(),"output directory must not exist")
    config=json.loads(args.manifest.read_text())
    data=read_frozen(args.input,config["sha256"])
    authority=check_authorities(data,args.authorities)
    revised=derive(data,config,authority)
    args.output.mkdir(parents=True)
    p=args.output/"pilot_v2.1.json"
    p.write_text(json.dumps(revised,ensure_ascii=False,indent=2)+"\n")
    for name in (*TABLES,"source_assertions"):
        rows=revised[name]
        if rows:
            with (args.output/(name+"_v2.1.tsv")).open("w",newline="",encoding="utf-8") as f:
                fields=list(dict.fromkeys(k for r in rows for k in r))
                w=csv.DictWriter(f,fieldnames=fields,delimiter="\t",lineterminator="\n")
                w.writeheader(); w.writerows(rows)
    database=args.output/"staging.sqlite"
    make_db(revised,database)
    checks=regress(database,revised)
    audit={"status":"staging_pass","production_import":False,"source_sha256":config["sha256"],
           "manifest_sha256":sha(args.manifest), "authority":authority, "counts":{t:len(revised[t]) for t in (*TABLES,"source_assertions")},
           "coverage":dict(collections.Counter(r["coverage_status"] for r in revised["pair_summary"])),
           "regression_checks":checks, "limitations":revised["limitations"]}
    (args.output/"audit.json").write_text(json.dumps(audit,indent=2)+"\n")
    (args.output/"SHA256SUMS.txt").write_text("".join(f"{sha(f)}  {f.name}\n" for f in sorted(args.output.iterdir())))
    print(json.dumps(audit,indent=2))
if __name__=="__main__":
    main()
