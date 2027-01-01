"""Synthetic expanded staging tests; no real patient/case data."""
import copy
import json
from pathlib import Path
import sqlite3
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"scripts/phenotypes/classification"))
import accepted_record_registry as mod

class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.db.executescript("""
            CREATE TABLE pair_summary(record_id TEXT PRIMARY KEY,coverage TEXT,detail TEXT);
            CREATE TABLE links(record_id TEXT,person_id TEXT);
            CREATE TABLE persons(person_id TEXT PRIMARY KEY,family_id TEXT);
            CREATE VIEW pair_people AS SELECT DISTINCT l.record_id,l.person_id,p.family_id FROM links l JOIN persons p USING(person_id);
            CREATE TABLE central_coverage_review(record_id TEXT,unit TEXT,detail TEXT);
        """)
        self.db.execute("INSERT INTO pair_summary VALUES(?,?,?)",
                        ("CHD-R-1","partial",json.dumps(dict(gene="SYNTH",people=2,families=1))))
        self.db.executemany("INSERT INTO persons VALUES(?,?)",[("p1","f1"),("p2","f1")])
        self.db.executemany("INSERT INTO links VALUES(?,?)",[("CHD-R-1","p1"),("CHD-R-1","p2"),("CHD-R-1","p1")])
        self.db.execute("INSERT INTO central_coverage_review VALUES(?,?,?)",("CHD-R-1","families",json.dumps(
            dict(record_id="CHD-R-1",unit="families",numerator=1,denominator=3))))
        common={"Gene":"SYNTH","CHD disease / phenotype":"synthetic phenotype","HPO assignment":"HP:0006695 test label",
                "UBERON assignment":None,"Decision":"Accept","url":"https://example.org/record"}
        self.central=[dict(common,**{"Review ID":1,"Manual Review":"Y","Genetic evidence":"Uncertain",
                      "Case-level genetic support":"Uncertain throughout","Cardiac feature evidence":"Same-family recurrence",
                      "Review provenance":"Independent primary review","External source provenance":None}),
                      dict(common,**{"Review ID":2,"Manual Review":"N","Genetic evidence":"Not assessed",
                      "Case-level genetic support":"Not assessed","Cardiac feature evidence":"Externally curated annotation",
                      "Review provenance":"External annotation; independent review deferred",
                      "External source provenance":"Synthetic source record refers to an externally reported person (not independently reviewed)."})]
        self.ids=["CHD-R-1","CHD-R-2"]
    def tearDown(self):self.db.close()
    def test_same_gene_external_never_acquires_patient(self):
        before=self.db.execute("SELECT * FROM pair_people").fetchall()
        mod.add_registry(self.db,self.central,self.ids)
        self.assertEqual(before,self.db.execute("SELECT * FROM pair_people").fetchall())
        rows=self.db.execute("SELECT record_id,reviewed_people,reviewed_families,total_reported_people,total_reported_families,laterality_assessment FROM record_patient_coverage ORDER BY record_id").fetchall()
        self.assertEqual(rows,[("CHD-R-1",2,1,None,3,"case_level_records_available"),("CHD-R-2",0,0,None,None,"not_assessed")])
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM record_annotation_retrieval WHERE term_id='HP:0006695'").fetchone()[0],2)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM pair_people WHERE record_id='CHD-R-2'").fetchone()[0],0)
    def test_no_external_promotion(self):
        for field,value in [("Genetic evidence","Supports attribution"),("Case-level genetic support","All supported"),
                            ("Review provenance",None),("External source provenance",None),("Cardiac feature evidence","Single case")]:
            d=copy.deepcopy(self.central);d[1][field]=value
            with self.assertRaises(ValueError):mod.add_registry(self.db,d,self.ids)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM sqlite_master WHERE name='accepted_record_registry'").fetchone()[0],0)
    def test_forbid_external_link_and_coverage(self):
        self.db.execute("INSERT INTO links VALUES('CHD-R-2','p1')")
        with self.assertRaisesRegex(ValueError,"case links"):mod.add_registry(self.db,self.central,self.ids)
        self.db.execute("DELETE FROM links WHERE record_id='CHD-R-2'")
        self.db.execute("INSERT INTO central_coverage_review VALUES('CHD-R-2','people','{}')")
        with self.assertRaisesRegex(ValueError,"external"):mod.add_registry(self.db,self.central,self.ids)
    def test_scope_and_count_mismatch(self):
        with self.assertRaisesRegex(ValueError,"batch scope"):mod.add_registry(self.db,self.central,self.ids[:1])
        self.db.execute("INSERT INTO persons VALUES('p3','f2')")
        self.db.execute("INSERT INTO links VALUES('CHD-R-1','p3')")
        with self.assertRaisesRegex(ValueError,"case counts"):mod.add_registry(self.db,self.central,self.ids)
    def test_no_hierarchy_or_ambiguous_annotation_guess(self):
        self.assertIsNone(mod.recorded_hpo_id("HP:0006695 or HP:0011577"))
        self.assertIsNone(mod.recorded_hpo_id("Unmapped; reference HP:0006695"))
        self.assertEqual(mod.recorded_hpo_id("HP:0006695 broad parent only"),"HP:0006695")

if __name__=="__main__":unittest.main()
