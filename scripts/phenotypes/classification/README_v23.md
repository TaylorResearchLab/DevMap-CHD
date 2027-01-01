# v2.3: approved search-only staging paths

The user approved two bounded retrieval policies. This is a new staging
derivative of v2.2 and the frozen v2 data, not a production import.

Run the same inputs as v2.2 with the new reviewed manifest:

```bash
python scripts/phenotypes/classification/stage_pilot_v23.py \
  --input /path/to/frozen-v2 --manifest /path/to/reviewed-v23-manifest.json \
  --authorities /path/to/pinned-authorities --agentb-review /path/to/review-artifacts \
  --output /path/to/new-staging-directory
python -m unittest discover -s tests/phenotypes -p 'test_classification_stage_pilot*.py' -v
```

The manifest retains the v2.2 contracts and adds `search_policy` with an
approval and locator, individually reviewed source links (axis, source ID,
person ID, source subject, verbatim wording, target term, mapping relation,
review locator), and explicit expected query populations. The importer
requires each source to be reviewed and checks it against the source
assertion/observation, the explicit route, and the already validated pinned
HPO target. Broader matches apply only to partial and complete unbalanced
AVSD and bilateral SVC in this pilot. Dextrocardia close matches require
explicit positive source-reported dextrocardia of unstated orientation,
never secondary displacement or unreported/negative observations.

Use `phenotype_search` and `laterality_search` for inclusive term queries.
The `search_origin` field distinguishes original mappings from
`reviewed_search_only` links. The two separate `*_search_only` tables
preserve the relation and approval/source provenance. For person-level
results use DISTINCT person_id, and for family-level results join persons
and deduplicate family_id. No search reachability changes the original
source assertions, exact mappings, comprehensive retrieval views, pair
membership, family count, clinical evidence grade, or mechanism scope.
No automatic hierarchy traversal is performed. New source assertions or
additional routes require separately reviewed evidence and approval.
