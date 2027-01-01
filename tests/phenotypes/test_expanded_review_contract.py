"""Synthetic review-contract and scoped laterality tests; no private case data."""
import copy,json,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'scripts'/'phenotypes'/'classification'))
import expanded_review_contract as rc
import stage_expanded_batch as stage

class ContractTests(unittest.TestCase):
    def setUp(self):
        self.src={'schema':'expanded_candidate_input_v2','construction':'synthetic',
                  'persons':[{'person_key':'X','genotype':'synthetic variant','phase':'unknown','aliases':[],
                              'source_doi':'synthetic-doi','laterality_status':'not_reported'}],
                  'findings':[{'finding_id':'F','side':'not_reported','timing':'unknown','source_doi':'synthetic-doi'}],
                  'laterality_observations':[{'laterality_id':'L','discordance':None,'polarity':'unknown'}],
                  'context_observations':[{'context_id':'C','source_description':'synthetic context'}]}
        self.central=[{'Review ID':1,'Deanne notes':'original','Gene':'SYNTH'}]
        self.exp={'synthetic_expected':'fixed'};self.approval={'rules':[]}
        self.links=[('F','CHD-R-1','X','HP:0001629','broadMatch')]
        self.base=[('X','HP:0001629','broadMatch','accepted_row','F','CHD-R-1')]
        self.approved=self.base[:]
        self.contract=rc.make_contract(reviewer='synthetic only',review_locator='synthetic fixture',scope='synthetic',
            source=self.src,central=self.central,expectations=self.exp,approval=self.approval,
            finding_links=self.links,baseline_search=self.base,approved_search=self.approved,
            pilot_sha256='1'*64,hpo_sha256='2'*64)
    def check(self,s=None,c=None,e=None,a=None):
        rc.validate_inputs(self.contract,self.src if s is None else s,self.central if c is None else c,
                           self.exp if e is None else e,self.approval if a is None else a)
    def test_full_field_bindings(self):
        self.check()
        mutations=[('persons',lambda x:x.update(genotype='other')),('persons',lambda x:x.update(phase='de novo')),
                   ('persons',lambda x:x.update(aliases=['other'])),('findings',lambda x:x.update(side='left')),
                   ('findings',lambda x:x.update(timing='birth')),('findings',lambda x:x.update(source_doi='other')),
                   ('laterality_observations',lambda x:x.update(discordance='invented')),
                   ('context_observations',lambda x:x.update(source_description='altered'))]
        for section,mutate in mutations:
            s=copy.deepcopy(self.src);mutate(s[section][0])
            with self.subTest(section=section), self.assertRaisesRegex(ValueError,'full fields differ'):
                self.check(s=s)
    def test_deleted_added_and_unreviewed_fields(self):
        for section in rc.SOURCE_SECTIONS:
            s=copy.deepcopy(self.src);s[section]=[]
            with self.subTest(section=section),self.assertRaisesRegex(ValueError,'keys differ'):
                self.check(s=s)
        s=copy.deepcopy(self.src);s['persons'][0]['unreviewed_field']=None
        with self.assertRaisesRegex(ValueError,'full fields differ'):self.check(s=s)
    def test_central_notes_and_contract_expected(self):
        c=copy.deepcopy(self.central);c[0]['Deanne notes']='changed'
        with self.assertRaisesRegex(ValueError,'central_records full fields differ'):self.check(c=c)
        with self.assertRaisesRegex(ValueError,'expectations'):self.check(e={})
        with self.assertRaisesRegex(ValueError,'approval'):self.check(a={})
    def test_all_relation_tuples_not_only_membership(self):
        rc.validate_relations(self.contract,self.links,self.base,self.approved)
        altered=[(*self.links[0][:-1],'exactMatch')]
        with self.assertRaisesRegex(ValueError,'finding_links'):rc.validate_relations(self.contract,altered,self.base,self.approved)
        alt=[('X','HP:0001629','exactMatch','accepted_row','F','CHD-R-1')]
        with self.assertRaisesRegex(ValueError,'baseline_search'):rc.validate_relations(self.contract,self.links,alt,self.approved)
        with self.assertRaisesRegex(ValueError,'approved_search'):rc.validate_relations(self.contract,self.links,self.base,self.approved*2)
    def test_untrusted_self_rehash_is_not_independent(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'review.json';p.write_bytes(rc.canonical(self.contract))
            pin=rc.digest_bytes(p.read_bytes())
            self.assertEqual(rc.load_contract(p,pin),self.contract)
            altered=copy.deepcopy(self.contract);altered['input_binding']['central_records']['CHD-R-1']='a'*64
            p.write_bytes(rc.canonical(altered))
            with self.assertRaisesRegex(ValueError,'trusted digest mismatch'):rc.load_contract(p,pin)
    def test_duplicate_json_rejected(self):
        with self.assertRaisesRegex(ValueError,'duplicate JSON key'):rc.strict_json('{"x":1,"x":2}')
    def test_contract_cannot_omit_full_section(self):
        c=copy.deepcopy(self.contract);c['input_binding']['source_records'].pop('laterality_observations')
        with self.assertRaisesRegex(ValueError,'omits source section'):rc.validate_shape(c)
    def test_contract_cannot_omit_baseline_relation(self):
        c=copy.deepcopy(self.contract);c['relation_binding'].pop('baseline_search')
        with self.assertRaisesRegex(ValueError,'omits relation section'):rc.validate_shape(c)

class LateralityTests(unittest.TestCase):
    def obs(self,polarity='negative',**kwargs):
        return dict(person_key='X',laterality_id='L',kind='reported_assessment',compartment='situs',
            source_description='Synthetic explicit laterality assessment',source_doi='synthetic',locator='table 1',
            polarity=polarity,orientation=None,assessment_scope='Explicit laterality finding; organs not listed',assessment_type='explicit_laterality_assessment',**kwargs)
    def check(self,status,*obs):
        stage.validate_laterality({'X':{'laterality_status':status}},{str(i):o for i,o in enumerate(obs)})
    def test_negative_as_reported_scoped(self):
        self.check('negative_as_reported',self.obs())
        with self.assertRaises(ValueError):self.check('negative_as_reported')
        o=self.obs();o.pop('assessment_scope')
        with self.assertRaises(ValueError):self.check('negative_as_reported',o)
        o=self.obs();o.update(assessment_type='source_explicit_negative_unspecified_sites')
        self.check('negative_as_reported',o)
        o.update(assessment_type='routine_imaging')
        with self.assertRaises(ValueError):self.check('negative_as_reported',o)
    def test_partly_evaluated_not_comprehensive_normal(self):
        o=self.obs('partly_evaluated');o.update(compartment='abdominal',assessment_scope='Stomach side checked only')
        self.check('partly_evaluated',o)
        with self.assertRaises(ValueError):self.check('negative_as_reported',o)
        with self.assertRaises(ValueError):self.check('partly_evaluated',self.obs())
        o.update(assessment_type='routine_imaging',assessment_scope='Routine echo only')
        with self.assertRaises(ValueError):self.check('partly_evaluated',o)
    def test_abnormal_plus_scoped_negative(self):
        self.check('abnormal_documented',self.obs('positive'),self.obs())
        with self.assertRaises(ValueError):self.check('negative_as_reported',self.obs('positive'),self.obs())
        with self.assertRaises(ValueError):self.check('not_reported',self.obs())
        self.check('not_reported')
    def test_negative_and_partial_do_not_infer_dextrocardia(self):
        for pol in ('negative','partly_evaluated'):
            o=self.obs(pol);o.update(kind='dextrocardia',compartment='cardiac_position',orientation='not_stated')
            self.assertEqual(stage.routed_search({}, {},{'L':o},{},[],set()),[])
    def test_local_negative_is_not_comprehensive(self):
        o=self.obs('negative_for_dextrocardia');o.update(kind='levocardia',compartment='cardiac_position',orientation='not_stated')
        with self.assertRaises(ValueError):self.check('negative_as_reported',o)
        with self.assertRaises(ValueError):self.check('not_reported',o)

if __name__=='__main__':unittest.main()
