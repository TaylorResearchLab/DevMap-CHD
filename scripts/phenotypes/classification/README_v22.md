# v2.2 predecision hardening

This derivative of the frozen v2 input and v2.1 staging implementation
addresses independent implementation-review findings that do not require new
scientific search-policy decisions. It is a staging-only review copy.
The original v2.1 entry point and data remain unchanged.

Run:

```bash
python scripts/phenotypes/classification/stage_pilot_v22.py \
    --input /path/to/frozen-v2 --manifest /path/to/reviewed-v22-manifest.json \
    --authorities /path/to/pinned-authorities --agentb-review /path/to/review-artifacts \
    --output /path/to/new-staging-directory
python -m unittest discover -s tests/phenotypes -p 'test_classification_stage_pilot*.py' -v
```

The reviewed manifest extends the v2.1 manifest with an independently
reviewed semantic contract for term-map rows, source/phenotype links, and
laterality observations, using the explicit field lists in the script.
The runtime compares against this contract rather than deriving its own
approval from the incoming values. This is a reviewed-input guard, not
an automated clinical-linguistic interpretation algorithm. Changed source
wording, normalization, or mapping scope must have a new separately
reviewed contract. IPCCC code existence and reviewed mapping semantics are
distinct requirements. `ipccc_semantic_review` records reviewed signatures
and locators. The manifest also supplies reviewed component-to-index links,
additional source observations, typed coverage denominators with locators,
and hashes of the independently recovered annotation artifacts.

The original matched annotation records are independently rejoined to the
dated structured original QuickGO lookup, retaining qualifier, evidence,
reference, taxon, dates and the remaining record fields. The fresh retrieval
is separately hashed, never used as the original; the annotation release
was not recorded. Non-GO evidence is stored separately. No mechanism
attribution is promoted by recovering annotation provenance.

The staging database has separate `phenotype_term_retrieval` and
`laterality_term_retrieval` views for mapped terms. The broader
`phenotype_retrieval` and `laterality_retrieval` views retain unmapped
assertions, mapped and unmapped positives, negative reports, explicit
unknown, and people without laterality observations. Neither a blank term
nor absence of a positive mapping means normal situs. `coverage` stores
reported people and/or families with separate units, numerator,
denominator and locators; do not substitute one unit for the other.

A staging run validates the original v2.1 regressions and source-level
consistency checks; output is first built in a temporary directory and
published locally only after checks succeed. The two new clinical search
policy decisions remain disabled in this predecision derivative: reviewed
broader AVSD/left SVC retrieval links, and a search-only HPO close match for
source-reported dextrocardia. Existing source-specific term queries retain
their previous narrow results. No production schema, accepted row,
genetic grade, release, or historical backfill is updated. Private review
artifacts and manifests remain outside the public code repository.
