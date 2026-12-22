"""Fast discovery only, not gene–phenotype validity adjudication.
Input: semicolon-separated SYMBOL|HGNC entries. Output: one JSONL per gene.
Search exact current gene symbol in title/abstract against cardiac/CHD text and MeSH.
A failed request is recorded separately from a completed zero-result search.
"""
import json, urllib.parse, urllib.request, time, threading, concurrent.futures, argparse
p=argparse.ArgumentParser();p.add_argument('input');p.add_argument('output');p.add_argument('--retmax',type=int,default=20);a=p.parse_args()
genes=[tuple(x.split('|')) for x in open(a.input).read().strip().split(';')]
terms=['heart','cardiac','cardiovascular','cardiomyopathy','cardiomyopathies','arrhythmia','arrhythmias','valvular','heart valve','aortic valve','pulmonary valve','pulmonic stenosis','pulmonary stenosis','aortic stenosis','atrial septal defect','ventricular septal defect','atrioventricular septal defect','atrioventricular canal','tetralogy of Fallot','truncus arteriosus','common arterial trunk','patent ductus arteriosus','aortopulmonary window','coarctation','interrupted aortic arch','transposition of the great arteries','double outlet right ventricle','hypoplastic left heart','hypoplastic right heart','pulmonary atresia','heterotaxy','situs inversus','Ebstein anomaly','cor triatriatum','anomalous pulmonary venous','pulmonary arterial hypertension','aortopathy']
clause=' OR '.join('"'+x+'"[Title/Abstract]' for x in terms)+' OR "Heart Diseases"[MeSH Terms] OR "Heart Defects, Congenital"[MeSH Terms]'
lock=threading.Lock(); last=0.0
def throttle():
 global last
 with lock:
  t=time.monotonic();delay=max(0,last+.40-t)
  if delay:time.sleep(delay)
  last=time.monotonic()
def one(pair):
 gene, hgnc=pair; query=f'"{gene}"[Title/Abstract] AND ({clause})'
 url='https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi?'+urllib.parse.urlencode(dict(db='pubmed',retmode='json',retmax=a.retmax,sort='relevance',term=query,tool='DevMapCHD_screen'))
 for attempt in range(3):
  throttle()
  try:
   with urllib.request.urlopen(url,timeout=30) as resp: res=json.load(resp)
   if 'esearchresult' not in res:raise ValueError(str(res)[:300])
   e=res['esearchresult']
   if e.get('errorlist') or 'count' not in e:raise ValueError(str(e.get('errorlist',e))[:300])
   return dict(gene=gene,hgnc=hgnc,status='complete',count=int(e['count']),pmids=e['idlist'],query=query,translation=e.get('querytranslation'),warnings=e.get('warninglist'))
  except Exception as ex:
   error=str(ex);time.sleep(2**attempt)
 return dict(gene=gene,hgnc=hgnc,status='error',count=None,pmids=[],query=query,error=error)
with open(a.output,'w') as f,concurrent.futures.ThreadPoolExecutor(max_workers=16) as ex:
 for i,job in enumerate(concurrent.futures.as_completed([ex.submit(one,g) for g in genes]),1):
  f.write(json.dumps(job.result())+'\n');f.flush()
  if i%25==0:print(f'{i}/{len(genes)}',flush=True)
