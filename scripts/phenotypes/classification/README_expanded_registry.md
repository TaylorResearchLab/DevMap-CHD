# Proposed expanded-stage accepted-record registry

Separate a central accepted gene–phenotype **record** from an independently
reviewed clinical **person**. The original case-level import and search
views remain unchanged. This module is additive design/test work pending
the independently frozen expanded-batch expectations and v2.4 review.
It has not imported the real expanded batch.

A separately verified central export must carry exact Review ID, Gene,
CHD disease / phenotype, Decision, Manual Review, HPO/UBERON assignments,
Genetic evidence, Case-level genetic support, Cardiac feature evidence,
Review provenance, External source provenance and row URL. Pass the exact
expected record IDs from the independently reviewed batch lock. The registry
requires that each manual record is represented by its existing guarded
pair_summary, links, pair_people and central_coverage_review structures.
The caller must independently verify the export/lock; this adapter does
not approve a batch or regenerate a lock.

Use `add_registry(db, central_rows, expected_ids)` on a **temporary staging
database**, after manual-case validation. The operation is atomic. It
creates only accepted_record_registry and two record-level views:

- `record_annotation_retrieval`: accepted pair and HPO token **as recorded
  in the central annotation**, not a new exact semantic match or person
  query. Source text and mapping kind are preserved; no automatic hierarchy.
- `record_patient_coverage`: explicit per-record assessment and typed
  reviewed counts versus reported totals. An external row has zero
  independently reviewed individuals/families but NULL total reported
  individuals/families, status not_assessed, no laterality measurement,
  and its original external provenance. An external source may mention
  a proband; do not interpret that narrative as a new reviewed person.

Manual rows may be partial. Missing reported denominator remains NULL
rather than inferred from reviewed numerator. An external row cannot
appear in pair_summary, links or central_coverage_review, share the
gene's manual-case counts, or become assessed/graded during this import.
No external HPO relation acts as a mechanism or individual diagnosis.

Run synthetic tests with:
```bash
python -m unittest discover -s tests/phenotypes -p 'test_classification*.py' -v
```

This interface is a candidate for subsequent expanded staging integration,
not a production schema or clinical backfill.
