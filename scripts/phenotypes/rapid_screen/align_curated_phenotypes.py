"""Align exact HPO disease-linked cardiac phenotype annotations to GenCC assertions.
Discovery/externally curated tier only: independent-family recurrence and case-level
genetic evidence are not assessed; do not convert phenotype annotation into a mechanistic claim.
"""
import csv,collections,json,re,contextlib,io,runpy
with contextlib.redirect_stdout(io.StringIO()): cfg=runpy.run_path('screen.py')
strict,possible,terms,mapd,assoc=[cfg[x] for x in ('strict','possible','terms','mapd','assoc')]
g={x['hgnc']:x['gene'] for x in json.load(open('batch325_snapshot.json')) if x['category']=='Curated CHD lead'}
gids=set(g.values())
# Exact condition identity: MONDO to OMIM/ORPHA exact mappings; direct original disease ID also works if same source mapping.
def norm(d):
 return d.replace('Orphanet:','ORPHA:')
hpo=collections.defaultdict(list);allph=collections.defaultdict(list)
for a in csv.DictReader(open('genes_to_phenotype.txt'),delimiter='\t'):
 if a['gene_symbol'] in gids and a['hpo_id'] in strict|possible:
  hpo[(a['gene_symbol'],norm(a['disease_id']))].append(a)
for a in csv.DictReader((l for l in open('phenotype.hpoa') if not l.startswith('#')),delimiter='\t'):
 if a['hpo_id'] in strict|possible and a['qualifier']!='NOT' and a['frequency']!='HP:0040285' and a['aspect']=='P':
  allph[(norm(a['database_id']),a['hpo_id'])].append(a)
gc=collections.defaultdict(list)
for a in csv.DictReader(open('gencc.tsv'),delimiter='\t'):
 if a['gene_curie'] in g:
  gc[(g[a['gene_curie']],a['disease_curie'],a['moi_title'])].append(a)
high={'Strong','Definitive'};moderate={'Moderate'};low={'Limited','Supportive'};negative={'Disputed Evidence','Refuted Evidence','No Known Disease Relationship'}
out=[]
for (gene,mondo,moi),vals in gc.items():
 mapped=set(mapd[mondo])
 # If a submitter supplied a disease ID identical to HPO source but exact MONDO crosswalk missing, require it to map to the same disease ID via code.
 # Do not infer an exact mapping from broad disease labels.
 if mondo.startswith(('OMIM:','ORPHA:','Orphanet:')): mapped.add(norm(mondo))
 if not mapped:continue
 status={x['classification_title'] for x in vals}
 tier='strong/definitive' if status&high and not status&negative else 'moderate' if status&moderate and not status&negative else 'limited/supportive' if status&low and not status&negative else 'conflicting/not supportive'
 for did in mapped:
  for a in hpo[(gene,did)]:
   hp=a['hpo_id'];annotations=allph[(did,hp)]
   if not annotations:continue # source-level positive HPOA required
   out.append(dict(gene=gene,mondo=mondo,disease=vals[0]['disease_title'],inheritance=moi,hpo=hp,phenotype=a['hpo_name'],source_disease=did,source_disease_name=annotations[0]['disease_name'],tier=tier,anatomy='structural' if hp in strict else 'timing-dependent',annotations=[{k:v[k] for k in ['reference','evidence','onset','frequency','biocuration']} for v in annotations],assertions=[{k:v[k] for k in ['uuid','submitter_title','classification_title','submitted_as_date','submitted_as_public_report_url']} for v in vals]))
# dedup source-level records while retaining OMIM and ORPHA provenance as separate records
uniq={}
for a in out:uniq[(a['gene'],a['mondo'],a['inheritance'],a['hpo'],a['source_disease'])]=a
out=list(uniq.values())
with open('aligned128.json','w') as f:json.dump(out,f)
print('total source records',len(out),'genes',len({x['gene'] for x in out}))
for (tier,anatomy) in sorted({(x['tier'],x['anatomy']) for x in out}):
 r=[x for x in out if (x['tier'],x['anatomy'])==(tier,anatomy)]; print(tier,anatomy,'records',len(r),'genes',len({x['gene'] for x in r}),'pairs',len({(x['gene'],x['mondo'],x['inheritance'],x['hpo']) for x in r}))
r=[x for x in out if x['tier']=='strong/definitive' and x['anatomy']=='structural']
print('Strong/Definitive genes:',','.join(sorted({x['gene'] for x in r})))
