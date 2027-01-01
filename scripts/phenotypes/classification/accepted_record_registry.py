"""Add a record-level registry to an already validated local staging copy.

An adopted external annotation is an accepted pair, not an independently
reviewed clinical case. The three-axis case importer remains separate.
No network, production connection, grade inference, or ontology traversal.
"""
import json
import re
import sqlite3

EXTERNAL_STATE = "external_annotation_independent_review_deferred"
MANUAL_STATE = "independent_primary_review"

def require(condition, message):
    if not condition:
        raise ValueError(message)

def record_key(row):
    number = row["Review ID"]
    require(type(number) is int and number > 0,"invalid central review ID")
    return f"CHD-R-{number}"

def recorded_hpo_id(value):
    """Expose a single leading recorded HPO token, not a semantic exact match."""
    value=value or ""
    ids=re.findall(r"\bHP:\d{7}\b",value)
    return ids[0] if len(ids)==1 and value.startswith(ids[0]) else None

def build_registry(db, central_rows, expected_ids):
    """Derive registry only after independent central export/lock verification.

    expected_ids must be the exact batch IDs from that separate reviewed
    authority. This function neither creates nor certifies the authority.
    Requires validated v2.4 manual staging tables and views; no external
    pair_summary, case link or coverage row may be present.
    """
    central={record_key(r):r for r in central_rows}
    require(len(central)==len(central_rows),"duplicate central record")
    require(len(set(expected_ids))==len(expected_ids) and set(central)==set(expected_ids),
            "central registry differs from reviewed batch scope")
    require(all(r["Decision"]=="Accept" and r["Manual Review"] in {"Y","N"}
                and r["Gene"] and r["CHD disease / phenotype"] and r["url"] for r in central_rows),
            "not an accepted central record or required identity missing")
    manual={k for k,r in central.items() if r["Manual Review"]=="Y"}
    external=set(central)-manual
    summaries={r[0]:(r[1],json.loads(r[2])) for r in db.execute("SELECT record_id,coverage,detail FROM pair_summary")}
    require(set(summaries)==manual,"manual summaries not exactly the reviewed manual records")
    links={r[0] for r in db.execute("SELECT DISTINCT record_id FROM links WHERE record_id<>''")}
    require(links==manual,"case links do not match manual records; external case inference prohibited")
    coverage={}
    for k,u,detail in db.execute("SELECT record_id,unit,detail FROM central_coverage_review"):
        require(k in manual and u in {"people","families"} and (k,u) not in coverage,
                "external, duplicate or unrecognized coverage row")
        x=json.loads(detail)
        require(x["record_id"]==k and x["unit"]==u and
                type(x["numerator"]) is int and type(x["denominator"]) is int
                and 0<=x["numerator"]<=x["denominator"],"invalid reviewed typed coverage")
        coverage[k,u]=x
    out=[]
    for k,row in sorted(central.items(),key=lambda x:x[1]["Review ID"]):
        ext=k in external
        if ext:
            require(row["Review provenance"]=="External annotation; independent review deferred"
                    and row["Cardiac feature evidence"]=="Externally curated annotation"
                    and row["Genetic evidence"]=="Not assessed"
                    and row["Case-level genetic support"]=="Not assessed"
                    and row["External source provenance"],
                    "external row missing deferred-review provenance or contains a changed evidence grade")
            status=EXTERNAL_STATE
            cov="not_assessed"
            np=nf=0
            total_p=total_f=None
            lat="not_assessed"
        else:
            cov,summary=summaries[k]
            require(cov in {"complete","partial"} and summary["gene"]==row["Gene"],
                    "manual coverage or gene mismatch")
            np,nf=db.execute("SELECT COUNT(DISTINCT person_id),COUNT(DISTINCT family_id) FROM pair_people WHERE record_id=?",(k,)).fetchone()
            require(np>0 and nf>0 and np==summary["people"] and nf==summary["families"],
                    "manual case counts disagree with reviewed summary")
            counts={"people":np,"families":nf}
            typed={u:coverage[k,u] for u in counts if (k,u) in coverage}
            require(typed and all(x["numerator"]==counts[u] for u,x in typed.items()),
                    "missing or mismatched typed manual coverage")
            total_p=typed["people"]["denominator"] if "people" in typed else None
            total_f=typed["families"]["denominator"] if "families" in typed else None
            complete=(total_p==np and total_f==nf)
            require(cov==("complete" if complete else "partial"),"coverage status inconsistent with reviewed totals")
            status=MANUAL_STATE
            lat="case_level_records_available"
        out.append(dict(record_id=k,gene=row["Gene"],phenotype=row["CHD disease / phenotype"],
                        manual_review=row["Manual Review"],decision=row["Decision"],
                        genetic_evidence=row["Genetic evidence"],case_support=row["Case-level genetic support"],
                        feature_evidence=row["Cardiac feature evidence"],
                        hpo_assignment=row.get("HPO assignment"),recorded_hpo_id=recorded_hpo_id(row.get("HPO assignment")),
                        uberon_assignment=row.get("UBERON assignment"),
                        source_provenance=row.get("External source provenance"),review_provenance=row.get("Review provenance"),
                        central_url=row["url"],review_status=status,coverage_status=cov,
                        reviewed_people=np,reviewed_families=nf,total_reported_people=total_p,total_reported_families=total_f,
                        laterality_assessment=lat))
    return out

def add_registry(db, central_rows, expected_ids):
    """Atomic addition to local staging clone; old case objects unchanged."""
    rows=build_registry(db,central_rows,expected_ids)
    db.execute("SAVEPOINT record_registry")
    try:
        db.execute("""
        CREATE TABLE accepted_record_registry(
          record_id TEXT PRIMARY KEY, gene TEXT NOT NULL, phenotype TEXT NOT NULL,
          manual_review TEXT NOT NULL CHECK(manual_review IN ('Y','N')),
          decision TEXT NOT NULL CHECK(decision='Accept'), genetic_evidence TEXT NOT NULL, case_support TEXT NOT NULL,
          feature_evidence TEXT NOT NULL, hpo_assignment TEXT, recorded_hpo_id TEXT,
          uberon_assignment TEXT, source_provenance TEXT, review_provenance TEXT,
          central_url TEXT NOT NULL, review_status TEXT NOT NULL, coverage_status TEXT NOT NULL,
          reviewed_people INTEGER NOT NULL, reviewed_families INTEGER NOT NULL,
          total_reported_people INTEGER, total_reported_families INTEGER, laterality_assessment TEXT NOT NULL,
          CHECK(reviewed_people>=0 AND reviewed_families>=0),
          CHECK(total_reported_people IS NULL OR total_reported_people>=reviewed_people),
          CHECK(total_reported_families IS NULL OR total_reported_families>=reviewed_families),
          CHECK((manual_review='N' AND reviewed_people=0 AND reviewed_families=0
                AND total_reported_people IS NULL AND total_reported_families IS NULL
                AND coverage_status='not_assessed' AND laterality_assessment='not_assessed'
                AND genetic_evidence='Not assessed' AND case_support='Not assessed'
                AND review_status='external_annotation_independent_review_deferred')
             OR (manual_review='Y' AND reviewed_people>0 AND reviewed_families>0
                AND coverage_status IN ('complete','partial') AND review_status='independent_primary_review'))
        )
        """)
        fields=tuple(rows[0].keys()) if rows else tuple()
        require(fields,"empty registry unsupported")
        db.executemany("INSERT INTO accepted_record_registry ("+",".join(fields)+") VALUES ("+
                       ",".join("?" for _ in fields)+")",[tuple(r[k] for k in fields) for r in rows])
        db.execute("""CREATE VIEW record_annotation_retrieval AS
             SELECT record_id,gene,phenotype,manual_review,genetic_evidence,feature_evidence,
                    recorded_hpo_id AS term_id,hpo_assignment,'as_recorded_central_annotation' AS mapping_kind,
                    review_status,central_url FROM accepted_record_registry""")
        db.execute("""CREATE VIEW record_patient_coverage AS
             SELECT record_id,gene,manual_review,review_status,coverage_status,reviewed_people,reviewed_families,
                    total_reported_people,total_reported_families,laterality_assessment
             FROM accepted_record_registry""")
        require(not db.execute("PRAGMA foreign_key_check").fetchall(),"foreign key failure")
        require(db.execute("PRAGMA integrity_check").fetchone()[0]=="ok","integrity failure")
        # All record-tier rows accounted for; only reviewed links populate the
        # person-level relation. Similar gene annotations alone cannot join.
        require(db.execute("SELECT COUNT(*) FROM accepted_record_registry").fetchone()[0]==len(expected_ids),
                "registry row count mismatch")
        require(db.execute("""SELECT COUNT(*) FROM accepted_record_registry a
                             JOIN pair_people p USING(record_id) WHERE a.manual_review='N'""").fetchone()[0]==0,
                "external annotation acquired a person")
        db.execute("RELEASE record_registry")
    except Exception:
        db.execute("ROLLBACK TO record_registry")
        db.execute("RELEASE record_registry")
        raise
    return rows
