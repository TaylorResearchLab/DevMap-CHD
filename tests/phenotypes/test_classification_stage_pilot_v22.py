"""Non-person-specific tests for staging hardening."""
from pathlib import Path
import copy
import sqlite3
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"scripts/phenotypes/classification"))
import stage_pilot_v22 as m

def contract_fixture():
    term=dict(axis="phenotype",code="",subject="TGA",system="IPCCC",id="01.05.01",label="fixture",
              relation="exactMatch",status="needs_pdf_check")
    link=dict(link_id="l",person_id="p",family_id="f",record_id="r",phenotype="combined",
              mapping_subject="DORV with reported TGA",domain_codes="A07",counting_role="index",source_wording="DORV and TGA")
    obs=dict(observation_id="o",person_id="p",compartment="whole body",polarity="negative",
             source_wording="None reported",mapping_subject="No laterality defect, as reported")
    data={"term_map":[term],"phenotype_links":[link],"laterality_observations":[obs]}
    cfg={"semantic_contract":{name:[[str(r[k]) for k in fields] for r in data[name]] for name,fields in
         (("term_map",m.MAP_FIELDS),("phenotype_links",m.LINK_FIELDS),("laterality_observations",m.OBS_FIELDS))},
         "ipccc_semantic_review":[{"signature":[str(term[k]) for k in m.MAP_FIELDS],"review_locator":"synthetic reviewed scope"}]}
    return data,cfg

class Hardened(unittest.TestCase):
    def test_contract_is_separate_and_fails_closed(self):
        d,c=contract_fixture()
        m.validate_review_contract(d,c)
        for name,key,value in [("term_map","id","01.01.04"),("phenotype_links","mapping_subject","TGA"),("term_map","status","open"),
                               ("laterality_observations","polarity","positive")]:
            altered=copy.deepcopy(d);altered[name][0][key]=value
            with self.assertRaisesRegex(ValueError,"semantic contract mismatch"):
                m.validate_review_contract(altered,c)
        bad=copy.deepcopy(c);bad["ipccc_semantic_review"]=[]
        with self.assertRaisesRegex(ValueError,"semantic review"):
            m.validate_review_contract(d,bad)

    def test_status_requires_observation_scope(self):
        p={"person_id":"p","laterality_status":"negative_as_reported"}
        m.validate_laterality([p],[{"person_id":"p","polarity":"negative"}])
        with self.assertRaisesRegex(ValueError,"negative status"):
            m.validate_laterality([p],[{"person_id":"p","polarity":"unknown"}])
        with self.assertRaisesRegex(ValueError,"negative status"):
            m.validate_laterality([p],[{"person_id":"p","polarity":"positive"}])
        p["laterality_status"]="abnormal_documented"
        # A negative extracardiac finding may coexist with a positive cardiac position.
        m.validate_laterality([p],[{"person_id":"p","polarity":"positive"},{"person_id":"p","polarity":"negative"}])

    def test_unmapped_positive_and_unknown_remain_visible(self):
        data=dict(term_map=[],persons=[],phenotype_links=[],source_assertions=[],pair_summary=[],laterality_observations=[],
                  mechanism_evidence=[],coverage=[],go_annotation_records=[],non_go_evidence_sources=[])
        for i,status in enumerate(("abnormal_documented","negative_as_reported","not_reported"),1):
            person=f"synthetic-person-{i}"
            data["persons"].append(dict(person_id=person,family_id=f"synthetic-family-{i}",gene="SYNTHETIC",
                                        laterality_status=status,chd_present="yes"))
            if i<3:
                data["laterality_observations"].append(dict(observation_id=f"lat-{i}",person_id=person,
                    polarity="positive" if i==1 else "negative",mapping_subject="not mapped",source_wording="fixture"))
        with tempfile.TemporaryDirectory() as tmp:
            db=Path(tmp)/"staging.sqlite"
            m.make_db(data,db)
            with sqlite3.connect(db) as c:
                self.assertEqual(c.execute("SELECT mapping_status FROM laterality_retrieval ORDER BY person_id").fetchall(),
                                 [("unmapped_positive",),("negative",),("not_reported",)])
if __name__=="__main__": unittest.main()
