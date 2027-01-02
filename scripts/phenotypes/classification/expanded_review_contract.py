"""Full-field independently reviewed contracts for additive staging.

A hash supplied by a batch preparer is not independent approval. The caller must
obtain a trusted digest from the independent review record outside the candidate
bundle. For the signed reference adapter, that digest pins the detached reviewer
ZIP, which in turn pins the accepted candidate ZIP and manifest. A future
reviewer must publish a full-field contract, independent frozen extraction and
reconciliation, and a separate review attestation with independently pinned digests.
Neither path claims cryptographic proof of reviewer identity or production
authorization; caller verifies reviewer provenance in the SCUTER log.
"""
from __future__ import annotations
import hashlib
import json
import re
import sqlite3
import unicodedata
import zipfile
from pathlib import Path

from accepted_record_registry import record_key, require

SCHEMA = 'expanded_review_contract_v3'
SOURCE_SECTIONS = {'persons':'person_key','findings':'finding_id',
                   'laterality_observations':'laterality_id',
                   'context_observations':'context_id'}

def canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True,
                      separators=(',',':'), allow_nan=False).encode('utf-8')

def digest_bytes(data):
    return hashlib.sha256(data).hexdigest()

def digest(obj):
    return digest_bytes(canonical(obj))

def hex_digest(value):
    return isinstance(value, str) and re.fullmatch(r'[0-9a-f]{64}',value) is not None

def checked_bytes(path, sha256):
    require(hex_digest(sha256), 'missing or malformed externally trusted digest')
    data=Path(path).read_bytes()
    require(digest_bytes(data)==sha256, f'trusted digest mismatch: {Path(path).name}')
    return data

def strict_json(data):
    def no_dupes(pairs):
        mapping={}
        for k,v in pairs:
            require(k not in mapping, f'duplicate JSON key: {k}')
            mapping[k]=v
        return mapping
    def no_constant(value):
        raise ValueError(f'invalid JSON constant {value}')
    return json.loads(data, object_pairs_hook=no_dupes, parse_constant=no_constant)

def row_digests(rows, key):
    out={}
    for row in rows:
        k=key(row)
        require(isinstance(k,str) and k and k not in out,'missing or duplicate contract key')
        out[k]=digest(row)  # Includes every field, presence, null, and nested value.
    return out

def input_binding(source, central, expectations, approval):
    require(set(source)==set(SOURCE_SECTIONS)|{'schema','construction'},'unrecognized source contract fields')
    return {
        'source_metadata':digest({k:v for k,v in source.items() if k not in SOURCE_SECTIONS}),
        'source_records':{k:row_digests(source[k],lambda x, field=field:x[field])
                          for k,field in SOURCE_SECTIONS.items()},
        'central_records':row_digests(central,record_key),
        'expectations_sha256_canonical':digest(expectations),
        'approval_sha256_canonical':digest(approval),
    }

def relation_binding(links, baseline, approved):
    def normalized(seq):
        # Counter preserves multiplicity, so duplicated links cannot disappear.
        return sorted((list(row) for row in seq),key=canonical)
    return {'finding_links':normalized(links),
            'baseline_search':normalized(baseline),
            'approved_search':normalized(approved)}

def view_binding(pilot_db, expanded_db):
    """Exact sqlite_master definitions of all added views, not query results."""
    before={name:sql for name,sql in pilot_db.execute("SELECT name,sql FROM sqlite_master WHERE type='view'")}
    after={name:sql for name,sql in expanded_db.execute("SELECT name,sql FROM sqlite_master WHERE type='view'")}
    require(all(after.get(n)==sql for n,sql in before.items()),'fixed pilot view definitions changed')
    return {'pilot_view_names':sorted(before),'added_views':{n:sql for n,sql in after.items() if n not in before}}

def object_inventory(db):
    # Include all persisted objects, including autoindexes with NULL SQL.
    # Do not compare execution-dependent root page numbers.
    return [list(r) for r in db.execute(
        "SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name")]

def make_contract(*,preparer,preparer_id,reviewer,reviewer_id,review_locator,scope,source,central,expectations,approval,
                  finding_links,baseline_search,approved_search,pilot_sha256,hpo_sha256,views,review_evidence,objects,pilot_objects):
    """Construct candidate contract only; construction does not confer approval."""
    return {'schema':SCHEMA,'preparer':preparer,'preparer_id':preparer_id,'reviewer':reviewer,
            'reviewer_id':reviewer_id,'review_locator':review_locator,'scope':scope,
            'input_binding':input_binding(source,central,expectations,approval),
            'relation_binding':relation_binding(finding_links,baseline_search,approved_search),
            'pilot_sha256':pilot_sha256,'hpo_sha256':hpo_sha256,'view_binding':views,
            'review_evidence':review_evidence,'object_binding':{'pilot':pilot_objects,'staged':objects}}

def validate_shape(contract):
    require(set(contract)=={'schema','preparer','preparer_id','reviewer','reviewer_id','review_locator',
        'scope','input_binding','relation_binding','pilot_sha256','hpo_sha256','view_binding','review_evidence','object_binding'} and
        contract['schema']==SCHEMA,'invalid review contract version or fields')
    require(all(isinstance(contract[x],str) and contract[x].strip() for x in
                ('preparer','preparer_id','reviewer','reviewer_id','review_locator','scope')),
            'missing independent review metadata')
    norm=lambda x:re.sub(r'[^a-z0-9]','',x.casefold())
    require(contract['preparer_id']=='agent_a' and contract['reviewer_id']=='agent_b' and
            norm(contract['preparer'])!=norm(contract['reviewer']) and
            'agenta' not in norm(contract['reviewer']) and 'agentb' not in norm(contract['preparer']),
            'preparer and independent reviewer must be distinct SCUTER roles and names')
    # Same party with a differently punctuated role annotation is not independent.
    name=lambda x:re.sub('agenta|agentb','',norm(x))
    require(name(contract['preparer'])!=name(contract['reviewer']) and
            name(contract['preparer']) and name(contract['reviewer']),'preparer self-review is not independent')
    evidence=contract['review_evidence']
    if evidence.get('mode')=='accepted_reference_projection':
        require(set(evidence)=={'mode','accepted_manifest_sha256','review_signature_sha256','frozen_expectations_sha256'},
                'invalid accepted-reference projection provenance')
    elif evidence.get('mode')=='independent_future_contract':
        require(set(evidence)=={'mode','frozen_extraction_sha256','reconciliation_sha256'},
                'missing separately frozen reviewer extraction or reconciliation')
        require(evidence['frozen_extraction_sha256']!=evidence['reconciliation_sha256'],
                'frozen extraction and reconciliation must be separate artifacts')
    else:raise ValueError('unrecognized review evidence mode')
    require(all(hex_digest(v) for k,v in evidence.items() if k!='mode'),'invalid review evidence digest')
    views=contract['view_binding']
    require(set(views)=={'pilot_view_names','added_views'} and isinstance(views['pilot_view_names'],list)
        and views['pilot_view_names']==sorted(set(views['pilot_view_names'])) and
        all(isinstance(x,str) and x for x in views['pilot_view_names']) and isinstance(views['added_views'],dict)
        and views['added_views'] and all(isinstance(k,str) and k and isinstance(v,str) and v for k,v in views['added_views'].items())
        and not set(views['added_views'])&set(views['pilot_view_names']),'invalid reviewed view definitions')
    ob=contract['object_binding']
    require(set(ob)=={'pilot','staged'},'missing database object inventory')
    for rows in ob.values():
        require(isinstance(rows,list) and rows and all(isinstance(r,list) and len(r)==4
            and r[0] in {'table','index','view','trigger'} and isinstance(r[1],str) and r[1]
            and isinstance(r[2],str) and (r[3] is None or isinstance(r[3],str)) for r in rows)
            and len({(r[0],r[1]) for r in rows})==len(rows)
            and rows==sorted(rows,key=lambda r:(r[0],r[1])),
            'invalid full database object inventory')
    require(all(r in ob['staged'] for r in ob['pilot']),'fixed pilot object definition absent from reviewed staged inventory')
    require(all(hex_digest(contract[x]) for x in ('pilot_sha256','hpo_sha256')),
            'invalid reference authority digest')
    binding=contract['input_binding']
    require(set(binding)=={'source_metadata','source_records','central_records',
                           'expectations_sha256_canonical','approval_sha256_canonical'},
            'incomplete input review contract')
    require(set(binding['source_records'])==set(SOURCE_SECTIONS),'review contract omits source section')
    for section in [binding['central_records'],*binding['source_records'].values()]:
        require(isinstance(section,dict) and all(isinstance(k,str) and k and hex_digest(v)
                for k,v in section.items()),'invalid full-row contract digest')
    require(all(hex_digest(binding[k]) for k in ('source_metadata','expectations_sha256_canonical',
                'approval_sha256_canonical')),'incomplete review metadata binding')
    rel=contract['relation_binding']
    require(set(rel)=={'finding_links','baseline_search','approved_search'},'review contract omits relation section')
    for k,arity in [('finding_links',5),('baseline_search',6),('approved_search',6)]:
        require(isinstance(rel[k],list) and all(isinstance(x,list) and len(x)==arity for x in rel[k]),
                f'invalid relation contract: {k}')
    return contract

def reviewer_evidence_nonempty(raw):
    """Reject empty text/JSON witnesses without prescribing a reviewer file format.

    This is a structural guard, not a claim that a nonempty artifact contains
    adequate independent evidence. Binary evidence remains admissible.
    """
    # Interpret recognized Unicode BOMs before considering a file to be binary.
    if raw.startswith((b'\xff\xfe\x00\x00', b'\x00\x00\xfe\xff')):
        encoding='utf-32'
    elif raw.startswith((b'\xff\xfe', b'\xfe\xff')):
        encoding='utf-16'
    else:
        encoding='utf-8-sig'
    try:
        text=raw.decode(encoding)
    except UnicodeError:
        return bool(raw.strip())
    def meaningful(value):
        return any(not c.isspace() and unicodedata.category(c) not in {'Cc','Cf'} for c in value)
    if not meaningful(text):
        return False
    # Repeated BOMs or surrounding Unicode format controls do not turn an
    # otherwise empty JSON container into evidence.
    start=0;end=len(text)
    while start<end and not meaningful(text[start]):
        start+=1
    while end>start and not meaningful(text[end-1]):
        end-=1
    text=text[start:end]
    try:
        value=strict_json(text)
    except ValueError:
        # Text, CSV/TSV and other formats need not be valid JSON.
        return True
    def has_content(node):
        if node is None:
            return False
        if isinstance(node,str):
            return meaningful(node)
        if isinstance(node,list):
            return any(has_content(x) for x in node)
        if isinstance(node,dict):
            return any(has_content(x) for x in node.values())
        return True
    return has_content(value)

def load_contract(path,trusted_digest,attestation,attestation_digest,frozen_extraction,reconciliation,candidate_input_digests):
    """Explicit future contract requires separately pinned reviewer attestation
    and the reviewer's actual two separate evidence artifacts. Caller retrieves
    trust pins independently from the SCUTER review record. A hash by itself is
    not proof of reviewer identity or chronology.
    """
    contract=validate_shape(strict_json(checked_bytes(path,trusted_digest)))
    require(contract['review_evidence']['mode']=='independent_future_contract',
            'accepted reference projection must use signed-reference mode')
    require(trusted_digest!=attestation_digest,'contract and detached attestation pins must be distinct')
    att=strict_json(checked_bytes(attestation,attestation_digest))
    keys={'schema','verdict','contract_sha256','preparer','preparer_id','reviewer','reviewer_id',
          'review_locator','scope','frozen_extraction_sha256','reconciliation_sha256'}
    require(set(att)==keys and att['schema']=='expanded_independent_review_attestation_v1' and
            att['verdict']=='accepted for staging contract' and att['contract_sha256']==trusted_digest,
            'independent attestation does not approve exact contract')
    require(all(att[k]==contract[k] for k in ('preparer','preparer_id','reviewer','reviewer_id','review_locator','scope')),
            'independent attestation role/scope mismatch')
    e=contract['review_evidence']
    require(all(att[k]==e[k] for k in ('frozen_extraction_sha256','reconciliation_sha256')),
            'attestation does not bind reviewer evidence')
    pins={trusted_digest,attestation_digest,e['frozen_extraction_sha256'],e['reconciliation_sha256']}
    require(len(pins)==4,'review evidence, contract and attestation must be separate artifacts')
    require(isinstance(candidate_input_digests,(set,frozenset)) and candidate_input_digests and
            all(hex_digest(v) for v in candidate_input_digests),'candidate input digest inventory required')
    for path,key in ((frozen_extraction,'frozen_extraction_sha256'),(reconciliation,'reconciliation_sha256')):
        raw=checked_bytes(path,e[key])
        require(reviewer_evidence_nonempty(raw),
                'reviewer extraction/reconciliation evidence is empty')
        require(e[key] not in candidate_input_digests,
                'reviewer evidence is byte-identical to a candidate input')
    return contract

def validate_inputs(contract,source,central,expectations,approval):
    validate_shape(contract)
    got=input_binding(source,central,expectations,approval)
    want=contract['input_binding']
    for key in ('source_metadata','expectations_sha256_canonical','approval_sha256_canonical'):
        require(got[key]==want[key],f'independently reviewed {key} differs')
    for label,g,w in [('central_records',got['central_records'],want['central_records']),*[
            (k,got['source_records'][k],want['source_records'][k]) for k in SOURCE_SECTIONS]]:
        require(set(g)==set(w),f'independently reviewed {label} keys differ')
        bad=sorted(k for k in g if g[k]!=w[k])
        require(not bad,f'independently reviewed {label} full fields differ: {bad}')

def validate_relations(contract,links,baseline,approved):
    got=relation_binding(links,baseline,approved)
    for k,w in contract['relation_binding'].items():
        require(got[k]==w,f'independently reviewed {k} relation tuples differ')

def load_accepted_reference(candidate_zip,signature_zip,trusted_signature_digest):
    """Read reference bytes immutably; verify independently recorded detached
    reviewer ZIP and accepted manifest. No generated self-approval.
    """
    import io
    signed=checked_bytes(signature_zip,trusted_signature_digest)
    with zipfile.ZipFile(io.BytesIO(signed)) as z:
        sig=strict_json(z.read('signature.json'))
    require(sig['verdict']=='accepted for staging' and all(sig.get(k) for k in ('reviewer','scope','agent_instance')),
            'review signature does not accept staging')
    require(hex_digest(sig['zip_sha256']) and hex_digest(sig['accepted_manifest_sha256']),
            'review lacks accepted archive and manifest digests')
    accepted=checked_bytes(candidate_zip,sig['zip_sha256'])
    with zipfile.ZipFile(io.BytesIO(accepted)) as z:
        names=z.namelist()
        require(len(names)==len(set(names)),'duplicate accepted archive members')
        man_bytes=z.read('candidate_manifest.json')
        require(digest_bytes(man_bytes)==sig['accepted_manifest_sha256'],'reviewed manifest digest mismatch')
        manifest=strict_json(man_bytes)
        require(manifest['code_commit']==sig['code_commit'],'reviewed code differs')
        files=manifest['files']
        require(set(files)=={n for n in names if not n.endswith('/') and n!='candidate_manifest.json'},
                'reviewed archive contents differ from manifest')
        for name,h in files.items():
            require(hex_digest(h) and digest_bytes(z.read(name))==h,f'reviewed archive member differs: {name}')
        source=strict_json(z.read('expanded_batch25_agent_a/candidate_source_data.json'))
        central=strict_json(z.read('batch25_central_agent_a.json'))
        exp_path='agentb-batch25-expectations/batch25_expectations.json'
        require(files[exp_path]==sig['frozen_expectations_sha256'],'reviewed expectations mismatch')
        expected=strict_json(z.read(exp_path))
        approval=strict_json(z.read('expanded_batch25_agent_a/search_approval.json'))
        db_path='expanded_batch25_candidate_stage/staging.sqlite'
        with sqlite3.connect(':memory:') as db:
            db.deserialize(z.read(db_path))
            db.execute('PRAGMA query_only=ON')
            links=db.execute('SELECT finding_id,record_id,person_key,hpo_id,relation FROM expanded_finding_record').fetchall()
            approved=db.execute('SELECT person_key,term_id,relation,origin,source_id,record_id FROM expanded_search').fetchall()
            baseline=[r for r in approved if r[3]!='new_approved_search_only']
            with sqlite3.connect(':memory:') as pilot_db:
                pilot_db.deserialize(z.read('pilot-v24-stage-candidate/staging.sqlite'))
                views=view_binding(pilot_db,db); pilot_objects=object_inventory(pilot_db); objects=object_inventory(db)
        return validate_shape(make_contract(preparer='Axel, Agent A',preparer_id='agent_a',reviewer=sig['reviewer'],
             reviewer_id='agent_b',review_locator='Agent B detached review ZIP SHA-256 '+trusted_signature_digest,
             scope=sig['scope'],source=source,central=central,expectations=expected,approval=approval,
             finding_links=links,baseline_search=baseline,approved_search=approved,
             pilot_sha256=files['pilot-v24-stage-candidate/staging.sqlite'],hpo_sha256=files['devmap-ontology-check/hp.obo'],
             views=views,objects=objects,pilot_objects=pilot_objects,review_evidence={'mode':'accepted_reference_projection',
                'accepted_manifest_sha256':sig['accepted_manifest_sha256'],'review_signature_sha256':trusted_signature_digest,
                'frozen_expectations_sha256':sig['frozen_expectations_sha256']}))

def validate_pilot_contents(db,contract,pilot_path):
    """Require the exact contract-pinned pilot bytes for standalone validation.

    Deserialize the digest-checked bytes, not a second unverified file read.
    Compare every preserved pilot table and view as a multiset of typed rows.
    """
    require(pilot_path is not None,'standalone validation requires the contract-pinned pilot database')
    data=checked_bytes(pilot_path,contract['pilot_sha256'])
    with sqlite3.connect(':memory:') as pilot:
        pilot.deserialize(data)
        pilot.execute('PRAGMA query_only=ON')
        require(object_inventory(pilot)==contract['object_binding']['pilot'],
                'reference pilot object inventory differs from independent contract')
        for typ,name,_,_ in contract['object_binding']['pilot']:
            if typ not in {'table','view'}:
                continue
            identifier='"'+name.replace('"','""')+'"'
            query='SELECT * FROM main.'+identifier
            before=sorted(map(repr,pilot.execute(query).fetchall()))
            after=sorted(map(repr,db.execute(query).fetchall()))
            require(after==before,f'persisted fixed pilot rows differ: {name}')

def validate_persisted(db,contract,source,expectations,approval,expected_records,*,pilot_path=None):
    """Check SQL materialization, not merely the pre-insert Python structures.
    Typed columns must agree with the independently reviewed JSON details;
    actual stored relations must agree with the frozen reviewer contract.
    The exact original pilot file is mandatory even for standalone callers.
    """
    actual={name:sql for name,sql in db.execute("SELECT name,sql FROM sqlite_master WHERE type='view'")}
    vb=contract['view_binding']
    require(set(vb['pilot_view_names'])<=set(actual),'fixed pilot view missing from stored database')
    added={n:sql for n,sql in actual.items() if n not in vb['pilot_view_names']}
    require(added==vb['added_views'],'persisted added view definitions differ from independent contract')
    require(object_inventory(db)==contract['object_binding']['staged'],
            'persisted full database object inventory differs from independent contract')
    validate_pilot_contents(db,contract,pilot_path)
    sections={
        'persons':('expanded_person',('person_key','family_key','uncertain_family_group','gene','laterality_status')),
        'findings':('expanded_finding',('finding_id','person_key','concept','source_description','site','level','side','timing')),
        'laterality_observations':('expanded_laterality',('laterality_id','person_key','compartment','kind','polarity','orientation')),
        'context_observations':('expanded_context',('context_id','person_key','concept')),
    }
    materialized={k:v for k,v in source.items() if k not in SOURCE_SECTIONS}
    for section,(table,fields) in sections.items():
        out=[]
        for *typed,raw in db.execute(f'SELECT {",".join(fields)},detail FROM {table}'):
            item=strict_json(raw)
            require(tuple(typed)==tuple(item[k] for k in fields),f'persisted {table} typed fields disagree')
            out.append(item)
        materialized[section]=out
    records=[]; derived={r['record_id']:r for r in expected_records}; observed=set()
    fields=('record_id','manual_review','gene','phenotype','hpo_id','genetic_evidence','case_support',
            'feature_evidence','reviewed_people','reviewed_families_min','reviewed_families_max',
            'reviewed_families_exact','total_reported_people','total_reported_families','coverage_status','laterality_assessment')
    for *typed,raw in db.execute(f'SELECT {",".join(fields)},detail FROM expanded_record'):
        item=strict_json(raw)
        require(tuple(typed)==tuple(item[k] for k in fields),'persisted central record typed fields disagree')
        require(item['record_id'] in derived and item==derived[item['record_id']],
                'persisted derived record differs from validated central/coverage details')
        observed.add(item['record_id'])
        records.append(item['central_detail'])
    require(observed==set(derived),'persisted derived record keys differ')
    validate_inputs(contract,materialized,records,expectations,approval)
    links=db.execute('SELECT finding_id,record_id,person_key,hpo_id,relation FROM expanded_finding_record').fetchall()
    approved=db.execute('SELECT person_key,term_id,relation,origin,source_id,record_id FROM expanded_search').fetchall()
    validate_relations(contract,links,[r for r in approved if r[3]!='new_approved_search_only'],approved)
