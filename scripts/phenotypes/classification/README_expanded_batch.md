# Expanded candidate staging

This is an additive, bounded staging experiment, not a general production importer.
Use a verified fixed-pilot database, a separately frozen independent expectation
file, an Agent A candidate source file, a verified read-only central snapshot, a
separately recorded search approval/delta, and the pinned HPO artifact. Obtain
all SHA-256 digests independently of the supplied files, especially the expected
results and the pilot. The candidate source digest does not constitute an
independent signature. The input files and real data are in the private project
review log, not the code repository.

```bash
python scripts/phenotypes/classification/stage_expanded_batch.py \
  --source SOURCE_JSON --source-sha256 SOURCE_SHA256 \
  --central CENTRAL_JSON --central-sha256 CENTRAL_SHA256 \
  --expectations EXPECTATIONS_JSON --expectations-sha256 EXPECTATIONS_SHA256 \
  --approval APPROVAL_JSON --approval-sha256 APPROVAL_SHA256 \
  --pilot STAGING_SQLITE --pilot-sha256 PILOT_SHA256 \
  --hpo HP_OBO --hpo-sha256 HPO_SHA256 \
  --output NEW_DIRECTORY
```

The source file holds independent case/finding construction with source locators,
structured arterial site/level/side, prenatal timing, scoped laterality,
discordances and context words. The expectation file is only a test oracle;
it is not used to construct findings. It fixes membership, row grades, totals,
required queries and the guard suite. The user-authorized search delta is tested
separately from the baseline. Search rules are source-concept-specific, not
automatic ontology hierarchy traversal. Person-level results from conditional
and open row-linked annotations are clearly labelled candidates, and are
excluded from exact-only results. The original pilot database is copied, not
edited; all its prior SQL object definitions and rows are verified unchanged.
The additive candidate views include separate record annotation retrieval,
conditional/open person candidates, exact-only person searches, and family
coverage with typed counts and intervals. An externally adopted annotation
does not acquire a patient or assessed laterality. Reported totals remain NULL.
No GO, IPCCC or UBERON assignments are created for the new batch.

The candidate does not establish scientific correctness of arbitrary newly
entered values. A reviewed source/digest contract recorded outside any
candidate bundle, independently signed scope, a separate review of the
source-access limitation and semantic mapping, and explicit production
authorization are required before use beyond this fixed staging exercise.

Run synthetic tests from the repository root:

```bash
python -m unittest discover -s tests/phenotypes -p 'test_classification*.py' -v
```

### Bounded revision
Compound complete unbalanced AVSD is narrower than both complete and unbalanced
AVSD, so both retrieval relations are broadMatch, consistent with the fixed
pilot. Exact complete AVSD remains exactMatch. Source-text fields in the new
candidate input v2 and additive finding table are named `source_description`
to identify summaries as well as literal source wording; they are not promised
to be verbatim quotations. Original pilot tables remain unchanged. This revision
does not certify arbitrary new source data. Before additional scaling, bind all
person/source fields, laterality observations, timing, side, relation types and
full central rows to an independently reviewed contract, with explicit handling
of negative and partly evaluated laterality and unresolved single/common atrium.

### Independently reviewed full-field contract (hardening branch)

A candidate-provided checksum is an integrity check, not an approval. The
staging entry point now fails closed unless supplied a trusted review digest
obtained separately from Agent B's review record. Two supported modes:

- **Already independently accepted fixed reference**:
  `--accepted-reference-zip ACCEPTED.zip --review-signature-zip AGENT_B.zip --trusted-review-signature-sha256 DIGEST_FROM_REVIEW_LOG`.
  Verify the detached Agent B review archive against the independently recorded
  digest; its signature identifies an accepted manifest and entire ZIP digest.
  Every listed member is then checked. Full-field contracts are projected
  directly from reviewed source/central/expectation/approval members and the
  accepted SQL relation rows. This is intentionally a bounded replay, not
  permission to bring new cases.
- **Future independent reviewed contract**:
  `--review-contract CONTRACT.json --trusted-review-contract-sha256 DIGEST_FROM_REVIEW_LOG`.
  Agent B must compare all exact source/central fields and person/finding/term
  relations to independently frozen evidence, then sign the exact contract
  bytes in the separate log. The trusted SHA must be taken from that independent
  entry, not from an unsigned candidate package or computed from a candidate
  supplied on the same command line. The contract includes reviewer and review
  locator metadata, explicit scope, and full input and relation bindings.

SHA-256 attestation is not a cryptographic public-key signature or an identity
proof. It depends on the operator retrieving the reviewer-published trusted
digest independently. Editing candidate bytes and regenerating ordinary input
digests does not change that trust anchor. If an attacker controls the external
trusted digest as well, the verifier alone cannot establish independence.
A contract-generation helper is not a review/signature mechanism.

Contract schema `expanded_review_contract_v1` (`expanded_review_contract.py`):

- `input_binding.source_records`: independent full canonical JSON SHA-256 by
  stable person key, finding ID, laterality observation ID, and context ID.
  Every field, nested value, null, alias, source citation, variant, phase,
  timing, laterality scope/conflict/provenance, and source assessment is covered.
  Missing, added, duplicate or changed rows fail. Full central records are
  similarly keyed by accepted record ID (including all notes). Frozen
  expectations and approval record are independently bound in full.
- `relation_binding`: exact multiset of each finding/record/person/HPO/relation
  tuple, each complete baseline search tuple and each approved search tuple,
  including term, relation, origin, source ID, record ID. Membership alone is
  insufficient. Reviewer validates each relation against the approved semantic
  rules and source wording; no output-driven self-approval.
- `pilot_sha256` and `hpo_sha256`: separately reviewed authority bytes.
- Canonical JSON serialization is sorted keys, UTF-8, no whitespace separators
  and no NaN; duplicate JSON keys are rejected. Contract file SHA-256 pins its
  **actual bytes**. Individual canonical hashes do not ignore field additions
  or deletion. The approved reference adapter reads immutable archive members;
  it does not write to the original ZIP or manifest.
- `validate_persisted` crosschecks actual materialized typed columns, details,
  record coverage and all relation tuples against the reviewed inputs and
  validated derived record details before publishing the staging output.

**Required independent reviewer workflow for later batches**:

1. Freeze source-only extraction before comparison with construction output.
   Retain evidence locators and exact source descriptions, all variants,
   transcript/phase/caveats, laterality findings and explicit negative or partial
   scope, competing reports, side/level/timing, duplicate-report aliases.
2. Reconcile differences explicitly (no silent inference). Review the exact
   complete source and central row snapshot, expectation/approval records,
   all finding-to-row and search relationship tuples (both baseline and approved).
   Use `make_contract` only with these independently reviewed values. Publish
   contract bytes with detached acceptance and SHA-256 in the log.
3. Operator obtains trusted digest from that review record; run staging with
   separate candidate inputs and independent contract. Validate all expected
   queries, row/family counts and unchanged fixed objects. A regenerated hash
   from the preparer is not a new review. Any changed reviewed field, relation,
   query, approval or central note requires a new independent contract.
4. Agent B challenges the new candidate independently and separately signs its
   exact output manifest if correct. No production/backfill without PI approval.

The laterality validator recognizes the existing four approved person-level
states: documented abnormal, negative as reported, partly evaluated and not
reported. Explicit negative or partial observations require nonempty
`assessment_scope` and reviewer-classified `assessment_type`.
`explicit_laterality_assessment` records actual scoped assessment;
`source_explicit_negative_unspecified_sites` preserves a paper's explicit
negative without inferring which organs were examined. The latter is not
partial evaluation. Partial evaluation requires explicit laterality-relevant
compartment (cardiac position, atrial situs, thoracic, abdominal, situs) and
cannot use routine imaging or unspecified negative. These are structured
review fields, not lexical extraction, and their scientific validity depends
on the independent contract. A local negative for dextrocardia is not global
negative situs. No positive term follows from negative, partial or unknown
status. Conflicting source observations remain separately bound.

Scope: this branch is engineered and tested against the previously signed 25-row
reference. Existing reviewed route vocabulary and required search/guard suite
remain bounded to the current domain. Before a future batch with new concepts
or changed scope, develop and separately review explicit route and test-contract
extensions. Open single/common atrium remains unchanged; no additional
retrieval, exact HPO assignment, shared valve or connections inferred.
The fixed 19-row pilot and all previously signed outputs remain unchanged.

### Contract v2 follow-up: staged findings only

This section supersedes the explicit-contract CLI instructions above. The
previously signed fixed source and engineering artifacts remain unchanged.
Search results cover **staged findings only**, not every finding in the
underlying clinical papers. No additional source extraction or new clinical
search policy is authorized by this engineering revision.

The independent contract now binds exact SQLite definitions and full inventory of
all added views, using the signed reference's database and fixed pilot to derive
them for the bounded replay. The CLI checks the contracted pilot view names
against the pinned pilot and the actual persisted added views against contracted
definitions, alongside the earlier typed/detail/relationship checks.

Contract schema expanded_review_contract_v2 records distinct preparer and
reviewer identities/SCUTER roles (`preparer_id=agent_a`, `reviewer_id=agent_b`).
The verifier rejects matching names, matching IDs, and role/name aliases
indicating self-review. Identity and source-review chronology still depend on
the independent review log. The signed-reference adapter derives only the
bounded projection from the accepted original manifest/SQL and existing
reviewer signature; it records the old frozen expectation digest without
claiming that separate extraction/reconciliation artifacts existed.

For a future batch, a distinct reviewer must freeze their extraction before
reconciliation and supply exact extraction and reconciliation artifacts.
The future contract binds both SHA-256 digests. The reviewer separately signs an
attestation (`expanded_independent_review_attestation_v1`) naming the preparer,
reviewer, distinct role IDs, scope and review locator; exact contract SHA and
the two evidence SHA digests; verdict `accepted for staging contract`.
The operator retrieves two externally trusted SHA-256 pins from the independent
SCUTER entry (contract and detached attestation, not the candidate package).
The actual frozen extraction and reconciliation files must match both the
contract and attestation, and all four artifact digests must differ.

Future explicit CLI:
`--review-contract CONTRACT.json --trusted-review-contract-sha256 REVIEWER_LOG_PIN --review-attestation ATTESTATION.json --trusted-review-attestation-sha256 SEPARATE_REVIEWER_LOG_PIN --reviewer-frozen-extraction REVIEWER_FROZEN_EXTRACTION --reviewer-reconciliation REVIEWER_RECONCILIATION`.
The legacy v1 explicit transport path is rejected. The accepted-reference mode
is unchanged and cannot be passed off as a future independently approved
contract. Neither mode authenticates reviewer identity cryptographically;
a caller controlling all purported trusted pins can still forge approval.
The source review must independently assess the scientific values. The
second-layer tests deliberately rebuild a contract from wrong data, exposing
why the contract is not an independent scientific inference method.

Laterality rules: explicitly source-reported levocardia is a scoped
cardiac-position assessment (local negative for dextrocardia), so a person
with only levocardia is `partly_evaluated`, never `negative_as_reported` for
overall situs nor `not_reported`. Preserve it alongside any documented
abnormality, in which case person status remains abnormal. A local explicit
no-dextrocardia statement needs assessed source scope. Recorded/unknown
entries are missingness-only sentinels: permitted missingness kind, no
assessment scope/type or orientation, unspecified/situs compartment, and
canonical “not reported”, “not stated”, “unknown”, or “not assessed” text.
Actual assessed normal/abnormal observations must use appropriate structured
polarity and source evidence rather than being hidden under missingness.
No lexical inference of additional source morphology; the reviewed contract
still binds every field and qualifier.

### Contract v3: full persisted inventory and evidence guards

Version 3 preserves all v2 independent-review requirements and additionally
binds the complete SQLite object inventory (type, name, table name and SQL,
including internal autoindexes with null definitions). The CLI compares the
pinned pilot inventory and completed staging inventory with the reviewed
contract. Root-page numbers are deliberately excluded; data and relation
checks remain in place. No new database schema or retrieval rule is introduced.

Reviewer extraction and reconciliation must be nonempty actual artifacts. Both
are independently pinned and may not be byte-identical to any candidate input
(source, central, expectations, approval, pilot or ontology). This guard does
not prove independent scientific review, nor detect a copied artifact edited
by a byte; reviewers and operators must establish independence through the log
and actual source reconciliation. The alias-name and all-forged-trust-pin
limitations remain; identities are declarations, not public-key authentication.

For scoped laterality, an explicit overall negative as reported plus local
levocardia receives the deterministic status negative_as_reported, retaining
the local assessment; an isolated levocardia remains partly_evaluated. Positive
abnormal findings take precedence; explicit partial assessment remains partial
where appropriate. No fixed person status changed. All retrieval is staged
findings only. No source completeness audit or new atrium policy is included.


### Contract v3 validator follow-up: detached evidence and fixed pilot rows

The contract schema, trusted digests, projection, staging tables, reviewed
searches and signed reference outputs are unchanged. The code now refuses
reviewer evidence consisting only of whitespace/format controls, a Unicode
BOM, JSON null, blank strings or empty containers (including whitespace
inside containers and nested empty values). Nonempty text, CSV/TSV, JSON
and binary artifacts remain admissible; this checks structural nonemptiness,
not scientific adequacy, identity, provenance or chronology. Independently
pinned actual reviewer files and the SCUTER log remain required.

The standalone persisted-database validator now requires the original
contract-pinned pilot database via keyword argument `pilot_path=...`.
It verifies the digest of the original bytes and reviewed object inventory,
then compares all original table and view rows (retaining multiplicity and
typed values) with the resulting database, using explicit main-schema
identifiers. Omitting the pilot file or substituting a file with a different
digest fails closed. The CLI supplies its existing `--pilot` input and still
checks its own before/after snapshots and actual search results. Standalone
callers must use the digest-pinned pilot from the independently accepted
contract, never generate a new trusted digest from an altered reference.

This remains a fixed-reference engineering replay only. It neither changes
the accepted contract v3 bytes nor approves the pending separate overlay,
new batches, production, backfill, new scientific mappings or grades.
