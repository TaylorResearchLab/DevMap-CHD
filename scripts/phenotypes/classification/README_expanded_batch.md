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
