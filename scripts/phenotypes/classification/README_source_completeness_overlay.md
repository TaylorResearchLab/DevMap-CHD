# Source-completeness overlay, unsigned staging candidate

The signed 44-row reference is opened read-only and copied to a new output;
all original SQLite objects, table rows and view outputs are checked unchanged.
The output has separate source_audit_* tables and audited_* views. It is an
unsigned staging candidate, not a v3 independently approved import contract,
not a production action. Independent Agent B must review exact manifest,
source assertions, route and context details and sign separately. This
construction uses Agent A's frozen source extract and independently frozen
Agent B reconciliation, restricted to PI-approved staging observations/rules.

- audited_candidate_search: person, term, relation, origin, semantic status,
  source ID. Same prior candidate memberships plus approved exact/broad routes.
- audited_exact_person_search: person, term and exact relation, deduplicated.
  audited_exact_source_search preserves source ID/origin/details; exact-only
  complete AVSD returns YA1 and S01 only. Broad subtype routes remain broad.
- audited_source_description_search and audited_source_findings preserve actual
  words, DOI/locator, source IDs and open status of all 23 additions. Ten
  mapping/timing-pending findings remain source-only, not HPO mapped.
- audited_open_atrium_search is separate source-label retrieval for seven
  distinct persons, seven families. No new HP:0011565 route; no exact HP
  assignment, inferred AV valve or junction/connection count. The prior
  three conditional/open candidate HPO rows remain unchanged in signed views.
- source_audit_context preserves linked components, provenance, qualifiers,
  repeat reports and limits; audited_laterality_parts indexes two parts of
  S02's existing L17 observation, without changing person status.
- All family and person membership comparisons use sets and unresolved family
  intervals; a reported morphology is not a new accepted gene–phenotype pair.
  Evidence/grades/central and accepted-row links remain untouched.

The CLI requires exact input hashes, independently frozen comparison checks,
expected source/person/route membership, and no output on invalid inputs.
These guards protect construction against accidental drift; they do not
substitute for independent source review or authorize new batches/production.
No automatic ontology hierarchy traversal.

Run the accompanying private REBUILD.sh in a freshly extracted archive; it
uses the exact signed base, frozen source files, PI-approved reviewed source
data, and verifies deterministic outputs. No source case data belongs in Git.
