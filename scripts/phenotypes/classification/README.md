# Three-axis classification staging

This isolated pilot importer preserves the source observations, clinical morphology,
anatomical domains, gene-role/disease/defect-specific mechanism scopes, and human
laterality independently. It consumes a frozen JSON+TSV bundle and a separate,
reviewed reconciliation manifest. It does not access or update a production
database, release export, causal grade, or clinical family count.

Run using Python 3, its standard library (including SQLite), and Poppler
`pdftotext`:

```bash
python scripts/phenotypes/classification/stage_pilot.py \
  --input /path/to/frozen-pilot-v2 \
  --manifest /path/to/private-reviewed-manifest.json \
  --authorities /path/to/pinned-authorities \
  --output /path/to/new-staging-directory
python -m unittest discover -s tests/phenotypes -p 'test_classification_stage_pilot.py' -v
```

Required authority files: `hp.obo`, `uberon.obo`, `ipccc.pdf`; optional
`go-basic.obo`, `mondo.obo`. The hashes and releases are checked against
the pinned authorities. Optional absent GO/MONDO files are reported as not
checked in the current execution, rather than as checked. The original
per-annotation GAF or QuickGO record (gene-product ID, relation, taxon,
evidence, reference, With/From, date, assigned-by, release/retrieval
provenance) is a distinct evidence artifact. This implementation stages the
source notes only, not a claim that such annotation rows are available.

The private manifest JSON has these fields:

- `sha256`: mapping of all seven exact frozen filenames (six TSVs and
  pilot_v2.json) to their published SHA-256 digests.
- `parent_links`: parent-class link ID to its explicitly reconciled index
  link ID. Every parent link must be reconciled with an observation for the
  same person.
- `subject_overrides`: the exact phenomenon described by each link whose
  frozen mapping subject is the disjunction "Partial AVSD or primum ASD".
- `additional_source_assertions`: separately verified source assertions
  with assertion_id, observation_id, subject, source_wording and source_locator.
  The observation_id identifies the existing index link; the new source
  assertion does not create a second observation, family, or accepted record.
- `coverage_overrides`: accepted record ID to reported_families and
  source_locator, used only when the row is partial and a reviewed denominator
  is available.

The output is a derivative JSON and TSV bundle, SQLite staging database,
audit JSON and SHA256SUMS. Original mappings retain origin row, subject,
status and relation. Unresolved mappings remain reference-only. Identifier
validation (including the IPCCC PDF code check) is distinct from source
anatomical suitability. The SQL retrieval view permits only explicitly
supported exact mappings or safe broad mappings for observed assertions;
no automatic SKOS or ontology traversal. A partial AVSD assertion does not
instantiate primum ASD; an explicit primum assertion remains distinct,
with multiple domain tags sharing one observation. The IPCCC atrial-only
code remains conditional. Combined DORV/TGA can retrieve broad DORV but
not TGA as a separate phenotype. Pulmonary stenosis NOS stays broad and
unspecified; valvar terminology requires source-level evidence. The AV
region is anatomical context, not an exact CHD phenotype.

Example read-only staging queries:

```sql
SELECT * FROM pair_people WHERE record_id = ?;
SELECT DISTINCT observation_id FROM domain_retrieval WHERE domain IN ('A03','A04');
SELECT * FROM phenotype_retrieval WHERE person_id = ?;
SELECT * FROM laterality_retrieval WHERE person_id = ?;
SELECT * FROM mechanism_retrieval WHERE gene = ?;
```

`pair_people` uses the reported person-to-accepted-row links, not ontology
mappings. `phenotype_retrieval` contains source assertions from the pilot,
including pilot-only observations; it is not an accepted-pair export.
Absence of a positive laterality result does not imply normal situs.
Unreported, negative as reported, and partial assessment are distinct.
Component-only links remain visible in the raw links and do not become
independent assertions.

The executable checks the actual SQLite views against the imported data and
fails on count or mapping-guard violations. A separate synthetic test exercises
the partial-only and primum-only cases, combined DORV/TGA, explicit and
unspecified stenosis, negative laterality and input-byte tampering.
The staging run is not production authorization. Review the derivative,
complete any required annotation provenance, and approve a separate
migration before production use. Private source bundles, manifests, database
outputs, and case-level artifacts are intentionally not committed to this
public repository.
