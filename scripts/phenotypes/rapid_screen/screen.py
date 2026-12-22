import collections,csv,re
Q={h:g for g,h in (x.split('|') for x in open('queue504.txt').read().split(';'))}
r=list(csv.reader(open('clingen.csv')))[6:]
rows=[x for x in r if len(x)==10 and x[1] in Q]
terms={};child=collections.defaultdict(list)
for b in open('hp.obo').read().split('\n[Term]\n')[1:]:
 d={}
 for l in b.splitlines():
  if ': ' in l:
   k,v=l.split(': ',1);d.setdefault(k,[]).append(v)
 if 'id' in d:
  k=d['id'][0];terms[k]=d
  for p in d.get('is_a',[]): child[p.split()[0]].append(k)
def desc(*roots):
 out=set(roots);q=list(roots)
 while q:
  for c in child[q.pop()]:
   if c not in out:out.add(c);q.append(c)
 return out
# Conservative, named congenital anatomic defects, no PFO or isolated situs.
roots='HP:0001629 HP:0001631 HP:0006695 HP:0011545 HP:0011723 HP:0045017 HP:0011603 HP:0001961 HP:0001750 HP:0010774 HP:0011565 HP:0001680 HP:0011611 HP:0012304 HP:0010772 HP:0005301 HP:0011587 HP:0012020 HP:0031632 HP:0011636 HP:0011641 HP:0004971 HP:0001647 HP:0005182 HP:0010316 HP:0010882 HP:0010883 HP:0011560 HP:0011564 HP:0011568 HP:0011569 HP:0011571 HP:0011572 HP:0011573 HP:0011574 HP:0011575 HP:0011662 HP:0012561 HP:0031655 HP:0005134 HP:0030719 HP:0005156 HP:0031294'.split()
strict=desc(*roots)-{'HP:0011649','HP:0030745','HP:0004974'}
# Stenosis/dysplasia compatible but timing may be acquired; separate sensitivity.
possible=desc('HP:0001642','HP:0001650','HP:0001682','HP:0004381','HP:0004415','HP:0005164','HP:0005176','HP:0030732')-strict
# Other heart-specific morphology/physiology: not generalized systemic vascular disease or blood pressure.
cardiac=desc('HP:0001627','HP:0001635','HP:0001681','HP:0006673','HP:0020440','HP:0025443','HP:0030872','HP:0030956','HP:0031653','HP:0031657','HP:0033415','HP:0033678','HP:0033992','HP:0500015')-strict-possible-desc('HP:0011534','HP:0004307')-{'HP:0001655','HP:0500019'}
# exclude annotation-only broad heart morphology from other-specific claims
cardiac-= {'HP:0001627','HP:0001654','HP:0001671','HP:0001713','HP:0005120'}
mapd=collections.defaultdict(set)
for x in csv.DictReader((l for l in open('mondo.sssom.tsv') if not l.startswith('#')),delimiter='\t'):
 if x['predicate_id']=='skos:exactMatch' and x['object_id'].startswith(('OMIM:','Orphanet:','ORPHA:')):
  mapd[x['subject_id']].add(x['object_id'].replace('Orphanet:','ORPHA:'))
assoc=collections.defaultdict(set)
for x in csv.DictReader((l for l in open('phenotype.hpoa') if not l.startswith('#')),delimiter='\t'):
 if x['qualifier']!='NOT' and x['frequency']!='HP:0040285' and x['aspect']=='P':
  assoc[x['database_id']].add(x['hpo_id'])
pos={'Definitive','Strong','Moderate','Limited'}
high=pos-{'Limited'}
direct=[];struct=[];possible_match=[];other=[];coverage=[];results=[]
for x in rows:
 g,h,dis,mondo,moi,sop,classification,url,date,gcep=x
 hits=set().union(*(assoc[d] for d in mapd[mondo])) if mapd[mondo] else set()
 d=dis in ('congenital heart disease','syndromic congenital heart disease')
 if d:direct.append(x)
 if hits:coverage.append(x)
 # Explicit cardiac congenital syndrome labels separately: not sufficient for exact defect but high-priority.
 explicit=bool(re.search('cardiac defects|cardiac.*genital syndrome',dis,re.I))
 ischd=bool(hits&strict) or explicit
 maybe=bool(hits&possible)
 otherlabel=bool(re.search(r'cardiomyopath|long QT|short QT|Brugada syndrome|cardiac rhythm disorder|ventricular tachycardia|atrial fibrillation|cardiac conduction|cardiac arrest|ventricular fibrillation',dis,re.I))
 oc=bool(hits&cardiac) or otherlabel
 if not d and ischd and classification in pos:struct.append(x)
 if not d and not ischd and maybe and classification in pos:possible_match.append(x)
 if not d and not ischd and not maybe and oc and classification in pos:other.append(x)
 results.append((g,h,dis,classification, d, ischd, maybe,oc,','.join(sorted(mapd[mondo])), ';'.join(terms.get(t,{}).get('name',[t])[0] for t in sorted(hits&strict)), ';'.join(terms.get(t,{}).get('name',[t])[0] for t in sorted(hits&possible)), ';'.join(terms.get(t,{}).get('name',[t])[0] for t in sorted(hits&cardiac)),url))
def genes(rs):return {r[1] for r in rs}
D=genes(direct);S=genes(struct);P=genes(possible_match);O=genes(other)
print('matched any',len(genes(rows)),'HPO mapped genes',len(genes(coverage)),'rows',len(coverage))
print('direct',len(D),'direct supported',len(genes([r for r in direct if r[6] in pos])),'direct moderate+',len(genes([r for r in direct if r[6] in high])))
print('structural non-direct clinical relationships',len(S),'Moderate+',len(genes([r for r in struct if r[6] in high])),'new genes not direct',len(S-D))
print('stenosis/dysplasia only',len(P),'new genes not direct/structural',len(P-D-S))
print('other cardiac positive relationship',len(O),'other-only genes',len(O-D-S-P))
print('union direct/structural/possible',len(D|S|P),'union plus other',len(D|S|P|O))
print('overlap positive other with CHD groups',len(O&(D|S|P)))
print('established structural high union',len(genes([r for r in direct+struct if r[6] in high])))
for lab,rs in [('STRUCT',struct),('POSSIBLE',possible_match),('OTHER',other)]:
 print(lab)
 for x in rs:
  if x[1] not in D:print(x[0],x[2],x[6])
with open('screen.tsv','w') as f:
 w=csv.writer(f,delimiter='\t');w.writerow(['gene','HGNC','condition','classification','direct_CHD','structural_HPO_or_label','possible_stenosis_dysplasia','other_cardiac','exact_mondo_mappings','strict_HPO','possible_HPO','other_HPO','ClinGen']);w.writerows(results)
