"""Synthetic guard fixtures; no patient or source-pilot data are checked in."""
import importlib.util
from pathlib import Path
import tempfile
import sqlite3
import unittest

SCRIPT=Path(__file__).resolve().parents[2]/"scripts/phenotypes/classification/stage_pilot.py"
spec=importlib.util.spec_from_file_location("stage_pilot",SCRIPT)
stage=importlib.util.module_from_spec(spec)
spec.loader.exec_module(stage)

def term(subject, ident, relation, status="verified", axis="phenotype", system="HP"):
    return dict(axis=axis,code="",subject=subject,system=system,id=ident,label="fixture",
                release="fixture",relation=relation,status=status,note="")

class StageTest(unittest.TestCase):
    def test_actual_staging_queries(self):
        # Each independent synthetic patient has one observation. No exact clinical inference from
        # disjunctive mappings, qualified maps, anatomical regions, or an annotation.
        rows=[
            term(stage.COMBINED,"HP:0010445","exactMatch"),
            term(stage.COMBINED,"HP:0011577","closeMatch"),
            term(stage.COMBINED,"06.06.01","exactMatch","needs_pdf_check",system="IPCCC"),
            term("DORV with reported TGA","HP:0001719","broadMatch"),
            term("TGA","HP:0001669","exactMatch"),
            term("Pulmonary stenosis, site unspecified","HP:0001642","exactMatch"),
            term("Pulmonary stenosis, site unspecified","09.05.04","noMatch","open",system="IPCCC"),
            term("Pulmonary valve stenosis, stated","HP:0034350","closeMatch","open"),
            term("Atrioventricular junction and valves","UBERON:0005989","relatedMatch","open","anatomy_domain","UBERON"),
            term("Atrioventricular junction and valves","UBERON:0011820","closeMatch","verified","anatomy_domain","UBERON"),
            term("No laterality defect, as reported","","noMatch","open","laterality",""),
        ]
        subjects=[("Partial AVSD","A04"),("Primum ASD","A03;A04"),
                  ("DORV with reported TGA","A07"),("Pulmonary stenosis, site unspecified","A12"),
                  ("Pulmonary valve stenosis, stated","A08"),("TGA","A07")]
        data=dict(term_map=stage.derive_map(rows),persons=[],phenotype_links=[],source_assertions=[],
                  pair_summary=[],laterality_observations=[],mechanism_evidence=[])
        for i,(subject,domains) in enumerate(subjects,1):
            pid,oid=f"synthetic-person-{i}",f"synthetic-observation-{i}"
            person=dict(person_id=pid,family_id=f"synthetic-family-{i}",gene="SYNTHETIC",
                        laterality_status="negative_as_reported",chd_present="yes")
            data["persons"].append(person)
            data["phenotype_links"].append(dict(link_id=oid,observation_id=oid,person_id=pid,record_id="",counting_role="pilot_only"))
            data["source_assertions"].append(dict(assertion_id=oid,observation_id=oid,person_id=pid,subject=subject,domain_codes=domains))
            data["laterality_observations"].append(dict(observation_id=f"lat{i}",person_id=pid,polarity="negative",
                                                              mapping_subject="No laterality defect, as reported"))
        with tempfile.TemporaryDirectory() as tmp:
            db=Path(tmp)/"staging.sqlite"
            stage.make_db(data,db)
            stage.regress(db,data)
            with sqlite3.connect(db) as c:
                def terms(i): return {x[0] for x in c.execute("SELECT term_id FROM phenotype_retrieval WHERE observation_id=?",(f"synthetic-observation-{i}",))}
                self.assertEqual(terms(1),{"HP:0011577"})
                self.assertEqual(terms(2),{"HP:0010445"})
                self.assertEqual(terms(3),{"HP:0001719"})
                self.assertEqual(terms(4),{"HP:0001642"})
                self.assertEqual(terms(5),{"HP:0034350"})
                self.assertEqual(terms(6),{"HP:0001669"})
                self.assertEqual(c.execute("SELECT COUNT(*) FROM laterality_retrieval").fetchone()[0],0)
                self.assertEqual(c.execute("SELECT COUNT(*) FROM pair_people").fetchone()[0],0)

    def test_manifest_rejects_changed_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory=Path(tmp)
            names=["pilot_v2.json",*(t+"_v2.tsv" for t in stage.TABLES)]
            for name in names: (directory/name).write_text("fixture")
            hashes={name:stage.sha(directory/name) for name in names}
            (directory/"pilot_v2.json").write_text("modified")
            with self.assertRaisesRegex(ValueError,"hash mismatch"):
                stage.read_frozen(directory,hashes)

if __name__=="__main__":
    unittest.main()
