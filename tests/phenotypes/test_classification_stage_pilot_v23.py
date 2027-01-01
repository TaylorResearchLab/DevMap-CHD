"""Non-person-specific tests for approved search-only paths."""
import copy
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"scripts/phenotypes/classification"))
import stage_pilot_v23 as m

def fixture():
    a=dict(assertion_id="a",observation_id="a",person_id="synthetic",subject="Partial AVSD",source_wording="partial AVSD")
    l=dict(observation_id="l",person_id="synthetic",mapping_subject="Dextrocardia",source_wording="dextrocardia",
           compartment="cardiac position",polarity="positive",note="Orientation not stated")
    data=dict(source_assertions=[a],laterality_observations=[l],term_map=[
        dict(id=target,system="HP",label=label) for target,label,relation in set(m.ROUTES.values())])
    policy=dict(approval="synthetic review",approval_locator="test",reviewed_links=[
        dict(axis="phenotype",source_id="a",subject=a["subject"],source_wording=a["source_wording"],person_id="synthetic",
             term_id="HP:0006695",relation="broadMatch",review_locator="test"),
        dict(axis="laterality",source_id="l",subject=l["mapping_subject"],source_wording=l["source_wording"],person_id="synthetic",
             term_id="HP:0001651",relation="closeMatch",review_locator="test")])
    return data,policy

class SearchOnly(unittest.TestCase):
    def test_approved_links_separate_and_unchanged(self):
        d,p=fixture();original=copy.deepcopy(d)
        links=m.search_links(d,p)
        self.assertEqual(d,original)
        self.assertEqual([(r["term_id"],r["relation"],r["policy"]) for r in links],
                         [("HP:0006695","broadMatch","search_only"),("HP:0001651","closeMatch","search_only")])

    def test_reject_unreviewed_or_wrong_routes(self):
        for key,value in [("term_id","HP:0001669"),("relation","exactMatch"),("person_id","other"),
                          ("source_wording","unrelated")]:
            d,p=fixture();p["reviewed_links"][0][key]=value
            with self.assertRaises(ValueError):m.search_links(d,p)
        for subject in ["TGA","Primum ASD","Pulmonary stenosis, site unspecified"]:
            d,p=fixture();d["source_assertions"][0]["subject"]=subject;p["reviewed_links"][0]["subject"]=subject
            with self.assertRaises(ValueError):m.search_links(d,p)

    def test_dextroposition_and_nonpositive_excluded(self):
        for field,value in [("source_wording","dextroposition"),("polarity","negative"),("polarity","unknown"),
                            ("compartment","extracardiac"),("note","Secondary displacement")]:
            d,p=fixture();d["laterality_observations"][0][field]=value
            if field=="source_wording":p["reviewed_links"][1][field]=value
            with self.assertRaises(ValueError):m.search_links(d,p)

    def test_missing_duplicate_and_unapproved(self):
        d,p=fixture();p["reviewed_links"].pop()
        with self.assertRaisesRegex(ValueError,"missing or extra"):m.search_links(d,p)
        d,p=fixture();p["reviewed_links"].append(p["reviewed_links"][0])
        with self.assertRaisesRegex(ValueError,"duplicate"):m.search_links(d,p)
        d,p=fixture();p["approval"]=""
        with self.assertRaisesRegex(ValueError,"approval"):m.search_links(d,p)

if __name__=="__main__":unittest.main()
