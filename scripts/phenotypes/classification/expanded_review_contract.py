"""Full-field independently reviewed contracts for additive staging.

A hash supplied by a batch preparer is not independent approval. The caller must
obtain a trusted digest from the independent review record outside the candidate
bundle. For the signed reference adapter, that digest pins the detached reviewer
ZIP, which in turn pins the accepted candidate ZIP and manifest. A future
reviewer may instead publish an explicit full-field contract and its digest.
Neither path claims cryptographic proof of reviewer identity or production
authorization; caller verifies reviewer provenance in the SCUTER log.
"""
from __future__ import annotations
import hashlib
import json
import re
import sqlite3
import zipfile
from pathlib import Path

from accepted_record_registry import record_key, require

SCHEMA = 'expanded_review_contract_v1'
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

def make_contract(*,reviewer,review_locator,scope,source,central,expectations,approval,
                  finding_links,baseline_search,approved_search,pilot_sha256,hpo_sha256):
    """Construct a candidate contract from independently reviewed fields.
    Merely constructing this object does not approve it; the reviewer must sign
    the exact serialized bytes in a separate review record, not by editing it.
    """
    return {'schema':SCHEMA,'reviewer':reviewer,'review_locator':review_locator,
            'scope':scope,'input_binding':input_binding(source,central,expectations,approval),
            'relation_binding':relation_binding(finding_links,baseline_search,approved_search),
            'pilot_sha256':pilot_sha256,'hpo_sha256':hpo_sha256}

def validate_shape(contract):
    require(set(contract)=={'schema','reviewer','review_locator','scope','input_binding',
                            'relation_binding','pilot_sha256','hpo_sha256'} and contract['schema']==SCHEMA,
            'invalid review contract')
    require(all(isinstance(contract[x],str) and contract[x].strip() for x in
                ('reviewer','review_locator','scope')),'missing independent review metadata')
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

def load_contract(path,trusted_digest):
    return validate_shape(strict_json(checked_bytes(path,trusted_digest)))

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
        return validate_shape(make_contract(reviewer=sig['reviewer'],review_locator='Agent B detached review ZIP SHA-256 '+trusted_signature_digest,
             scope=sig['scope'],source=source,central=central,expectations=expected,approval=approval,
             finding_links=links,baseline_search=baseline,approved_search=approved,
             pilot_sha256=files['pilot-v24-stage-candidate/staging.sqlite'],hpo_sha256=files['devmap-ontology-check/hp.obo']))

def validate_persisted(db,contract,source,expectations,approval,expected_records):
    """Check SQL materialization, not merely the pre-insert Python structures.
    Typed columns must agree with the independently reviewed JSON details;
    actual stored relations must agree with the frozen reviewer contract.
    """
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
