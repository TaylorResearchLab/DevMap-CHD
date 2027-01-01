# v2.4 candidate: review-bound staging safeguards

This is a fixed-pilot replay, not a production importer or approval of
scaled batches. The independently accepted v2.3 remains immutable.

```bash
python scripts/phenotypes/classification/stage_pilot_v24.py \
  --input frozen_v2 --manifest pilot_v23_manifest.json \
  --authorities /path/to/pinned-authorities --agentb-review /path/to/original-review \
  --central-export central_rows.json --review-lock candidate_lock.json \
  --review-lock-sha256 '<digest independently recorded in collaboration log>' \
  --output new-staging
python -m unittest discover -s tests/phenotypes -p 'test_classification_stage_pilot*.py' -v
```

The lock binds the exact manifest and a separate central read-only export,
full semantic data hashes for all six source tables, mandatory query
expectations, independently reviewed central phenotype scope and typed
denominators, and structured orientation decisions with verbatim source
wording and locator. The manifest can neither omit protected search
expectations nor redefine approved rows without changing the bound lock.
The explicit source-to-accepted-row guard uses the original observation's
assertions, not a parent link's label. The legacy coverage text must agree
with separately typed totals (unknown units never guessed). Use the new
central_coverage_review table for typed values.

The orientation review enumerates every dextrocardia/dextroposition
candidate and requires a recorded disposition and reason when not routed.
A positive report with orientation unstated can be a search-only close
match under the approved policy; a reviewed alternative wording is allowed.
A missing review is an error, not a silently omitted positive. Text matching
is only a review flag; this is not automated clinical extraction.

A hash has no intrinsic signer identity. The expected lock digest must
come from a separate trusted review record, not from the batch being
imported or regenerated from its contents. For this replay Agent A prepares
a **candidate** lock, and Agent B must independently compare the read-only
export with actual accepted rows, documented cases and central notes,
then post a signed immutable decision and the reviewed lock digest.
The runtime rejects a claimed independent review with identical preparer
and reviewer but does not authenticate an individual's identity. An
independent review is a governance step, not a property that hashing can
prove. This importer has no production connector. New batch expansion,
including explicitly external rows without reviewed individuals, needs
a separate bounded review and schema design; zero reviewed individuals
does not mean zero clinical cases. Do not use this fixed-pilot wrapper to
backfill.
