"""Synthetic tests of independent lock and accepted-row scope guards."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"scripts/phenotypes/classification"))
import stage_pilot_v24 as m

class ReviewBound(unittest.TestCase):
    def test_lock_binding(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);mf=p/"manifest.json";cf=p/"central.json";lf=p/"lock.json"
            mf.write_text("{}");cf.write_text("[]")
            lock=dict(manifest_sha256=m.v21.sha(mf),central_export_sha256=m.v21.sha(cf),
                      review_state="candidate_agent_a",review_locator="synthetic",prepared_by="A")
            lf.write_text(json.dumps(lock));sha=m.v21.sha(lf)
            m.load_bound(mf,lf,cf,sha)
            mf.write_text('{"changed":true}')
            with self.assertRaisesRegex(ValueError,"manifest not bound"):m.load_bound(mf,lf,cf,sha)
            mf.write_text("{}");lf.write_text(json.dumps(dict(lock,review_state="independent_review_recorded",reviewed_by="A")))
            with self.assertRaisesRegex(ValueError,"hash mismatch"):m.load_bound(mf,lf,cf,sha)
            with self.assertRaisesRegex(ValueError,"independent reviewer"):m.load_bound(mf,lf,cf,m.v21.sha(lf))
    def test_all_data_and_expected_queries_bound(self):
        d={k:[] for k in m.v21.TABLES}
        q=[dict(axis=a,term_id=t,people=[],original_people=[],families=0) for a,t in sorted(m.REQUIRED_QUERIES)]
        c={"search_policy":{"expected_queries":q}}
        lock={"source_table_digests":{k:m.digest(v) for k,v in d.items()},"expected_queries":copy.deepcopy(q)}
        m.validate_lock(d,c,lock)
        d["persons"]=[{"changed":True}]
        with self.assertRaisesRegex(ValueError,"persons"):m.validate_lock(d,c,lock)
        d["persons"]=[];c["search_policy"]["expected_queries"].pop()
        with self.assertRaisesRegex(ValueError,"mandatory expected search"):m.validate_lock(d,c,lock)
    def test_combination_not_equivalent_to_tga(self):
        self.assertNotIn("TGA",m.ROW_SCOPE["combined-DORV-TGA"])
        self.assertNotIn("DORV with reported TGA",m.ROW_SCOPE["HP:0001669"])
    def test_structured_review_allows_synonymous_wording_and_flags_omission(self):
        source=dict(observation_id="a",person_id="p",source_wording="dextrocardia on echocardiography",
                    mapping_subject="Dextrocardia",polarity="positive",compartment="cardiac position")
        d=dict(persons=[dict(person_id="p",extracardiac_scope="not stated")],laterality_observations=[source])
        lock=dict(orientation_review=[dict(observation_id="a",person_id="p",source_wording=source["source_wording"],
                    orientation="not_stated",disposition="close_match",locator="synthetic")])
        self.assertEqual(m.orientation_review(d,lock)[0]["disposition"],"close_match")
        lock["orientation_review"]=[]
        with self.assertRaisesRegex(ValueError,"unreviewed"):m.orientation_review(d,lock)

if __name__=="__main__":unittest.main()
