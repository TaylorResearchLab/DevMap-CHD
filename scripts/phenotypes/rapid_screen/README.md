# ClinGen-first cardiac discovery screen

This research triage is not clinical classification or exact gene–phenotype adjudication. A positive search result is a lead; unresolved source access is not a negative. ClinGen classifications are carried through verbatim, and HPO disease annotations remain independent phenotype leads. The broad literature search may return irrelevant uses of gene symbols, model organism studies, and cohort mentions. Do not count hits as independent patients.

Run from a working directory with the scripts and two semicolon-delimited input files (`SYMBOL|HGNC:123;SYMBOL2|HGNC:456`) named `queue504.txt` and `remaining325.txt`. The file names preserve the original frozen cohort sizes; the scripts work on other gene lists in the same format.

Source data (download these independently, recording version and checksum):
- `clingen.csv`: https://search.clinicalgenome.org/kb/gene-validity/download
- `hp.obo`: https://raw.githubusercontent.com/obophenotype/human-phenotype-ontology/master/hp.obo
- `phenotype.hpoa`: https://github.com/obophenotype/human-phenotype-ontology/releases/latest/download/phenotype.hpoa
- `mondo.sssom.tsv`: https://raw.githubusercontent.com/monarch-initiative/mondo/master/src/ontology/mappings/mondo.sssom.tsv
- `genes_to_phenotype.txt`: https://github.com/obophenotype/human-phenotype-ontology/releases/latest/download/genes_to_phenotype.txt
- `gencc.tsv`: https://thegencc.org/download/action/submissions-export-tsv

Run:
```sh
python screen.py
python curated_batch_screen.py
python pubmed_batch_screen.py remaining325.txt pubmed325.jsonl
python europepmc_chd_screen.py remaining325.txt europepmc325.jsonl
```

The first script joins by HGNC and exact MONDO–OMIM/Orphanet crosswalks, filtering negated and excluded HPO annotations. Named congenital anatomical roots and descendants are distinct from nonspecific stenosis/dysplasia timing leads and other cardiac involvement. The second queries HPO gene mappings and GenCC as discovery only. PubMed and Europe PMC use title/abstract co-occurrence with a broad and narrow cardiac query respectively and explicitly record failed requests. A gene with no hit may still be present in full-text-only or supplementary data. No private curation inputs, source data, or candidate assertions are included in this branch.
