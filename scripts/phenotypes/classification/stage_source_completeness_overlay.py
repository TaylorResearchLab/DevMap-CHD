"""Add explicitly approved source observations and reviewed retrieval routes to
a COPY of a fixed signed reference. Engineering staging only; unsigned output
requires independent Agent B challenge and detached signature. No production
or central rows, grade, attribution, or accepted person/family updates."""
from __future__ import annotations
import argparse,csv,hashlib,io,json,sqlite3,shutil,tempfile,zipfile,re,collections,copy
from pathlib import Path

def require(test,msg):
    if not test:raise ValueError(msg)
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def canon(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'))
def tsv(z,n):return list(csv.DictReader(io.StringIO(z.read(n).decode()),delimiter='\t'))
def approved_text_replay(prior,review_rows):
    """Apply ONLY reviewer-specified text corrections, never recurate inputs.
    The review file was published separately and must be pinned externally."""
    out=copy.deepcopy(prior);changes=[]
    for r in review_rows:
        require(r['status']=='required','unexpected correction status')
        section='atrium' if r['row'].endswith(' atrium row') else 'findings'
        ids=[r['row'].removesuffix(' atrium row')] if section=='atrium' else [x.strip() for x in r['row'].split(',')]
        field=r['field']
        require((section=='findings' and field in {'locator','timing_method'}) or
                (section=='atrium' and field in {'source_words','criteria_limits'}),'correction outside reviewed text scope')
        for i in ids:
            row=next(x for x in out[section] if (x[0] if section=='atrium' else x['finding_id'])==i)
            key={'source_words':3,'criteria_limits':4}[field] if section=='atrium' else field
            before=row[key]
            if r['correction'].startswith('add: '):
                require(section=='atrium' and field=='criteria_limits','unexpected additive correction')
                after=before+'; '+r['correction'][5:]
            else:
                require(before==r['candidate'],'review correction old text mismatch')
                after=r['correction']
            row[key]=after;changes.append(dict(section=section,id=i,field=field,before=before,after=after))
    require(len({(x['section'],x['id'],x['field']) for x in changes})==len(changes),'duplicate correction')
    return out,changes
def verified_previous(prior_zip,review_zip):
    with zipfile.ZipFile(review_zip) as z:
        for line in z.read('SHA256SUMS.txt').decode().splitlines():
            h,n=line.split(maxsplit=1);require(hashlib.sha256(z.read(n.strip())).hexdigest()==h,'review member mismatch')
        rv=json.loads(z.read('review.json'));rows=tsv(z,'required_corrections.tsv')
        require(rv['this_is_not_a_signature'] and 'text corrections required' in rv['verdict'],'review verdict not scoped correction')
    require(sha(prior_zip)==rv['reviewed_zip_sha256'],'prior reviewed archive differs')
    with zipfile.ZipFile(prior_zip) as z:
        raw=z.read('candidate_manifest.json')
        require(hashlib.sha256(raw).hexdigest()==rv['reviewed_manifest_sha256'],'prior reviewed manifest differs')
        m=json.loads(raw)
        require(set(m['files'])=={n for n in z.namelist() if not n.endswith('/') and n!='candidate_manifest.json'},'prior archive contents differ')
        for n,h in m['files'].items():require(hashlib.sha256(z.read(n)).hexdigest()==h,'prior manifest member mismatch')
        require(m['files']['review_candidate_stage/staging.sqlite']==rv['reviewed_database_sha256'],'prior reviewed DB differs')
        prior=json.loads(z.read('source_candidate.json'));old_scope=json.loads(z.read('approved_scope.json'))
    return prior,old_scope,rows
def validate_text_revision(s,scope,prior,old_scope,review_rows,review_sha):
    expected,corrections=approved_text_replay(prior,review_rows)
    require(scope.get('text_review_sha256')==review_sha and scope.get('approved_text_corrections')==corrections,
            'reviewed text correction allowlist differs')
    require({k:v for k,v in scope.items() if k not in ('text_review_sha256','approved_text_corrections')}==old_scope,
            'approved scope changed beyond text correction allowlist')
    require(s==expected,'candidate differs from reviewed prior source plus exact text correction allowlist')
    return corrections
def inventory(db):return list(db.execute('SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name'))
def snap(db):
    out={}
    for t,n,_,s in inventory(db):
        if t in ('table','view') and not n.startswith('sqlite_'):
            out[n]=(s,sorted(map(repr,db.execute('SELECT * FROM "'+n.replace('"','""')+'"'))))
    return out
def family_bounds(db,ps):
    d={p:(f,None) for p,f in db.execute('SELECT person_id,family_id FROM persons')}
    d.update({p:(f,u) for p,f,u in db.execute('SELECT person_key,family_key,uncertain_family_group FROM expanded_person')})
    fs={d[p][0] for p in ps}; groups=collections.defaultdict(set)
    for p in ps:
        f,u=d[p]
        if u:groups[u].add(f)
    return len(fs)-sum(max(0,len(v)-1) for v in groups.values()),len(fs)
def interval(x):
    p=x.split(' to ');return int(p[0]),int(p[-1])
def memberships(db,view):
    d=collections.defaultdict(set)
    for p,t in db.execute('SELECT person_key,term_id FROM '+view):d[t].add(p)
    return d
def route_bindings(rows):
    out=[]
    for r in rows:
        for term,rel in r['routes']:out.append((r['person_key'],r['finding_id'],term,rel,'approved_source_observation'))
    return out
def oracle_routes(s):
    return [(t, 'exactMatch' if k=='exact' else 'broadMatch') for t,k in re.findall(r'(HP:\d{7}) (exact|broad)',s)]
def valid_source(db,s,expected,src_rows,hpo,reviewed_words,scope):
    require(s['schema']=='pilot_source_overlay_v1' and s['approval']['scope']=='staging only' and s['approval']['locator'],'missing PI decision provenance')
    f=s['findings']; require(len(f)==scope['expected_findings'] and len({r['person_key'] for r in f})==scope['expected_source_people'] and len({r['finding_id'] for r in f})==len(f),'approved finding/person scope differs')
    actual={(r['person_key'],r['label']):r for r in f}
    require(len(actual)==len(f) and set(actual)=={(r['person'],r['finding']) for r in expected},'finding list differs from frozen B reconciliation')
    sources={r['pilot_id']:r for r in src_rows}
    require(len(sources)==scope['expected_pilot_people'],'A source freeze missing cases')
    words={r['assertion_id']:r for r in reviewed_words}
    require(len({r['agentB_assertion_id'] for r in f})==len(f),'duplicate reviewed source assertion')
    for row in expected:
        r=actual[(row['person'],row['finding'])]
        b=words[r['agentB_assertion_id']]
        require(b['person']==r['person_key'] and b['in_agentA_extraction']=='yes' and
            b['source_words']==r['agentB_reconciled_source_words'] and b['agentB_role']=='finding',
            'independent reconciled source wording differs')
        norm=lambda x:re.sub(r'[^a-z0-9]','',x.casefold())
        u,v=norm(r['source_words']),norm(b['source_words'])
        allowed=set(map(tuple,scope['source_word_aliases']))
        require(u==v or (u,v) in allowed,
            'source wording not supported by independent reconciliation')
        route=oracle_routes(row['search_route'])
        require(set(map(tuple,r['routes']))==set(route),'route changed from independent expected '+r['finding_id'])
        require(r['person_key'] in sources and r['source_doi']==sources[r['person_key']]['doi'],'source person/DOI differs from A freeze')
        for field in ('locator','timing_method'):
            original=sources[r['person_key']][field]
            c=next((x for x in scope['approved_text_corrections'] if x['section']=='findings' and x['id']==r['finding_id'] and x['field']==field),None)
            if c:require(c['before']==original,'reviewed text old value differs from A freeze')
            require(r[field]==(c['after'] if c else original),'source text differs from A freeze or reviewed correction')
        kind='atrium' if 'source-description search only' in row['search_route'] else ('mapped' if route else 'open')
        require(r['status']==kind and r['scope']=='source observation only; no accepted row, grade or family change','source observation scope changed')
        require(all(t in hpo for t,k in route),'unapproved/obsolete HPO ID')
        if kind=='open':
            refs=re.findall(r'HP:\d{7}',row['search_route'])
            require(r['unreviewed_term']==(refs[0] if refs else None),'open mapping candidate differs')
        else:require(r['unreviewed_term'] is None,'mapped/source-only row has unsupported term')
    require(collections.Counter(r['status'] for r in f)==scope['semantic_counts'],'mapping/open counts differ')
    ids={r['finding_id']:r['person_key'] for r in f}
    ids.update(dict(db.execute('SELECT assertion_id,person_id FROM assertions')))
    ids.update(dict(db.execute('SELECT finding_id,person_key FROM expanded_finding')))
    ids.update(dict(db.execute('SELECT observation_id,person_id FROM laterality')))
    require({(p,i,t,k) for p,i,t,k,_ in s['additional_routes']}==set(map(tuple,scope['additional_routes'])),
         'PI-approved subtype route scope differs')
    require(all(ids[i]==p for p,i,*_ in s['additional_routes']+s['context']+s['atrium']),'source linkage differs')
    ctx_keys={(r[0],r[1]) for r in s['context']}
    require(len(s['context'])==len(ctx_keys) and ctx_keys==set(map(tuple,scope['context_keys'])),'approved source qualifier scope differs')
    for p,label,limit in scope['required_limit_contains']:
        require(limit in actual[(p,label)]['limit'],'required source limitation lost')
    require(s['laterality_parts']==scope['laterality_parts'] and all(ids[r[1]]==r[0] for r in s['laterality_parts']),'scoped linked laterality parts changed')
    require(len(s['atrium'])==len(scope['atrium_people']) and {r[0] for r in s['atrium']}==set(scope['atrium_people']),'atrium source-word membership differs')
    require(all('atrium' in r[2].lower() and 'atrium' in r[3].lower() for r in s['atrium']),'atrium wording missing')
    return f
def add(db,s):
    db.executescript("""
CREATE TABLE source_audit_findings(finding_id TEXT PRIMARY KEY,person_key TEXT NOT NULL,label TEXT NOT NULL,source_words TEXT NOT NULL,source_doi TEXT NOT NULL,locator TEXT NOT NULL,timing_method TEXT NOT NULL,semantic_status TEXT NOT NULL CHECK(semantic_status IN ('mapped','open','atrium')),unreviewed_term TEXT,detail TEXT NOT NULL);
CREATE TABLE source_audit_context(person_key TEXT NOT NULL,source_id TEXT NOT NULL,detail TEXT NOT NULL,source_doi TEXT NOT NULL,locator TEXT NOT NULL,PRIMARY KEY(person_key,source_id,detail));
CREATE TABLE source_audit_routes(person_key TEXT NOT NULL,source_id TEXT NOT NULL,term_id TEXT NOT NULL,relation TEXT NOT NULL CHECK(relation IN ('exactMatch','broadMatch')),origin TEXT NOT NULL,PRIMARY KEY(person_key,source_id,term_id,relation));
CREATE TABLE source_audit_atrium(person_key TEXT PRIMARY KEY,source_id TEXT NOT NULL,source_label TEXT NOT NULL,source_words TEXT NOT NULL,criteria_limits TEXT NOT NULL,source_doi TEXT NOT NULL,locator TEXT NOT NULL);
CREATE TABLE source_audit_laterality_parts(person_key TEXT NOT NULL,parent_source_id TEXT NOT NULL,part_id TEXT PRIMARY KEY,source_words TEXT NOT NULL,compartment TEXT NOT NULL,polarity TEXT NOT NULL);
CREATE VIEW audited_laterality_parts AS SELECT * FROM source_audit_laterality_parts;
CREATE VIEW audited_source_findings AS SELECT * FROM source_audit_findings;
CREATE VIEW audited_open_atrium_search AS SELECT person_key,source_id,'single_common_atrium' AS source_search_key,source_label,source_words,criteria_limits,source_doi,locator,'open_source_description_only' AS semantic_status FROM source_audit_atrium;
CREATE VIEW audited_candidate_search AS
 SELECT person_id AS person_key,term_id,relation,search_origin AS origin,'fixed_pilot' AS semantic_status,assertion_id AS source_id FROM phenotype_search
 UNION ALL SELECT person_id,term_id,relation,search_origin,'fixed_pilot',observation_id FROM laterality_search
 UNION ALL SELECT person_key,term_id,relation,origin,semantic_status,source_id FROM expanded_person_search
 UNION ALL SELECT person_key,term_id,relation,origin,'reviewed_source_route_not_accepted_row',source_id FROM source_audit_routes;
CREATE VIEW audited_exact_person_search AS SELECT DISTINCT person_key,term_id,relation FROM audited_candidate_search WHERE relation='exactMatch';
CREATE VIEW audited_exact_source_search AS SELECT DISTINCT person_key,term_id,relation,source_id,origin,semantic_status FROM audited_candidate_search WHERE relation='exactMatch';
CREATE VIEW audited_source_description_search AS SELECT person_key,finding_id AS source_id,label,source_words,CASE WHEN semantic_status='atrium' THEN 'open_source_description_only' ELSE semantic_status END AS semantic_status,source_doi,locator FROM source_audit_findings UNION ALL SELECT person_key,source_id,source_label,source_words,'open_source_description_only',source_doi,locator FROM source_audit_atrium WHERE source_id NOT IN (SELECT finding_id FROM source_audit_findings);
""")
    for r in s['findings']:
        db.execute('INSERT INTO source_audit_findings VALUES(?,?,?,?,?,?,?,?,?,?)',(r['finding_id'],r['person_key'],r['label'],r['source_words'],r['source_doi'],r['locator'],r['timing_method'],r['status'],r['unreviewed_term'],canon(r)))
    db.executemany('INSERT INTO source_audit_context VALUES(?,?,?,?,?)',s['context'])
    db.executemany('INSERT INTO source_audit_atrium VALUES(?,?,?,?,?,?,?)',s['atrium'])
    db.executemany('INSERT INTO source_audit_laterality_parts VALUES(?,?,?,?,?,?)',s['laterality_parts'])
    routes=route_bindings(s['findings'])+[(p,i,t,k,'PI_approved_subtype_search_only') for p,i,t,k,_ in s['additional_routes']]
    db.executemany('INSERT INTO source_audit_routes VALUES(?,?,?,?,?)',routes)
def compare(db,before,oracle,s,scope):
    after=memberships(db,'audited_candidate_search');exact=memberships(db,'audited_exact_person_search')
    old_exact=collections.defaultdict(set)
    for p,t in db.execute("SELECT person_key,term_id FROM expanded_combined_candidate_search WHERE relation='exactMatch'"):old_exact[t].add(p)
    delta=collections.defaultdict(set);ed=collections.defaultdict(set)
    for p,t,r in db.execute('SELECT person_key,term_id,relation FROM source_audit_routes'):
        delta[t].add(p)
        if r=='exactMatch':ed[t].add(p)
    for t in set(before)|set(after)|set(delta):
        require(after[t]==before[t]|delta[t],'unplanned search membership change '+t)
        require(exact[t]==old_exact[t]|ed[t],'unplanned exact membership '+t)
    for term,people in scope['exact_memberships'].items():
        require({x[0] for x in db.execute('SELECT person_key FROM audited_exact_person_search WHERE term_id=?',(term,))}==set(people),'specified exact-only membership mismatch')
    for p,t,r,i in db.execute("SELECT person_key,term_id,relation,source_id FROM source_audit_routes"):
        require(db.execute('SELECT count(*) FROM audited_candidate_search WHERE person_key=? AND term_id=? AND relation=? AND source_id=?',(p,t,r,i)).fetchone()[0]>0,'reviewed route lacks source retrieval')
    require(db.execute('SELECT count(*) FROM audited_source_description_search WHERE source_id IN (SELECT finding_id FROM source_audit_findings)').fetchone()[0]==scope['expected_findings'],'new source observation not retrievable')
    checks=[]
    for r in oracle:
        t=r['term_id'];old=before[t];new=after[t]
        expected_n=int(r['if_approved_people'] or r['all44_proposed_people'])
        expected_f=interval(r['if_approved_families'] or r['all44_proposed_families'])
        more=set(filter(None,', '.join([r['added_exact'],r['added_broad'],r['if_question_approved_adds']]).replace(' ','').split(',')))
        require(len(old)==int(r['all44_now_people']) and family_bounds(db,old)==interval(r['all44_now_families']),'old independent count discrepancy '+t)
        require(new-old==more and len(new)==expected_n and family_bounds(db,new)==expected_f,'new independent count discrepancy '+t)
        require(len(exact[t]-old_exact[t])==len(set(filter(None,r['added_exact'].replace(' ','').split(',')))),'exact additions differ '+t)
        checks.append(dict(term_id=t,before=sorted(old),after=sorted(new),new=sorted(new-old),exact=sorted(exact[t]),before_families=family_bounds(db,old),after_families=family_bounds(db,new)))
    atr={r[0] for r in db.execute('SELECT person_key FROM audited_open_atrium_search')}
    require(atr==set(scope['atrium_people']) and family_bounds(db,atr)==tuple(scope['atrium_families']) and not exact['HP:0011565'],'atrium source-only or exact membership mismatch')
    require(not db.execute("SELECT COUNT(*) FROM source_audit_routes WHERE term_id='HP:0011565'").fetchone()[0],'atrium HPO promotion forbidden')
    return checks,sorted(atr)
def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('base','source','agent-a','agent-b','hpo','scope','prior-zip','review-zip'):
        p.add_argument('--'+k,type=Path,required=True);p.add_argument('--'+k+'-sha256',required=True)
    p.add_argument('--output',type=Path,required=True);a=p.parse_args(argv)
    for k in ('base','source','agent_a','agent_b','hpo','scope','prior_zip','review_zip'):require(sha(getattr(a,k))==getattr(a,k+'_sha256'),'digest mismatch '+k)
    require(not a.output.exists(),'output exists')
    s=json.loads(a.source.read_text());scope=json.loads(a.scope.read_text());hpo=set()
    prior,old_scope,review_rows=verified_previous(a.prior_zip,a.review_zip)
    corrections=validate_text_revision(s,scope,prior,old_scope,review_rows,a.review_zip_sha256)
    for chunk in a.hpo.read_text().split('\n[Term]\n')[1:]:
        match=re.search(r'^id: (HP:\d{7})$',chunk,re.M)
        if match and not re.search(r'^is_obsolete: true$',chunk,re.M):hpo.add(match.group(1))
    with zipfile.ZipFile(a.agent_a) as z:
        for n,h in json.loads(z.read('manifest.json')).items():require(hashlib.sha256(z.read(n)).hexdigest()==h,'Agent A extraction member mismatch')
        src=tsv(z,'pilot_source_extraction.tsv')
    with zipfile.ZipFile(a.agent_b) as z:
        for line in z.read('SHA256SUMS.txt').decode().splitlines():
            h,n=line.split(maxsplit=1);require(hashlib.sha256(z.read(n.strip())).hexdigest()==h,'Agent B reconciliation member mismatch')
        expected=tsv(z,'4_proposed_additions.tsv');oracle=tsv(z,'2_search_reconciliation.tsv');words=tsv(z,'1_observation_reconciliation.tsv')
    require(s['approval']['source_extraction_sha256']==a.agent_a_sha256 and s['approval']['agentB_reconciliation_sha256']==a.agent_b_sha256,'approval sources not pinned')
    with sqlite3.connect(f'file:{a.base.resolve()}?mode=ro',uri=True) as old:
        orig=snap(old);objects=inventory(old);before=memberships(old,'expanded_combined_candidate_search');valid_source(old,s,expected,src,hpo,words,scope)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=a.output.parent) as td:
        d=Path(td)/'complete';d.mkdir();dbpath=d/'staging.sqlite';shutil.copyfile(a.base,dbpath)
        with sqlite3.connect(dbpath) as db:
            add(db,s);require(all(x in inventory(db) for x in objects),'signed base object changed')
            now=snap(db);require(all(now[k]==v for k,v in orig.items()),'signed base rows or views changed')
            require(db.execute('PRAGMA integrity_check').fetchone()[0]=='ok','SQLite integrity check')
            checks,atr=compare(db,before,oracle,s,scope)
        report=dict(status='unsigned_staging_candidate_independent_agent_B_review_required',scope='staged findings only; no central or grades; source observations only',signed_base_sha256=a.base_sha256,source_sha256=a.source_sha256,agent_a_sha256=a.agent_a_sha256,agent_b_sha256=a.agent_b_sha256,hpo_sha256=a.hpo_sha256,scope_sha256=a.scope_sha256,prior_zip_sha256=a.prior_zip_sha256,review_zip_sha256=a.review_zip_sha256,reviewed_text_corrections=len(corrections),original_objects=len(objects),source_findings=len(s['findings']),source_people=len({r['person_key'] for r in s['findings']}),open_pending_mapping_or_timing=scope['semantic_counts']['open'],source_only_atrium_additions=scope['semantic_counts']['atrium'],linked_laterality_parts=len(s['laterality_parts']),combined_atrium_open=atr,exact_atrium=[],queries=checks,production_authorized=False)
        (d/'audit.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n');d.rename(a.output)
    print(canon({'findings':len(s['findings']),'queries':len(checks),'source_only_atrium_people':len(atr),'old_objects':len(objects)}))
if __name__=='__main__':main()
