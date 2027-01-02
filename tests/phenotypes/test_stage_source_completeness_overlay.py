"""Synthetic-only regression checks for additive source finding search."""
import sys,unittest,sqlite3,copy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'scripts/phenotypes/classification'))
import stage_source_completeness_overlay as m
class OverlayTests(unittest.TestCase):
    def test_reviewed_literal_corrections_only(self):
        prior={'findings':[{'finding_id':'X','locator':'old','timing_method':'old timing','limit':'keep'}],
               'atrium':[['P','x','single','single atrium','old limits','doi','loc']], 'context':[['X','x','keep']]}
        rows=[dict(row='X',field='locator',candidate='old',correction='new',status='required'),
              dict(row='P atrium row',field='criteria_limits',candidate='unused',correction='add: septal extent not stated',status='required')]
        fixed,changes=m.approved_text_replay(prior,rows);scope={'text_review_sha256':'pinned','approved_text_corrections':changes}
        m.validate_text_revision(fixed,scope,prior,{},rows,'pinned')
        self.assertEqual(fixed['findings'][0]['locator'],'new')
        self.assertEqual(prior['findings'][0]['locator'],'old')
        for section,mutate in [('findings',lambda x:x[0].update(timing_method='new')),
                              ('atrium',lambda x:x[0].__setitem__(4,'invented')),
                              ('context',lambda x:x[0].__setitem__(2,'invented'))]:
            bad=copy.deepcopy(fixed);mutate(bad[section])
            with self.subTest(section=section),self.assertRaises(ValueError):m.validate_text_revision(bad,scope,prior,{},rows,'pinned')
        bad=copy.deepcopy(scope);bad['approved_text_corrections'][0]['after']='invented'
        with self.assertRaises(ValueError):m.validate_text_revision(fixed,bad,prior,{},rows,'pinned')
    def test_unapproved_correction_field_rejected(self):
        with self.assertRaises(ValueError):m.approved_text_replay({'findings':[],'atrium':[]},[dict(row='X',field='routes',candidate='',correction='invented',status='required')])
    def test_oracle_relations(self):
        self.assertEqual(m.oracle_routes('HP:0001674 exact; HP:0006695 broad only if approved'),
            [('HP:0001674','exactMatch'),('HP:0006695','broadMatch')])
        self.assertEqual(m.oracle_routes('HP:0012020, mapping review'),[])
        self.assertEqual(m.oracle_routes('source-description search only'),[])
    def test_family_lower_upper_not_person_count(self):
        c=sqlite3.connect(':memory:');c.executescript("CREATE TABLE persons(person_id,family_id);INSERT INTO persons VALUES('p','f'),('q','f');CREATE TABLE expanded_person(person_key,family_key,uncertain_family_group);INSERT INTO expanded_person VALUES('r','x','u'),('s','y','u');")
        self.assertEqual(m.family_bounds(c,{'p','q','r','s'}),(2,3))
    def test_additive_search_never_promotes_open(self):
        c=sqlite3.connect(':memory:');c.executescript("CREATE TABLE old(person_key,term_id,relation,origin,semantic_status);INSERT INTO old VALUES('x','HP:0001629','exactMatch','accepted_row','reviewed_route');CREATE VIEW expanded_combined_candidate_search AS SELECT * FROM old;CREATE VIEW phenotype_search AS SELECT person_key AS person_id,term_id,relation,origin AS search_origin,'a' AS assertion_id FROM old WHERE 0;CREATE VIEW laterality_search AS SELECT person_key AS person_id,term_id,relation,origin AS search_origin,'l' AS observation_id FROM old WHERE 0;CREATE VIEW expanded_person_search AS SELECT *,'a' AS source_id FROM old;")
        before=m.snap(c)
        f=lambda id,p,status,route,unreviewed=None:dict(finding_id=id,person_key=p,label='source',source_words='source',source_doi='x',locator='x',timing_method='unknown',status=status,unreviewed_term=unreviewed,routes=route)
        m.add(c,dict(findings=[f('1','n','open',[],'HP:0011565'),f('2','x','mapped',[('HP:0001629','broadMatch')])],context=[],atrium=[['n','1','single atrium','single atrium','unstated','x','x']],additional_routes=[],laterality_parts=[]))
        self.assertEqual(m.memberships(c,'audited_candidate_search'),{'HP:0001629':{'x'}})
        self.assertEqual(c.execute('select person_key from audited_open_atrium_search').fetchall(),[('n',)])
        self.assertEqual(c.execute('select * from audited_exact_person_search').fetchall(),[('x','HP:0001629','exactMatch')])
        self.assertTrue(all(m.snap(c)[k]==v for k,v in before.items()))
    def test_route_dedup_preserves_relation(self):
        r=[{'finding_id':'a','person_key':'x','routes':[('HP:0001629','broadMatch')]},{'finding_id':'b','person_key':'x','routes':[('HP:0001629','broadMatch')]}]
        self.assertEqual(len(m.route_bindings(r)),2)
        self.assertEqual(m.interval('9 to 10'),(9,10))
if __name__=='__main__':unittest.main()
