"""Screen HPO gene/phenotype annotations and GenCC gene-condition assertions as discovery leads."""
import csv,collections,contextlib,io,runpy,json,re
with contextlib.redirect_stdout(io.StringIO()): cfg=runpy.run_path('screen.py')
strict,possible,cardiac,terms,mapd,assoc=[cfg[x] for x in ('strict','possible','cardiac','terms','mapd','assoc')]
queue={g:h for g,h in (x.split('|') for x in open('remaining325.txt').read().strip().split(';'))}
hgnc={h:g for g,h in queue.items()}
out={g:dict(gene=g,hgnc=h,hpo_structural=[],hpo_timing=[],hpo_other=[],gencc_direct=[],gencc_structural=[],gencc_other=[],gencc_non_supporting=[]) for g,h in queue.items()}
for x in csv.DictReader(open('genes_to_phenotype.txt'),delimiter='\t'):
 g=x['gene_symbol'];hp=x['hpo_id'];dis=x['disease_id']
 if g not in out:continue
 lead=dict(hpo_id=hp,name=x['hpo_name'],disease_id=dis,frequency=x['frequency'])
 cat='hpo_structural' if hp in strict else 'hpo_timing' if hp in possible else 'hpo_other' if hp in cardiac else None
 if cat and lead not in out[g][cat]:out[g][cat].append(lead)
# annotation positive/negative classifications retained; no unsupported relationship accepted
support={'Definitive','Strong','Moderate','Limited','Supportive'}
for x in csv.DictReader(open('gencc.tsv'),delimiter='\t'):
 g=hgnc.get(x['gene_curie'])
 if not g:continue
 dis=x['disease_curie'];label=x['disease_title']; cls=x['classification_title']
 hits=set().union(*(assoc[d] for d in mapd[dis])) if mapd[dis] else set()
 direct=bool(re.search(r'congenital heart|cardiac malformation|tetralogy|septal defect|atrioventricular canal|truncus arteriosus|coarctation|pulmonary atresia|patent ductus|bicuspid aortic valve',label,re.I))
 st=bool(hits&strict) or bool(re.search(r'cardiac defects|cardiac.*genital syndrome',label,re.I))
 ot=bool(hits&(possible|cardiac)) or bool(re.search(r'cardiomyopath|long QT|short QT|Brugada syndrome|cardiac rhythm disorder|ventricular tachycardia|atrial fibrillation|cardiac conduction|pulmonary arterial hypertension|thoracic aortic aneurysm|aortic dissection',label,re.I))
 if not (direct or st or ot):continue
 lead=dict(disease=label,disease_id=dis,classification=cls,submitter=x['submitter_title'],inheritance=x['moi_title'],url=x['submitted_as_public_report_url'],date=x['submitted_as_date'])
 cat=('gencc_direct' if direct else 'gencc_structural' if st else 'gencc_other') if cls in support else 'gencc_non_supporting'
 if lead not in out[g][cat]:out[g][cat].append(lead)
with open('curated325.json','w') as f:json.dump(list(out.values()),f)
for k in next(iter(out.values())):
 if k not in ('gene','hgnc'): print(k,sum(bool(x[k]) for x in out.values()))
chd={g for g,x in out.items() if x['hpo_structural'] or x['gencc_direct'] or x['gencc_structural']}
other={g for g,x in out.items() if x['hpo_other'] or x['hpo_timing'] or x['gencc_other']}
print('CHD curated leads',len(chd),'Other only',len(other-chd),'none',len(queue)-len(chd|other))
print('CHD leads',','.join(sorted(chd)))
