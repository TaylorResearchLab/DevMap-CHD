"""Synthetic review-contract and scoped laterality tests; no private case data."""
import copy,json,sqlite3,sys,tempfile,unittest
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
        self.contract=rc.make_contract(preparer='Synthetic One, Agent A',preparer_id='agent_a',reviewer='Synthetic Two, Agent B',reviewer_id='agent_b',review_locator='synthetic fixture',scope='synthetic',
            source=self.src,central=self.central,expectations=self.exp,approval=self.approval,
            finding_links=self.links,baseline_search=self.base,approved_search=self.approved,
            pilot_sha256='1'*64,hpo_sha256='2'*64,
            views={'pilot_view_names':['pilot_view'],'added_views':{'expanded_view':'CREATE VIEW expanded_view AS SELECT 1'}},
            objects=[['table','added','added','CREATE TABLE added(x)'],['view','pilot_view','pilot_view','CREATE VIEW pilot_view AS SELECT 1']],
            pilot_objects=[['view','pilot_view','pilot_view','CREATE VIEW pilot_view AS SELECT 1']],
            review_evidence={'mode':'independent_future_contract','frozen_extraction_sha256':rc.digest_bytes(b'frozen synthetic reviewer extraction'),
                             'reconciliation_sha256':rc.digest_bytes(b'synthetic independent reconciliation')})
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
    def fixture(self,d):
        root=Path(d);p=root/'review.json';p.write_bytes(rc.canonical(self.contract));pin=rc.digest_bytes(p.read_bytes())
        x=root/'extraction.tsv';x.write_bytes(b'frozen synthetic reviewer extraction')
        y=root/'reconciliation.tsv';y.write_bytes(b'synthetic independent reconciliation')
        att={k:self.contract[k] for k in ('preparer','preparer_id','reviewer','reviewer_id','review_locator','scope')}
        att.update(schema='expanded_independent_review_attestation_v1',verdict='accepted for staging contract',
            contract_sha256=pin,**{k:v for k,v in self.contract['review_evidence'].items() if k!='mode'})
        a=root/'attestation.json';a.write_bytes(rc.canonical(att))
        return p,pin,a,rc.digest_bytes(a.read_bytes()),x,y,{'3'*64}
    def test_untrusted_self_rehash_is_not_independent(self):
        with tempfile.TemporaryDirectory() as d:
            args=self.fixture(d)
            self.assertEqual(rc.load_contract(*args),self.contract)
            altered=copy.deepcopy(self.contract);altered['input_binding']['central_records']['CHD-R-1']='a'*64
            args[0].write_bytes(rc.canonical(altered))
            with self.assertRaisesRegex(ValueError,'trusted digest mismatch'):rc.load_contract(*args)
            regenerated=(args[0],rc.digest_bytes(args[0].read_bytes()),*args[2:])
            with self.assertRaisesRegex(ValueError,'attestation does not approve'):rc.load_contract(*regenerated)
    def test_frozen_extraction_and_reconciliation_required(self):
        for index in (4,5):
            with tempfile.TemporaryDirectory() as d:
                args=self.fixture(d);args[index].write_bytes(b'changed reviewer records')
                with self.assertRaisesRegex(ValueError,'trusted digest mismatch'):rc.load_contract(*args)
    def test_reviewer_evidence_not_candidate(self):
        with tempfile.TemporaryDirectory() as d:
            args=self.fixture(d)
            for i in (4,5):
                modified=(*args[:-1],{rc.digest_bytes(args[i].read_bytes())})
                with self.assertRaisesRegex(ValueError,'byte-identical'):rc.load_contract(*modified)
    def test_semantically_empty_reviewer_artifacts_refused(self):
        empty=(b'{ }',b'[  ]',b'null',b'"  "',b'{"rows":[]}',b'[null,{}]',
               b'\xef\xbb\xbf',b'\xef\xbb\xbf { }',b' \xef\xbb\xbf\xef\xbb\xbf { }',b'\xff\xfe',
               b'\xff\xfe\x00\x00',b'\x00\x00\xfe\xff',b'\xef\xbb\xbf \n\t',
               '\u200b\ufeff \n'.encode())
        for i in (4,5):
            for content in empty:
                with self.subTest(i=i,content=content),tempfile.TemporaryDirectory() as d:
                    args=self.fixture(d)
                    args[i].write_bytes(content)
                    field='frozen_extraction_sha256' if i==4 else 'reconciliation_sha256'
                    # Deliberately rehash every artifact so rejection tests the
                    # structural guard, rather than a mismatched byte hash.
                    c=rc.strict_json(args[0].read_bytes())
                    c['review_evidence'][field]=rc.digest_bytes(content)
                    args[0].write_bytes(rc.canonical(c));pin=rc.digest_bytes(args[0].read_bytes())
                    a=rc.strict_json(args[2].read_bytes())
                    a.update(contract_sha256=pin,**{field:rc.digest_bytes(content)})
                    args[2].write_bytes(rc.canonical(a))
                    with self.assertRaisesRegex(ValueError,'evidence is empty'):
                        rc.load_contract(args[0],pin,args[2],rc.digest_bytes(args[2].read_bytes()),*args[4:])
    def test_nonempty_evidence_alternative_formats(self):
        for content in (b'reviewer note',b'id\tvalue\n1\tx',b'{"rows":[{"id":1}]}',
                        b'\xef\xbb\xbf{"rows":[1]}',b'PK\x03\x04\xff'):
            with self.subTest(content=content):
                self.assertTrue(rc.reviewer_evidence_nonempty(content))
    def test_standalone_pilot_requires_exact_file_and_rows(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'pilot.sqlite'
            with sqlite3.connect(p) as a:
                a.executescript('CREATE TABLE persons(person_id TEXT,gene TEXT);'
                                "INSERT INTO persons VALUES('P01','SYNTH'),('P02','SYNTH');"
                                'CREATE TABLE links(x TEXT);'
                                "INSERT INTO links VALUES('a'),('a'),('b');"
                                'CREATE VIEW pilot_view AS SELECT * FROM persons;')
            with sqlite3.connect(':memory:') as x,sqlite3.connect(p) as a:
                x.deserialize(p.read_bytes())
                c={'pilot_sha256':rc.digest_bytes(p.read_bytes()),'object_binding':{'pilot':rc.object_inventory(a)}}
                rc.validate_pilot_contents(x,c,p)
                with self.assertRaisesRegex(ValueError,'requires the contract-pinned pilot'):
                    rc.validate_pilot_contents(x,c,None)
                q=Path(d)/'wrong.sqlite';q.write_bytes(p.read_bytes()+b' ')
                with self.assertRaisesRegex(ValueError,'trusted digest mismatch'):
                    rc.validate_pilot_contents(x,c,q)
                x.execute("UPDATE persons SET gene='ERR' WHERE person_id='P01'")
                with self.assertRaisesRegex(ValueError,'persisted fixed pilot rows differ'):
                    rc.validate_pilot_contents(x,c,p)
                x.rollback()
                x.deserialize(p.read_bytes())
                x.execute('DELETE FROM links WHERE rowid=(SELECT MIN(rowid) FROM links)')
                # Same distinct values; row multiplicity still differs.
                with self.assertRaisesRegex(ValueError,'persisted fixed pilot rows differ'):
                    rc.validate_pilot_contents(x,c,p)
                x.rollback()
                x.deserialize(p.read_bytes())
                x.execute("INSERT INTO links VALUES('invented')")
                with self.assertRaisesRegex(ValueError,'persisted fixed pilot rows differ'):
                    rc.validate_pilot_contents(x,c,p)
    def test_full_persisted_object_inventory(self):
        db=sqlite3.connect(':memory:');db.execute('CREATE TABLE synthetic(x UNIQUE)')
        before=rc.object_inventory(db)
        self.assertTrue(any(r[0]=='index' and r[3] is None for r in before))
        db.execute('CREATE TRIGGER t AFTER INSERT ON synthetic BEGIN DELETE FROM synthetic; END')
        self.assertTrue(any(r[0]=='trigger' and r[1]=='t' for r in rc.object_inventory(db)))
        self.assertNotEqual(before,rc.object_inventory(db))
    def test_bad_object_contract(self):
        c=copy.deepcopy(self.contract);c['object_binding']['staged']=[]
        with self.assertRaisesRegex(ValueError,'object inventory'):rc.validate_shape(c)
    def test_reviewer_cannot_be_preparer(self):
        c=copy.deepcopy(self.contract);c['reviewer']=c['preparer']
        with self.assertRaisesRegex(ValueError,'distinct'):rc.validate_shape(c)
        c=copy.deepcopy(self.contract);c['reviewer']='Synthetic One / Agent B'
        with self.assertRaisesRegex(ValueError,'self-review'):rc.validate_shape(c)
        c=copy.deepcopy(self.contract);c['reviewer_id']='agent_a'
        with self.assertRaisesRegex(ValueError,'distinct'):rc.validate_shape(c)
    def test_view_definition_binding(self):
        a=sqlite3.connect(':memory:');b=sqlite3.connect(':memory:')
        a.execute('CREATE VIEW pilot_view AS SELECT 1')
        b.execute('CREATE VIEW pilot_view AS SELECT 1')
        b.execute('CREATE VIEW expanded_view AS SELECT 1')
        self.assertEqual(rc.view_binding(a,b),self.contract['view_binding'])
        b.execute('DROP VIEW pilot_view');b.execute('CREATE VIEW pilot_view AS SELECT 2')
        with self.assertRaisesRegex(ValueError,'fixed pilot view definitions changed'):rc.view_binding(a,b)
    def test_contract_cannot_omit_review_evidence(self):
        c=copy.deepcopy(self.contract);c['review_evidence'].pop('frozen_extraction_sha256')
        with self.assertRaisesRegex(ValueError,'missing separately frozen'):rc.validate_shape(c)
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
        self.check('partly_evaluated',o)
        self.assertEqual(stage.routed_search({}, {},{'L':o},{},[],set()),[])
    def test_overall_negative_plus_levocardia_unique_status(self):
        o=self.obs('negative_for_dextrocardia');o.update(kind='levocardia',compartment='cardiac_position',orientation='not_stated')
        un=self.obs('negative');un['assessment_type']='source_explicit_negative_unspecified_sites'
        self.check('negative_as_reported',o,un)
        with self.assertRaises(ValueError):self.check('partly_evaluated',o,un)
        self.check('abnormal_documented',o,un,self.obs('positive'))
    def test_recorded_unknown_are_missingness_only(self):
        o=dict(person_key='X',laterality_id='L',kind='status_not_reported',compartment='not_stated',
            source_description='Not reported',source_doi='synthetic',locator='table',orientation=None)
        for pol in ('recorded','unknown'):
            valid=dict(o,polarity=pol)
            self.check('not_reported',valid)
            for change in ({'source_description':'situs solitus, normal'},{'kind':'levocardia'},
                           {'assessment_type':'explicit_laterality_assessment'},{'compartment':'abdominal'}):
                with self.subTest(pol=pol,change=change),self.assertRaises(ValueError):
                    self.check('not_reported',dict(valid,**change))

if __name__=='__main__':unittest.main()
