#!/usr/bin/env python3
"""Candidate staging hardening. Review lock must be obtained independently, never self-generated at runtime."""
import argparse
import collections
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import stage_pilot_v23 as v23

v22=v23.v22
v21=v23.v21
require=v21.require

# Explicit versioned row-scope routes, not hierarchy traversal. For accepted
# combination rows the broad DORV identifier is insufficient by itself.
ROW_SCOPE={
    "HP:0001669": {"TGA"},
    "HP:0001719": {"DORV","DORV with reported TGA"},
    "combined-DORV-TGA": {"DORV with reported TGA"},
    "HP:0001642": {"Pulmonary stenosis, site unspecified","Pulmonary valve stenosis, stated"},
    "HP:0006695": {"AVSD, type not given","Partial AVSD","Complete unbalanced AV canal"},
    "HP:0011577": {"Partial AVSD"},
    "HP:0001647": {"Bicuspid aortic valve"},
    "HP:0005301": {"Persistent left SVC","Bilateral SVC"},
    "HP:0010773": {"Partial anomalous pulmonary venous return"},
    "HP:0011571": {"Parachute mitral valve"},
    "HP:0011643": {"Unroofed coronary sinus"},
}
REQUIRED_QUERIES={
    ("phenotype","HP:0006695"),("phenotype","HP:0005301"),("laterality","HP:0001651"),
    ("phenotype","HP:0001669"),("phenotype","HP:0001719"),("phenotype","HP:0034350"),
    ("phenotype","HP:0001642"),("phenotype","HP:0011577"),("phenotype","HP:0010445"),
}
ORIENTATIONS={"not_stated","intrinsic_orientation_documented","secondary_displacement","unresolved"}
def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()

def load_bound(manifest_path, lock_path, central_path, expected_lock_sha):
    require(v21.sha(lock_path)==expected_lock_sha,"independent review-lock hash mismatch")
    lock=json.loads(lock_path.read_text())
    require(v21.sha(manifest_path)==lock["manifest_sha256"],"manifest not bound to review lock")
    require(v21.sha(central_path)==lock["central_export_sha256"],"central export not bound to review lock")
    require(lock["review_state"] in {"candidate_agent_a","independent_review_recorded"}
            and lock["review_locator"] and lock["prepared_by"],"review provenance missing")
    if lock["review_state"]=="independent_review_recorded":
        require(lock.get("reviewed_by") and lock["reviewed_by"]!=lock["prepared_by"],
                "independent reviewer required")
    # This is a hash binding, not cryptographic authentication of an agent identity.
    return json.loads(manifest_path.read_text()),lock,json.loads(central_path.read_text())

def validate_lock(data, config, lock):
    require(set(lock["source_table_digests"])==set(v21.TABLES),"all source tables must be covered")
    for name,sha in lock["source_table_digests"].items():
        require(digest(data[name])==sha,f"full source table contract mismatch: {name}")
    q=config["search_policy"]["expected_queries"]
    keys=[(r["axis"],r["term_id"]) for r in q]
    require(len(set(keys))==len(keys) and REQUIRED_QUERIES<=set(keys),"mandatory expected search missing or duplicated")
    require(q==lock["expected_queries"],"expected queries disagree with review lock")
    require(all(isinstance(r["families"],int) and isinstance(r["people"],list) and
                isinstance(r["original_people"],list) for r in q),"malformed query expectation")

def scope_key(row):
    name=row["CHD disease / phenotype"].lower()
    if "double outlet right ventricle with reported transposition" in name:
        return "combined-DORV-TGA"
    return row["HPO assignment"].split()[0]

def validate_central(staged, central, lock):
    rows={"CHD-R-"+str(r["Review ID"]):r for r in central}
    require(len(rows)==len(central),"duplicate central record")
    summaries=v21.index(staged["pair_summary"],"record_id")
    require(set(rows)==set(summaries)==set(lock["central_rules"]),"central coverage set mismatch")
    assertions=collections.defaultdict(list)
    for a in staged["source_assertions"]:assertions[a["observation_id"]].append(a)
    for link in staged["phenotype_links"]:
        rid=link["record_id"]
        if not rid:continue
        row=rows[rid]; rule=lock["central_rules"][rid]
        require(row["Decision"]=="Accept" and row["Manual Review"]=="Y"
                and row["Gene"]==summaries[rid]["gene"],"accepted record scope mismatch")
        key=scope_key(row)
        require(key in ROW_SCOPE and rule["scope_key"]==key and rule["central_label"]==row["CHD disease / phenotype"],
                "unreviewed central phenotype scope")
        # Link's original indexed observation must itself support the accepted
        # row. A parent-class label cannot launder a misclassified child.
        subjects={a["subject"] for a in assertions[link["observation_id"]] if a["person_id"]==link["person_id"]}
        require(subjects & ROW_SCOPE[key],f"source assertion incompatible with accepted row {rid}")
        if link["mapping_subject"]=="Pulmonary valve stenosis, stated":
            require(link["source_wording"].strip().lower() not in {"ps","pulmonary stenosis","pulmonic stenosis"},
                    "valvar refinement from source-unspecified stenosis")
        require(link["mapping_subject"] in ROW_SCOPE[key] or
                (key=="HP:0011577" and link["mapping_subject"]=="Primum ASD" and "Partial AVSD" in subjects),
                f"link label incompatible with accepted row {rid}")
    coverage={(r["record_id"],r["unit"]):r for r in staged["coverage"]}
    require(len(coverage)==len(staged["coverage"]),"duplicate typed coverage")
    expected={}
    for rid,rule in lock["central_rules"].items():
        row=rows[rid];s=summaries[rid]
        require(rule["central_url"]==row["url"] and rule["coverage_locator"],"central denominator provenance missing")
        totals=rule["totals"]
        require(totals and set(totals)<={"people","families"} and all(type(n)==int and n>=0 for n in totals.values()),
                "invalid reviewed central denominator")
        for unit,total in totals.items():
            require(s[unit]<=total,"central denominator below staged count")
            expected[(rid,unit)]=(s[unit],total)
        complete=all(s[u]==n for u,n in totals.items()) and set(totals)=={"people","families"}
        require(s["coverage_status"]==("complete" if complete else "partial"),"coverage status disagrees with reviewed central totals")
        old=s["coverage_of_accepted_row"]
        if not complete:
            match=re.fullmatch(r"partial: (\d+) of (\d+)(?: (people|families))?",old)
            require(match is not None,"unparseable historical coverage")
            unit=match[3] or rule["legacy_unit"]
            require(unit in totals and (int(match[1]),int(match[2]))==expected[(rid,unit)],
                    "historical coverage count disagrees with reviewed units")
    require(set(coverage)==set(expected),"typed coverage units disagree with central totals")
    for key,(n,total) in expected.items():
        require((coverage[key]["numerator"],coverage[key]["denominator"])==(n,total),
                "typed coverage disagrees with reviewed central totals")
    return [{"record_id":rid,"central_label":rows[rid]["CHD disease / phenotype"],"scope_key":rule["scope_key"],
             "central_url":rows[rid]["url"],"unit":unit,"numerator":summaries[rid][unit],"denominator":total,
             "coverage_locator":rule["coverage_locator"],"genetic_evidence":rows[rid]["Genetic evidence"],
             "manual_review":rows[rid]["Manual Review"]}
            for rid,rule in lock["central_rules"].items() for unit,total in rule["totals"].items()]

def orientation_review(staged, lock):
    people=v21.index(staged["persons"],"person_id")
    rows=v21.index(staged["laterality_observations"],"observation_id")
    # Candidate sensitivity: any textual dextrocardia/dextroposition or assigned
    # subject is surfaced. This is a flag for source review, not NLP diagnosis.
    candidates={k for k,o in rows.items() if re.search(r"dextrocard|dextroposit",o["source_wording"]+" "+o["mapping_subject"],re.I)}
    reviews=v21.index(lock["orientation_review"],"observation_id")
    require(set(reviews)==candidates,"unreviewed or missing cardiac orientation candidate")
    out=[]
    for k,review in reviews.items():
        o=rows[k]
        require(review["orientation"] in ORIENTATIONS and review["source_wording"]==o["source_wording"]
                and review["person_id"]==o["person_id"] and review["locator"],"orientation review mismatch")
        route=(review["orientation"]=="not_stated" and o["polarity"]=="positive" and
               o["compartment"]=="cardiac position" and o["mapping_subject"]=="Dextrocardia" and
               re.search(r"\bdextrocardia\b",o["source_wording"],re.I) is not None and
               not re.search(r"dextroposition|secondary displacement",o["source_wording"],re.I))
        require(review["disposition"]==("close_match" if route else "reviewed_unrouted"),"orientation disposition inconsistent")
        if not route:require(review.get("reason"),"unrouted candidate requires reason")
        out.append(dict(review))
    # A positive/negative scope conflict is not repaired by changing the label.
    for o in rows.values():
        p=people[o["person_id"]]
        if o["compartment"] in {"abdominal","extracardiac","thoracic"} and o["polarity"]=="positive":
            require(p["extracardiac_scope"] not in {"normal","negative as reported","not stated","unknown"},
                    "positive laterality observation contradicts person scope")
        if o["compartment"]=="extracardiac" and o["polarity"]=="negative":
            other_positive=any(x["person_id"]==o["person_id"] and x["polarity"]=="positive"
                               and x["compartment"] in {"extracardiac","abdominal","thoracic"}
                               for x in rows.values())
            require(other_positive or p["extracardiac_scope"]=="negative as reported",
                    "reported negative scope inconsistent; not comprehensive normality")
    return out

def reviewed_search_links(staged, policy, orientations):
    # Preserve v2.3 predicate for other routes. For dextrocardia, use structured
    # source review and approved link metadata rather than exact sentence/note.
    obs=v21.index(staged["source_assertions"],"assertion_id")
    lat=v21.index(staged["laterality_observations"],"observation_id")
    orientations=v21.index(orientations,"observation_id")
    require(policy["approval"] and policy["approval_locator"],"missing search approval")
    seen=set();out=[]
    for item in policy["reviewed_links"]:
        axis,sid=item["axis"],item["source_id"]
        require(axis in {"phenotype","laterality"} and (axis,sid) not in seen,"duplicate or unknown search source")
        seen.add((axis,sid));s=(obs if axis=="phenotype" else lat)[sid]
        subject=s["subject"] if axis=="phenotype" else s["mapping_subject"]
        require((axis,subject) in v23.ROUTES,"route not approved")
        term,label,rel=v23.ROUTES[axis,subject]
        require(item["subject"]==subject and item["term_id"]==term and item["relation"]==rel and
                item["source_wording"]==s["source_wording"] and item["person_id"]==s["person_id"]
                and item["review_locator"],"reviewed search source mismatch")
        if axis=="laterality":require(orientations[sid]["disposition"]=="close_match","unrouted orientation not searchable")
        require(any(m["id"]==term and m["system"]=="HP" and m["label"]==label for m in staged["term_map"]),
                "target label absent from checked pinned map")
        out.append(dict(item,label=label,system="HP",release=v21.PINS["HP"][0],authority_sha256=v21.PINS["HP"][1],
                        policy="search_only",approval_locator=policy["approval_locator"],observation_id=s["observation_id"]))
    expected={("phenotype",k) for k,a in obs.items() if ("phenotype",a["subject"]) in v23.ROUTES}
    expected|={("laterality",k) for k,a in orientations.items() if a["disposition"]=="close_match"}
    require(seen==expected,"reviewed eligible search source missing or extra")
    return out

def derive(data,config,authority,review_dir,central,lock):
    validate_lock(data,config,lock)
    r=v22.derive(data,config,authority,review_dir)
    r["central_coverage_review"]=validate_central(r,central,lock)
    r["orientation_review"]=orientation_review(r,lock)
    r["search_only_links"]=reviewed_search_links(r,config["search_policy"],r["orientation_review"])
    r["version"]="pilot_v2.4"
    r["status"]="staging_candidate_not_production" if lock["review_state"]=="candidate_agent_a" else "staging_review_recorded_not_production"
    r["review_provenance_corrections"]={
        "IPCCC":"Agent A checked pinned PDF and meanings; Agent B relied on that reading, not an independent PDF verification.",
        "non_GO_PMID":"The literal none in original non-GO source table means not recorded, not absence of a PMID.",
        "coverage":"Use typed central_coverage_review; historical text retained only for provenance."}
    r["limitations"]=["External review-lock digest must be obtained from independently recorded review, not the input bundle alone.",
                      "This replay is fixed-pilot staging only; production or historical backfill requires separate authorization.",
                      "GO annotation evidence is dated, not release-pinned."]
    return r

def main():
    p=argparse.ArgumentParser(__doc__)
    for n in ("input","manifest","authorities","agentb-review","central-export","review-lock","output"):
        p.add_argument("--"+n,type=Path,required=True)
    p.add_argument("--review-lock-sha256",required=True,help="Independently recorded digest, not calculated from supplied lock at runtime")
    a=p.parse_args()
    require(not a.output.exists(),"output already exists")
    config,lock,central=load_bound(a.manifest,a.review_lock,a.central_export,a.review_lock_sha256)
    source=v21.read_frozen(a.input,config["sha256"])
    authority=v21.check_authorities(source,a.authorities)
    r=derive(source,config,authority,a.agentb_review,central,lock)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".v24-stage-",dir=a.output.parent) as td:
        path=Path(td)/"complete";path.mkdir()
        (path/"pilot_v2.4.json").write_text(json.dumps(r,ensure_ascii=False,indent=2)+"\n")
        for name in (*v21.TABLES,"source_assertions","coverage","go_annotation_records","non_go_evidence_sources","search_only_links","central_coverage_review","orientation_review"):
            rows=r[name]
            if not rows:continue
            with (path/(name+"_v2.4.tsv")).open("w",encoding="utf-8",newline="") as f:
                w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for row in rows for k in row)),delimiter="\t",lineterminator="\n")
                w.writeheader();w.writerows(rows)
        db=path/"staging.sqlite"
        checks=v22.make_db(r,db);v23.add_search_views(r,db)
        with sqlite3.connect(db) as c:
            c.execute("PRAGMA foreign_keys=ON")
            c.execute("CREATE TABLE central_coverage_review(record_id TEXT REFERENCES pair_summary(record_id), unit TEXT, detail TEXT, PRIMARY KEY(record_id,unit))")
            c.executemany("INSERT INTO central_coverage_review VALUES(?,?,?)",[(x["record_id"],x["unit"],json.dumps(x,sort_keys=True)) for x in r["central_coverage_review"]])
            c.execute("CREATE TABLE orientation_review(observation_id TEXT PRIMARY KEY REFERENCES laterality(observation_id), disposition TEXT, detail TEXT)")
            c.executemany("INSERT INTO orientation_review VALUES(?,?,?)",[(x["observation_id"],x["disposition"],json.dumps(x,sort_keys=True)) for x in r["orientation_review"]])
            require(not c.execute("PRAGMA foreign_key_check").fetchall(),"foreign key integrity failure")
            require(c.execute("PRAGMA integrity_check").fetchone()[0]=="ok","database integrity failure")
        queries=v23.regression(db,config["search_policy"]["expected_queries"])
        audit={"status":r["status"],"production_import":False,"checks":checks,"search_regression":queries,
               "lock_sha256":a.review_lock_sha256,"manifest_sha256":lock["manifest_sha256"],
               "central_export_sha256":lock["central_export_sha256"],"review_state":lock["review_state"],
               "central_coverage_rows":len(r["central_coverage_review"]),"orientation_review_rows":len(r["orientation_review"]),
               "unrouted_orientation_candidates":[x["observation_id"] for x in r["orientation_review"] if x["disposition"]=="reviewed_unrouted"],
               "authority":authority,"go_provenance":r["go_provenance"]}
        (path/"audit.json").write_text(json.dumps(audit,indent=2)+"\n")
        (path/"SHA256SUMS.txt").write_text("".join(f"{v21.sha(f)}  {f.name}\n" for f in sorted(path.iterdir())))
        require(not a.output.exists(),"output appeared during staging")
        os.rename(path,a.output)
    print(json.dumps(audit,indent=2))

if __name__=="__main__":main()
