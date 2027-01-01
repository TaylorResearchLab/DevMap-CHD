"""Synthetic-only tests for additive expanded staging."""
import copy, json, sqlite3, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'scripts'/'phenotypes'/'classification'))
import stage_expanded_batch as m

class ExpandedTests(unittest.TestCase):
    def test_unknown_family_range_not_numeric(self):
        people={'X':{'family_key':'f1','uncertain_family_group':'u'},
                'Y':{'family_key':'f2','uncertain_family_group':'u'},
                'Z':{'family_key':'f3','uncertain_family_group':None}}
        self.assertEqual(m.family_range(people,people),(2,3))
        self.assertEqual(m.family_range(people,['X','Z']),(2,2))
    def test_recorded_hpo_scope_is_not_hierarchy(self):
        self.assertNotIn('HP:0033379',m.ROUTES['left_svc_coronary_sinus'])
        self.assertNotIn('HP:0004935',m.ROUTES['tof_with_pa'])
        self.assertNotIn('HP:0006695',m.ROUTES['single_atrium'])
        self.assertNotIn('HP:0001631',m.ROUTES['single_atrium'])
        self.assertEqual(m.ROUTES['single_atrium']['HP:0011565'],'openCloseMatch')
    def test_compound_avsd_is_broad_not_exact(self):
        route=m.ROUTES['complete_unbalanced_avsd']
        self.assertEqual(route,{'HP:0006695':'broadMatch','HP:0001674':'broadMatch','HP:0011579':'broadMatch'})
        self.assertEqual(m.ROUTES['avsd_complete']['HP:0001674'],'exactMatch')
    def test_structured_arterial_site(self):
        good={'concept':'pa_stenosis_peripheral','site':'pulmonary_artery','level':'peripheral','side':'bilateral'}
        m.validate_site(good)
        with self.assertRaises(ValueError):m.validate_site(dict(good,site='valve'))
        with self.assertRaises(ValueError):m.validate_site(dict(good,level='branch_unspecified'))
    def test_main_pa_and_side_required(self):
        good={'concept':'pa_stenosis_main','site':'pulmonary_artery','level':'main_arteries_plural','side':'not_reported','conflict':'source discrepancy'}
        m.validate_site(good)
        with self.assertRaises(ValueError):m.validate_site(dict(good,level='pulmonary_trunk'))
        with self.assertRaises(ValueError):m.validate_site(dict(good,conflict=None))
        left={'concept':'pa_hypoplasia_left','site':'pulmonary_artery','level':'not_reported','side':'left'}
        m.validate_site(left)
        with self.assertRaises(ValueError):m.validate_site(dict(left,side='not_reported'))
    def test_search_only_deltas(self):
        f={'A':{'finding_id':'A','concept':'left_svc_coronary_sinus','person_key':'X'},
           'B':{'finding_id':'B','concept':'tof_with_pa','person_key':'Y'}}
        links=[('A','synthetic-1','X','HP:0011670','conditionalMatch'),('B','synthetic-2','Y','HP:0012516','exactMatch')]
        off=m.routed_search({},f,{}, {},links,set())
        on=m.routed_search({},f,{}, {},links,set(m.RULES))
        self.assertEqual(set(on)-set(off),{('X','HP:0005301','broadMatch','new_approved_search_only','A',None),
                                           ('Y','HP:0001636','broadMatch','new_approved_search_only','B',None)})
    def test_orientation_structured_not_keyword(self):
        raw={'observation':{'laterality_id':'synthetic','person_key':'X','compartment':'cardiac_position','kind':'dextrocardia','polarity':'positive','orientation':'not_stated','source_description':'heart in right chest'}}
        self.assertEqual(m.routed_search({}, {},raw,{},[],set())[0][1],'HP:0001651')
        raw['observation']['orientation']='secondary_displacement'
        self.assertEqual(m.routed_search({}, {},raw,{},[],set()),[])
    def test_context_only_bilateral_svc(self):
        ctx={'C':{'concept':'bilateral_svc','person_key':'X','context_id':'C'}}
        self.assertEqual(m.routed_search({}, {},{},ctx,[],set()),[('X','HP:0005301','broadMatch','prior_approved_search_only','C',None)])
    def test_hash_binding(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'test.json';p.write_text('{"x":1}')
            dg=m.sha(p);self.assertEqual(m.checked_json(p,dg),{'x':1})
            p.write_text('{"x":2}')
            with self.assertRaises(ValueError):m.checked_json(p,dg)
    def test_sql_external_is_not_patient(self):
        db=sqlite3.connect(':memory:');db.execute('PRAGMA foreign_keys=ON')
        db.executescript("CREATE TABLE old(id TEXT); INSERT INTO old VALUES('unchanged'); CREATE VIEW phenotype_search AS SELECT id person_id,NULL term_id,NULL relation,NULL search_origin FROM old WHERE 0; CREATE VIEW laterality_search AS SELECT * FROM phenotype_search;")
        old=m.snapshots(db)
        ext=dict(record_id='synthetic-external',manual_review='N',gene='SYNTH',phenotype='External observation',hpo_id='HP:0001629',genetic_evidence='Not assessed',case_support='Not assessed',feature_evidence='Externally curated annotation',reviewed_people=0,reviewed_families_min=0,reviewed_families_max=0,reviewed_families_exact=None,total_reported_people=None,total_reported_families=None,coverage_status='not_assessed',laterality_assessment='not_assessed')
        m.add_tables(db,{}, {},{}, {},[ext],[],[])
        self.assertEqual(m.snapshots(db,set(old)),old)
        self.assertEqual(db.execute('SELECT count(*) FROM expanded_record_retrieval').fetchone()[0],1)
        self.assertEqual(db.execute('SELECT count(*) FROM expanded_pair_people').fetchone()[0],0)
        with self.assertRaises(sqlite3.IntegrityError):db.execute("UPDATE expanded_record SET total_reported_people=0")
if __name__=='__main__':unittest.main()
