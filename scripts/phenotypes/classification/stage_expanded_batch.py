#!/usr/bin/env python3
"""Bounded expanded, additive staging candidate. No production connectivity.

The separately frozen Agent B expectation is a test oracle, never an input
generator. A separate user-approved delta can enable named search-only routes.
An input hash identifies candidate bytes, not independent review or approval.
A separately verified independent review contract is mandatory for all writes.
"""
from __future__ import annotations
import argparse, collections, hashlib, json, re, shutil, sqlite3, tempfile
from pathlib import Path
from accepted_record_registry import record_key, recorded_hpo_id, require
import expanded_review_contract as review

# Source phenotype semantics (not ontology traversal). The mapping keys are
# reviewed concepts, and the row label/term is checked independently.
ROUTES = {
    'complete_unbalanced_avsd': {'HP:0006695':'broadMatch','HP:0001674':'broadMatch','HP:0011579':'broadMatch'},
    'avsd_unspecified': {'HP:0006695':'exactMatch'},
    'avsd_complete': {'HP:0006695':'broadMatch','HP:0001674':'exactMatch'},
    'tof_with_pa': {'HP:0012516':'exactMatch'},
    'left_svc_coronary_sinus': {'HP:0011670':'conditionalMatch'},
    'single_atrium': {'HP:0011565':'openCloseMatch'},
    'asd': {'HP:0001631':'exactMatch'},
    'vsd': {'HP:0001629':'exactMatch'},
    'vsd_muscular': {'HP:0001629':'broadMatch','HP:0011623':'exactMatch'},
    'persistent_left_svc': {'HP:0005301':'exactMatch'},
    'pa_stenosis_unspecified': {'HP:0004415':'exactMatch'},
    'pa_stenosis_peripheral': {'HP:0004415':'broadMatch','HP:0004969':'exactMatch'},
    'pa_stenosis_main': {'HP:0004415':'broadMatch'},
    'pa_stenosis_branch': {'HP:0004415':'broadMatch'},
    'pa_hypoplasia_unspecified': {'HP:0004971':'exactMatch'},
    'pa_hypoplasia_left': {'HP:0004971':'broadMatch'},
}
LABEL_SCOPE = {
    'Atrioventricular septal defect':'HP:0006695',
    'Complete atrioventricular septal defect':'HP:0001674',
    'Unbalanced atrioventricular septal defect':'HP:0011579',
    'Tetralogy of Fallot with pulmonary atresia':'HP:0012516',
    'Left superior vena cava draining to coronary sinus':'HP:0011670',
    'Single atrium':'HP:0011565',
    'Atrial septal defect':'HP:0001631',
    'Ventricular septal defect':'HP:0001629',
    'Muscular ventricular septal defect':'HP:0011623',
    'Persistent left superior vena cava':'HP:0005301',
    'Pulmonary artery stenosis':'HP:0004415',
    'Peripheral pulmonary artery stenosis':'HP:0004969',
    'Main pulmonary artery stenosis':'HP:0004415',
    'Pulmonary artery hypoplasia':'HP:0004971',
    'Left pulmonary artery hypoplasia':'HP:0004971',
    'Pulmonary artery atresia':'HP:0004935',
    'Patent ductus arteriosus':'HP:0001643',
    'Tetralogy of Fallot':'HP:0001636',
}
RULES = {'left_svc_coronary_sinus_broad':'HP:0005301','tof_with_pa_broad':'HP:0001636'}
REQUIRED_QUERY_IDS = {'HP:0001629','HP:0001631','HP:0001636','HP:0001642','HP:0001643','HP:0001651','HP:0001669','HP:0001674','HP:0001719','HP:0004415','HP:0004935','HP:0004969','HP:0004971','HP:0005301','HP:0006695','HP:0010445','HP:0011565','HP:0011577','HP:0011579','HP:0011623','HP:0011670','HP:0012516','HP:0034350'}
ROW_FIELDS={'central_label':'CHD disease / phenotype','gene':'Gene','hpo_assignment':'HPO assignment','uberon_assignment':'UBERON assignment','inheritance':'Mode of inheritance','decision':'Decision','manual_review':'Manual Review','genetic_evidence':'Genetic evidence','case_level_genetic_support':'Case-level genetic support','cardiac_feature_evidence':'Cardiac feature evidence','central_url':'url'}

def canon(obj): return json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(',',':'))
def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def checked_json(path,digest):
    require(sha(path)==digest, f'digest mismatch: {Path(path).name}')
    return review.strict_json(Path(path).read_bytes())
def index(rows,key):
    result={r[key]:r for r in rows}
    require(len(result)==len(rows),f'duplicate {key}')
    return result
def as_set(v): return set(v or [])
def keys(persons, subset):
    return {persons[p]['family_key'] for p in subset}
def family_range(persons,subset):
    subset=set(subset)
    families=keys(persons,subset)
    possible=collections.defaultdict(set)
    for p in subset:
        x=persons[p]
        if x.get('uncertain_family_group'):
            possible[x['uncertain_family_group']].add(x['family_key'])
    low=len(families)-sum(max(len(g)-1,0) for g in possible.values())
    return low,len(families)
def hpo_labels(path):
    labels={}
    for block in Path(path).read_text().split('\n[Term]\n')[1:]:
        m=re.search(r'(?m)^id: (HP:\d{7})$',block)
        n=re.search(r'(?m)^name: (.*)$',block)
        if m and n and not re.search(r'(?m)^is_obsolete: true$',block):
            labels[m.group(1)]=n.group(1)
    return labels
def validate_site(f):
    c=f['concept']
    if c.startswith('pa_'):
        require(f['site']=='pulmonary_artery','arterial phenotype has wrong site')
        levels={'pa_stenosis_unspecified':'not_reported','pa_stenosis_peripheral':'peripheral',
                'pa_stenosis_main':'main_arteries_plural','pa_stenosis_branch':'branch_unspecified',
                'pa_hypoplasia_unspecified':'not_reported','pa_hypoplasia_left':'not_reported'}
        require(f['level']==levels[c] and f['side'] in {'left','right','bilateral','not_reported'},'arterial level/side missing or wrong')
        if c=='pa_hypoplasia_left': require(f['side']=='left','explicit left side lost')
        if c in {'pa_stenosis_unspecified','pa_hypoplasia_unspecified','pa_stenosis_main'}:
            require(f['side']=='not_reported','unsupported arterial side refinement')
        if c=='pa_stenosis_main':require(f.get('conflict'),'source table/discussion discrepancy lost')
    if c=='left_svc_coronary_sinus':
        require(f['site']=='systemic_venous' and f['side']=='left' and f['level']=='coronary_sinus','specific SVC drainage lost')
    if c=='tof_with_pa':require(f['site']=='compound_conotruncal','combined TOF/PA scope lost')

def validate_laterality(persons, lat):
    by_person=collections.defaultdict(list)
    for x in lat.values():
        require(x['person_key'] in persons and all(x.get(k) for k in
                ('compartment','kind','source_description','source_doi','locator','polarity')),
                'missing laterality evidence')
        require(x['polarity'] in {'positive','negative','negative_for_dextrocardia',
                                  'partly_evaluated','unknown','recorded'},'unexpected polarity')
        if x['polarity'] in {'recorded','unknown'}:
            # A missingness entry is not an assessment. Use a constrained
            # sentinel; actual reported findings require a structured polarity.
            require(x['kind'] in {'status_not_reported','status_unspecified','assessment_not_reported'}
                and x['source_description'].strip().casefold() in {'not reported','not stated','unknown','not assessed'}
                and x['compartment'] in {'situs','not_stated'} and x['orientation'] is None
                and not x.get('assessment_scope') and not x.get('assessment_type'),
                'unknown/recorded entry must be a missingness sentinel, not an assessed result')
        if x['polarity']=='negative_for_dextrocardia':
            require(x['compartment']=='cardiac_position' and x['kind'] in {'levocardia','no_dextrocardia'},
                    'local cardiac-position negative requires explicit source scope')
            if x['kind']=='no_dextrocardia':
                require(x.get('assessment_type')=='explicit_laterality_assessment' and
                    isinstance(x.get('assessment_scope'),str) and x['assessment_scope'].strip(),
                    'local negative without explicit scoped assessment')
        if x['polarity'] in {'negative','partly_evaluated'}:
            require(isinstance(x.get('assessment_scope'),str) and x['assessment_scope'].strip(),
                    'reported negative/partial status lacks explicit assessment scope')
            require(x.get('assessment_type') in
                    {'explicit_laterality_assessment','source_explicit_negative_unspecified_sites'},
                    'negative/partial status requires a reviewer-classified explicit assessment')
            if x['polarity']=='partly_evaluated':
                require(x['assessment_type']=='explicit_laterality_assessment',
                        'partial status requires actual scoped evaluation, not an unspecified negative')
                require(x['compartment'] in {'cardiac_position','atrial_situs','thoracic','abdominal','situs'},
                        'partial evaluation requires specified laterality-relevant compartment')
        if x['compartment']=='cardiac_position':
            require(x['orientation'] in {'not_stated','intrinsic_orientation_documented',
                    'secondary_displacement','unresolved'},'unreviewed cardiac position')
        else:
            require(x['orientation'] is None,'non-position observation assigned orientation')
        by_person[x['person_key']].append(x)
    for p,x in persons.items():
        pols={o['polarity'] for o in by_person[p]}
        status=x['laterality_status']
        if status=='abnormal_documented':
            require('positive' in pols,'abnormal status lacks positive observation')
        elif status=='negative_as_reported':
            require('negative' in pols and not pols&{'positive','partly_evaluated'},
                    'negative as reported requires explicit negative, not partial or positive')
        elif status=='partly_evaluated':
            require(('partly_evaluated' in pols or ('negative_for_dextrocardia' in pols and 'negative' not in pols)) and 'positive' not in pols,
                    'partial status requires explicit laterality-relevant evaluation')
        elif status=='not_reported':
            require(not pols&{'positive','negative','partly_evaluated','negative_for_dextrocardia'},
                    'unreported status has assessed or positive laterality')
        else:
            raise ValueError('unknown laterality status')

def validate_data(source,central,expected,labels,approval,contract):
    review.validate_inputs(contract,source,central,expected,approval)
    require(source['schema']=='expanded_candidate_input_v2' and set(source)=={'schema','construction','persons','findings','laterality_observations','context_observations'},'unrecognized candidate schema or extra ontology input')
    persons=index(source['persons'],'person_key'); findings=index(source['findings'],'finding_id')
    lat=index(source['laterality_observations'],'laterality_id'); ctx=index(source['context_observations'],'context_id')
    rows={record_key(x):x for x in central};require(len(rows)==len(central),'duplicate central record')
    er=index(expected['rows'],'record_id'); ep=index(expected['people'],'person_key')
    require(set(er)==set(rows),'central scope differs from independent expectation')
    require(len(rows)==expected['totals']['rows'] and sum(r['Manual Review']=='Y' for r in rows.values())==expected['totals']['manual'],'batch row or manual count changed')
    require(set(persons)==set(ep),'person membership differs from independent expectation')
    require(len(findings)==expected['totals']['findings'],'finding count mismatch')
    require(set(approval['approved_rules'])<=set(RULES) and approval['locator'],'unreviewed search rule')
    require(len(approval['approved_rules'])==len(set(approval['approved_rules'])),'duplicate approval')
    require(set(approval['expected_delta'])==set(approval['approved_rules']),'approval lacks separately recorded expected delta')
    for rule,pp in approval['expected_delta'].items():
        require(isinstance(pp,list) and pp and len(pp)==len(set(pp)) and set(pp)<=set(ep),'invalid decision-bound expected people')
    require(set(expected['totals']) >= {'families_min','families_max','row_finding_links','row_person_links'},'missing coverage expectations')
    require(family_range(persons,persons)==(expected['totals']['families_min'],expected['totals']['families_max']),'family range mismatch')
    for p,x in persons.items():
        require(x['gene']==ep[p]['gene'] and x['laterality_status']==ep[p]['laterality_status'],'person gene/status mismatch')
        require(all(x.get(k) for k in ('source_doi','source_case','genotype','phase','timing','source_access','family_key')),'missing person evidence field')
        require(x['source_access']!='primary_verified_by_b' or ep[p]['source_access']=='primary read','false Agent B source confirmation')
    source_ids={(p['source_doi'],p['source_case']) for p in persons.values()}
    require(len(source_ids)==len(persons),'duplicate source person')
    # Source-reported scope, not genotype or routine imaging, determines status.
    validate_laterality(persons,lat)
    for x in ctx.values():
        require(x['person_key'] in persons and x['assertion_scope']=='context_only_no_new_accepted_pair' and x['locator'] and x['source_doi'],'unscoped context')
        if x['concept']=='ps_site_unknown':require(x['site']=='unspecified','source-unspecified PS relabelled')
        require(not x.get('record_ids'),'context converted to accepted finding')
    # Keep disagreements as at least two scoped source observations, not a single
    # harmonized conclusion. Required discordance patterns survive expectation.
    conflicts=collections.defaultdict(list)
    for x in lat.values():
        if x.get('discordance'):conflicts[x['discordance']].append(x)
    require(all(len(a)>=2 and len({x['kind'] for x in a})>=2 for a in conflicts.values()),'laterality disagreement collapsed')
    for a in conflicts.values():
        scopes={x.get('discordance_scope') for x in a}
        require(len(scopes)==1 and scopes<= {'between_publications','within_source'},'discordance scope missing or inconsistent')
        if 'between_publications' in scopes:
            require(len({x['source_doi'] for x in a})>=2,'cross-publication disagreement lost a report')
    for p,x in persons.items():
        if 'disagree' in x.get('caveat','').lower() or 'conflict' in x.get('caveat','').lower():
            require(any(any(y['person_key']==p for y in a) for a in conflicts.values()),'recorded discordance lost')
    cgroups=collections.defaultdict(list)
    for x in ctx.values():
        if x.get('conflict'):cgroups[x['conflict']].append(x)
    require(all(len(a)>=2 and len({x['concept'] for x in a})>=2 for a in cgroups.values()),'context disagreement collapsed')
    for x in expected['co_occurring_source_words']:
        if 'PS and PA disagree' in x['handling']:
            require(any({y['concept'] for y in a if y['person_key']==x['person']} >= {'ps_site_unknown','pulmonary_atresia'} for a in cgroups.values()),'expected discordant stenosis/atresia context missing')
    # Compare actual finding-to-accepted-row multiset with frozen oracle; the
    # source descriptions are Agent A's provenance summaries, not verbatim quotations.
    signature=lambda f:(f['person_key'],tuple(sorted(f['record_ids'])))
    require(collections.Counter(signature(f) for f in findings.values())==
            collections.Counter((f['person_key'],tuple(sorted(f['rows']))) for f in expected['findings']),
            'finding/row membership differs from independent expectation')
    # Reviewed source specificity is a second guard beyond row membership.
    # These are necessary literal qualifiers, not an NLP diagnosis system.
    # The frozen independent source words are evidence, not a generated map.
    reviewed_words=collections.defaultdict(list)
    for f in expected['findings']:
        reviewed_words[(f['person_key'],tuple(sorted(f['rows'])))].append(f['source_words'])
    qualifiers={
        'vsd_muscular':r'\bmuscular\b',
        'pa_stenosis_peripheral':r'\bperipheral\b',
        'pa_stenosis_branch':r'\bbranch\b',
        'pa_stenosis_main':r'\bmain pulmonary arter',
        'pa_hypoplasia_left':r'\bleft\b',
        'left_svc_coronary_sinus':r'\bcoronary sinus\b',
        'complete_unbalanced_avsd':r'\bunbalanced\b',
        'avsd_complete':r'\bcomplete\b',
        'single_atrium':r'\bsingle atrium\b',
    }
    links=[]; by_row=collections.defaultdict(set)
    for f in findings.values():
        require(f['person_key'] in persons and f['concept'] in ROUTES and f['source_description'] and f['source_doi'] and f['locator'],'unreviewed source concept or provenance')
        validate_site(f);require(len(f['record_ids'])==len(set(f['record_ids'])) and f['record_ids'],'duplicate or empty source scope')
        if f['concept'] in qualifiers:
            pattern=qualifiers[f['concept']]
            require(re.search(pattern,f['source_description'],re.I) is not None and
                    any(re.search(pattern,w,re.I) is not None for w in reviewed_words[signature(f)]),
                    'unsupported specific source qualifier')
        # The frozen expected timing is an independent source-review constraint.
        # A prenatally resolved finding must never be represented as present at birth.
        timing=ep[f['person_key']]['cardiac_timing'].lower()
        if 'prenatal only' in timing and 'closed in utero' in timing:
            require(f.get('timing')=='prenatal_only_closed_before_25_weeks' and 'closed in utero' in persons[f['person_key']]['timing'].lower(),'prenatal resolution or onset lost')
        for rid in f['record_ids']:
            r=rows[rid]
            require(r['Manual Review']=='Y' and r['Decision']=='Accept' and r['Gene']==persons[f['person_key']]['gene'],'manual scope/gene mismatch')
            h=recorded_hpo_id(r['HPO assignment']);label=r['CHD disease / phenotype']
            require(LABEL_SCOPE.get(label)==h and h in ROUTES[f['concept']] and h in labels,'source concept does not support accepted record')
            if label=='Main pulmonary artery stenosis':require(f['level']=='main_arteries_plural','main PA level lost')
            if label=='Left pulmonary artery hypoplasia':require(f['side']=='left','left PA side lost')
            links.append((f['finding_id'],rid,f['person_key'],h,ROUTES[f['concept']][h]))
            by_row[rid].add(f['person_key'])
    require(len(links)==expected['totals']['row_finding_links'] and sum(map(len,by_row.values()))==expected['totals']['row_person_links'],'typed link counts differ')
    records=[]
    for rid,r in rows.items():
        exp=er[rid]
        require(all(r[k]==exp[v] for v,k in ROW_FIELDS.items()),f'central scope or grade changed: {rid}')
        h=recorded_hpo_id(r['HPO assignment']);require(h in labels and LABEL_SCOPE.get(r['CHD disease / phenotype'])==h,'record HPO not checked')
        ext=r['Manual Review']=='N'
        if ext:
            require(not by_row[rid] and exp['people'] is None and r['Genetic evidence']=='Not assessed' and r['Case-level genetic support']=='Not assessed' and r['Review provenance']=='External annotation; independent review deferred' and r['External source provenance'],'external evidence or count/grade changed')
            count=0; lo=hi=0; exact=None; total_p=total_f=None; status='not_assessed'
        else:
            pp=by_row[rid]
            require(pp==as_set(exp['people']) and len(pp)==exp['people_numerator'],'person/row coverage mismatch')
            count=len(pp);lo,hi=family_range(persons,pp);exact=lo if lo==hi else None
            require(lo==exp['families_minimum'] and exact==exp['families_numerator'],'family coverage mismatch')
            total_p=exp['people_denominator'];total_f=exp['families_denominator']
            require(count==total_p and exact==total_f,'central count denominator mismatch')
            status='complete' if exact is not None else 'people_complete_family_total_unknown'
        records.append(dict(record_id=rid,manual_review=r['Manual Review'],gene=r['Gene'],phenotype=r['CHD disease / phenotype'],hpo_id=h,hpo_assignment=r['HPO assignment'],genetic_evidence=r['Genetic evidence'],case_support=r['Case-level genetic support'],feature_evidence=r['Cardiac feature evidence'],review_status=r['Review provenance'],reviewed_people=count,reviewed_families_min=lo,reviewed_families_max=hi,reviewed_families_exact=exact,total_reported_people=total_p,total_reported_families=total_f,coverage_status=status,laterality_assessment='not_assessed' if ext else 'case_level_records_available',central_detail=r))
    return persons,findings,lat,ctx,records,links

def routed_search(persons,findings,lat,ctx,links,approved):
    # Row-linked matches and reviewed search-only matches are distinct.
    out=[(p,h,rel,'accepted_row',fid,rid) for fid,rid,p,h,rel in links]
    for f in findings.values():
        p=f['person_key'];c=f['concept']
        if c in {'complete_unbalanced_avsd','avsd_complete'}:
            out.append((p,'HP:0006695','broadMatch','prior_approved_search_only',f['finding_id'],None))
        if c=='left_svc_coronary_sinus' and 'left_svc_coronary_sinus_broad' in approved:
            out.append((p,'HP:0005301','broadMatch','new_approved_search_only',f['finding_id'],None))
        if c=='tof_with_pa' and 'tof_with_pa_broad' in approved:
            out.append((p,'HP:0001636','broadMatch','new_approved_search_only',f['finding_id'],None))
    for x in lat.values():
        if x['compartment']=='cardiac_position' and x['kind']=='dextrocardia' and x['polarity']=='positive' and x['orientation']=='not_stated':
            out.append((x['person_key'],'HP:0001651','closeMatch','prior_approved_search_only',x['laterality_id'],None))
    for x in ctx.values():
        if x['concept']=='bilateral_svc':
            out.append((x['person_key'],'HP:0005301','broadMatch','prior_approved_search_only',x['context_id'],None))
    return list(dict.fromkeys(out))

def query_checks(search,records,persons,expected,pilot,approval_delta):
    queries=index(expected['searches'],'term_id')
    require(set(queries)==REQUIRED_QUERY_IDS,'independent query suite missing/extra')
    require(len(expected['guards'])==30,'missing independent guard suite')
    checks=[]
    for term,e in queries.items():
        ps={x[0] for x in search if x[1]==term}
        er=as_set(e['broad_people'])
        # Approval delta derived from specific source concept, not from candidate
        # input (the fixed approved new-batch expectations are externally recorded).
        for rule, people in approval_delta.items():
            if RULES[rule]==term:er.update(people)
        require(ps==er,f'query membership mismatch {term}: got {sorted(ps)}, expected {sorted(er)}')
        row_ps={x[0] for x in search if x[1]==term and x[3]=='accepted_row'}
        require(row_ps==as_set(e['row_linked_people']),f'row-linked membership differs {term}')
        ext={r['record_id'] for r in records if r['manual_review']=='N' and r['hpo_id']==term}
        require(ext==as_set(e['external_records_listed_separately']),f'external annotation mismatch {term}')
        orig={x[0] for x in pilot.execute('SELECT person_id FROM phenotype_search WHERE term_id=? UNION SELECT person_id FROM laterality_search WHERE term_id=?',(term,term))}
        # Per-pilot expectations include original broad/close mappings; scope is
        # not recuration. All original tables/views are also compared separately.
        require(orig==as_set(e['pilot_people']),f'pilot query mismatch {term}: {orig}')
        lo,hi=family_range(persons,ps)
        delta=len(er-as_set(e['broad_people']))
        expected_lo,expected_hi=family_range(persons,er)
        # Confirm frozen baseline interval and derive the approval-only interval
        # from documented family keys (one additional case need not be a new family).
        require(family_range(persons,as_set(e['broad_people']))==(e['broad_families_min'],e['broad_families_max']),'frozen family interval mismatch')
        require((lo,hi)==(expected_lo,expected_hi),'family interval mismatch')
        p_fam={r[0] for p in orig for r in pilot.execute('SELECT family_id FROM persons WHERE person_id=?',(p,))}
        require(len(orig)+len(ps)==e['combined_people_count']+delta and
                (len(p_fam)+e['broad_families_min'],len(p_fam)+e['broad_families_max'])==(e['combined_families_min'],e['combined_families_max']) and
                (len(p_fam)+lo,len(p_fam)+hi)==(len(p_fam)+expected_lo,len(p_fam)+expected_hi),'combined query count mismatch')
        checks.append(dict(term_id=term,new_people=sorted(ps),families_min=lo,families_max=hi,pilot_people=sorted(orig),combined_people=len(ps)+len(orig),combined_families_min=len(p_fam)+lo,combined_families_max=len(p_fam)+hi,external_records=sorted(ext),conditional_open_people=sorted({x[0] for x in search if x[1]==term and x[2] in {'conditionalMatch','openCloseMatch'}})))
    # Do not infer hierarchy, bilateral SVC, or specific valve site.
    require(not {x[0] for x in search if x[1] in {'HP:0033379','HP:0001696','HP:0001642','HP:0034350'}},'forbidden inferred query')
    return checks

def snapshots(db,names=None):
    out={}
    for typ,name,sql in db.execute("SELECT type,name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY name"):
        if typ not in {'table','view'} or names is not None and name not in names:continue
        q='"'+name.replace('"','""')+'"'
        values=db.execute('SELECT * FROM '+q).fetchall()
        out[name]=(sql,sorted(map(repr,values)))
    return out

def add_tables(db,persons,findings,lat,ctx,records,links,search):
    db.executescript("""
CREATE TABLE expanded_person(person_key TEXT PRIMARY KEY,family_key TEXT NOT NULL,uncertain_family_group TEXT,gene TEXT NOT NULL,laterality_status TEXT NOT NULL,detail TEXT NOT NULL);
CREATE TABLE expanded_finding(finding_id TEXT PRIMARY KEY,person_key TEXT NOT NULL REFERENCES expanded_person,concept TEXT NOT NULL,source_description TEXT NOT NULL,site TEXT,level TEXT,side TEXT,timing TEXT,detail TEXT NOT NULL);
CREATE TABLE expanded_laterality(laterality_id TEXT PRIMARY KEY,person_key TEXT NOT NULL REFERENCES expanded_person,compartment TEXT NOT NULL,kind TEXT NOT NULL,polarity TEXT NOT NULL,orientation TEXT,detail TEXT NOT NULL);
CREATE TABLE expanded_context(context_id TEXT PRIMARY KEY,person_key TEXT NOT NULL REFERENCES expanded_person,concept TEXT NOT NULL,detail TEXT NOT NULL);
CREATE TABLE expanded_record(record_id TEXT PRIMARY KEY,manual_review TEXT NOT NULL CHECK(manual_review IN ('Y','N')),gene TEXT NOT NULL,phenotype TEXT NOT NULL,hpo_id TEXT NOT NULL,genetic_evidence TEXT NOT NULL,case_support TEXT NOT NULL,feature_evidence TEXT NOT NULL,reviewed_people INTEGER NOT NULL,reviewed_families_min INTEGER NOT NULL,reviewed_families_max INTEGER NOT NULL,reviewed_families_exact INTEGER,total_reported_people INTEGER,total_reported_families INTEGER,coverage_status TEXT NOT NULL,laterality_assessment TEXT NOT NULL,detail TEXT NOT NULL,
CHECK(reviewed_families_min<=reviewed_families_max),
CHECK((manual_review='N' AND reviewed_people=0 AND reviewed_families_min=0 AND reviewed_families_max=0 AND reviewed_families_exact IS NULL AND total_reported_people IS NULL AND total_reported_families IS NULL AND laterality_assessment='not_assessed' AND genetic_evidence='Not assessed' AND case_support='Not assessed') OR (manual_review='Y' AND reviewed_people>0)));
CREATE TABLE expanded_finding_record(finding_id TEXT REFERENCES expanded_finding,record_id TEXT REFERENCES expanded_record,person_key TEXT REFERENCES expanded_person,hpo_id TEXT NOT NULL,relation TEXT NOT NULL,PRIMARY KEY(finding_id,record_id));
CREATE TABLE expanded_search(person_key TEXT REFERENCES expanded_person,term_id TEXT NOT NULL,relation TEXT NOT NULL,origin TEXT NOT NULL,source_id TEXT NOT NULL,record_id TEXT REFERENCES expanded_record);
CREATE VIEW expanded_record_retrieval AS SELECT record_id,gene,phenotype,hpo_id,manual_review,genetic_evidence,case_support,feature_evidence,coverage_status FROM expanded_record;
CREATE VIEW expanded_pair_people AS SELECT DISTINCT record_id,person_key FROM expanded_finding_record;
CREATE VIEW expanded_person_search AS SELECT s.person_key,term_id,relation,origin,source_id,record_id,CASE WHEN relation='openCloseMatch' THEN 'open_candidate' WHEN relation='conditionalMatch' THEN 'conditional_candidate' ELSE 'reviewed_route' END AS semantic_status,json_extract(p.detail,'$.source_access') AS source_access FROM expanded_search s JOIN expanded_person p USING(person_key);
CREATE VIEW expanded_combined_candidate_search AS SELECT person_id AS person_key,term_id,relation,search_origin AS origin,'fixed_pilot' AS semantic_status FROM phenotype_search UNION ALL SELECT person_id,term_id,relation,search_origin,'fixed_pilot' FROM laterality_search UNION ALL SELECT person_key,term_id,relation,origin,semantic_status FROM expanded_person_search;
CREATE VIEW expanded_exact_person_search AS SELECT person_key,term_id,source_id,record_id FROM expanded_person_search WHERE relation='exactMatch' AND origin='accepted_row';
CREATE VIEW expanded_family_coverage AS SELECT record_id,reviewed_people,reviewed_families_min,reviewed_families_max,reviewed_families_exact,total_reported_people,total_reported_families,coverage_status,laterality_assessment FROM expanded_record;
""")
    db.executemany('INSERT INTO expanded_person VALUES(?,?,?,?,?,?)',[(p['person_key'],p['family_key'],p['uncertain_family_group'],p['gene'],p['laterality_status'],canon(p)) for p in persons.values()])
    db.executemany('INSERT INTO expanded_finding VALUES(?,?,?,?,?,?,?,?,?)',[(f['finding_id'],f['person_key'],f['concept'],f['source_description'],f['site'],f['level'],f['side'],f['timing'],canon(f)) for f in findings.values()])
    db.executemany('INSERT INTO expanded_laterality VALUES(?,?,?,?,?,?,?)',[(l['laterality_id'],l['person_key'],l['compartment'],l['kind'],l['polarity'],l['orientation'],canon(l)) for l in lat.values()])
    db.executemany('INSERT INTO expanded_context VALUES(?,?,?,?)',[(c['context_id'],c['person_key'],c['concept'],canon(c)) for c in ctx.values()])
    fields=('record_id','manual_review','gene','phenotype','hpo_id','genetic_evidence','case_support','feature_evidence','reviewed_people','reviewed_families_min','reviewed_families_max','reviewed_families_exact','total_reported_people','total_reported_families','coverage_status','laterality_assessment')
    db.executemany('INSERT INTO expanded_record VALUES('+','.join('?' for _ in range(len(fields)+1))+')',[tuple(r[k] for k in fields)+(canon(r),) for r in records])
    db.executemany('INSERT INTO expanded_finding_record VALUES(?,?,?,?,?)',links)
    db.executemany('INSERT INTO expanded_search VALUES(?,?,?,?,?,?)',search)
    require(db.execute("SELECT COUNT(*) FROM expanded_finding_record f JOIN expanded_record r USING(record_id) WHERE r.manual_review='N'").fetchone()[0]==0,'external row acquired person')
    require(db.execute("SELECT COUNT(*) FROM expanded_exact_person_search WHERE term_id IN ('HP:0011565','HP:0011670')").fetchone()[0]==0,'open or conditional annotation labelled exact')
    require(not db.execute('PRAGMA foreign_key_check').fetchall() and db.execute('PRAGMA integrity_check').fetchone()[0]=='ok','SQLite integrity failure')

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    for x in ('source','central','expectations','approval','pilot','hpo','output'):p.add_argument('--'+x,type=Path,required=True)
    for x in ('source','central','expectations','approval','pilot','hpo'):p.add_argument('--'+x+'-sha256',required=True)
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--review-contract',type=Path)
    mode.add_argument('--accepted-reference-zip',type=Path)
    p.add_argument('--trusted-review-contract-sha256')
    p.add_argument('--review-attestation',type=Path)
    p.add_argument('--trusted-review-attestation-sha256')
    p.add_argument('--reviewer-frozen-extraction',type=Path)
    p.add_argument('--reviewer-reconciliation',type=Path)
    p.add_argument('--review-signature-zip',type=Path)
    p.add_argument('--trusted-review-signature-sha256')
    a=p.parse_args(argv)
    if a.review_contract:
        require(not a.review_signature_zip and not a.trusted_review_signature_sha256 and
                a.trusted_review_contract_sha256 and a.review_attestation and a.trusted_review_attestation_sha256
                and a.reviewer_frozen_extraction and a.reviewer_reconciliation,
                'future contract mode requires independent attestation and frozen reviewer evidence with trusted pins')
        contract=review.load_contract(a.review_contract,a.trusted_review_contract_sha256,a.review_attestation,
                 a.trusted_review_attestation_sha256,a.reviewer_frozen_extraction,a.reviewer_reconciliation,
                 {sha(getattr(a,k)) for k in ('source','central','expectations','approval','pilot','hpo')})
        trust_mode='independently reviewed explicit contract'
        trust_digest=a.trusted_review_contract_sha256
        attestation_digest=a.trusted_review_attestation_sha256
    else:
        require(a.review_signature_zip and a.trusted_review_signature_sha256
                and not any((a.trusted_review_contract_sha256,a.review_attestation,a.trusted_review_attestation_sha256,
                    a.reviewer_frozen_extraction,a.reviewer_reconciliation)),
                'signed reference requires separate trusted reviewer ZIP digest and no future-contract arguments')
        contract=review.load_accepted_reference(a.accepted_reference_zip,a.review_signature_zip,
                                                 a.trusted_review_signature_sha256)
        trust_mode='projection from independently accepted manifest and detached review'
        trust_digest=a.trusted_review_signature_sha256
        attestation_digest=None
    require(not a.output.exists(),'output already exists')
    source=checked_json(a.source,a.source_sha256);central=checked_json(a.central,a.central_sha256)
    expected=checked_json(a.expectations,a.expectations_sha256);approval=checked_json(a.approval,a.approval_sha256)
    require(sha(a.pilot)==a.pilot_sha256 and sha(a.hpo)==a.hpo_sha256,'pilot or HPO authority digest mismatch')
    require(a.pilot_sha256==contract['pilot_sha256'] and a.hpo_sha256==contract['hpo_sha256'],'reviewed pilot/HPO authority differs')
    labels=hpo_labels(a.hpo)
    require(all(x in labels for x in REQUIRED_QUERY_IDS|{h for t in ROUTES.values() for h in t}),'pinned nonobsolete HPO IDs missing')
    data=validate_data(source,central,expected,labels,approval,contract)
    pilot=sqlite3.connect(f'file:{a.pilot.resolve()}?mode=ro',uri=True)
    require(review.object_inventory(pilot)==contract['object_binding']['pilot'],'review contract pilot object inventory inconsistent with pinned pilot')
    require(contract['view_binding']['pilot_view_names']==sorted(n for n, in pilot.execute(
            "SELECT name FROM sqlite_master WHERE type='view'")),
            'review contract pilot view inventory disagrees with pinned pilot')
    old=snapshots(pilot);require(not set(data[0])&{x[0] for x in pilot.execute('SELECT person_id FROM persons')},'person overlap with pilot')
    baseline=routed_search(*data[:4],data[5],set())
    base_checks=query_checks(baseline,data[4],data[0],expected,pilot,{})
    approved=set(approval['approved_rules']);search=routed_search(*data[:4],data[5],approved)
    checks=query_checks(search,data[4],data[0],expected,pilot,approval['expected_delta'])
    review.validate_relations(contract,data[5],baseline,search)
    pilot.close()
    a.output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.expanded-candidate-',dir=a.output.parent) as td:
        target=Path(td)/'complete';target.mkdir();db_path=target/'staging.sqlite';shutil.copyfile(a.pilot,db_path)
        with sqlite3.connect(db_path) as db:
            db.execute('PRAGMA foreign_keys=ON')
            add_tables(db,*data,search)
            review.validate_persisted(db,contract,source,expected,approval,data[4],pilot_path=a.pilot)
            require(snapshots(db,set(old))==old,'fixed pilot SQL definitions or data changed')
            for c in checks:
                actual={r[0] for r in db.execute('SELECT DISTINCT person_key FROM expanded_combined_candidate_search WHERE term_id=?',(c['term_id'],))}
                require(actual==set(c['pilot_people'])|set(c['new_people']),'actual SQL query membership differs')
        audit=dict(status='candidate_staging_not_production',search_scope='staged findings only',source_sha256=a.source_sha256,central_sha256=a.central_sha256,independent_expectations_sha256=a.expectations_sha256,approval_sha256=a.approval_sha256,pilot_sha256=a.pilot_sha256,hpo_sha256=a.hpo_sha256,unchanged_pilot_sql_objects=len(old),rows=len(data[4]),people=len(data[0]),findings=len(data[1]),finding_row_links=len(data[5]),person_row_links=len({(x[1],x[2]) for x in data[5]}),families_min=family_range(data[0],data[0])[0],families_max=family_range(data[0],data[0])[1],baseline_queries=base_checks,approved_queries=checks,source_access_limits={'by_person':{p['person_key']:{'source_access':p['source_access'],'caveat':p.get('caveat','')} for p in data[0].values()},'mapping':'Open and conditional row-linked candidates are not exact. Consult each reviewed source_access/caveat for scope.'},independent_contract={'mode':trust_mode,'trusted_digest':trust_digest,'trusted_attestation_digest':attestation_digest,'canonical_contract_sha256':review.digest(contract),'reviewer':contract['reviewer'],'review_locator':contract['review_locator'],'scope':contract['scope']},approval_locator=approval['locator'],review_note='New engineering validation replay; the independent input/relationship contract is bounded to its review scope. This output itself is not an independently signed import lock. No production/backfill.')
        (target/'audit.json').write_text(json.dumps(audit,indent=2,ensure_ascii=False)+'\n')
        target.rename(a.output)
    print(canon({'status':audit['status'],'rows':audit['rows'],'people':audit['people'],'findings':audit['findings'],'queries':len(checks),'unchanged_pilot_sql_objects':len(old)}))

if __name__=='__main__':main()
