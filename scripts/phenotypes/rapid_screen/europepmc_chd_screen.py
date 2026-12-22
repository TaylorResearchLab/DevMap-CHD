"""Supplementary narrow congenital-heart term discovery screen via Europe PMC.
Title/abstract co-occurrence is a lead only, not support for gene-disease attribution."""
import csv, json, urllib.parse, urllib.request, time, threading, concurrent.futures, argparse
p=argparse.ArgumentParser();p.add_argument('input');p.add_argument('output');p.add_argument('--retmax',type=int,default=10);a=p.parse_args()
genes=[tuple(x.split('|')) for x in open(a.input).read().strip().split(';')]
terms=['congenital heart','congenital cardiac','congenital cardiovascular','cardiac malformation','heart malformation','atrial septal defect','ventricular septal defect','atrioventricular septal defect','atrioventricular canal','tetralogy of Fallot','truncus arteriosus','common arterial trunk','patent ductus arteriosus','aortopulmonary window','coarctation','interrupted aortic arch','transposition of the great arteries','double outlet right ventricle','hypoplastic left heart','hypoplastic right heart','pulmonary atresia','pulmonary stenosis','pulmonic stenosis','bicuspid aortic valve','bicuspid pulmonary valve','heterotaxy','situs inversus','Ebstein anomaly','cor triatriatum','anomalous pulmonary venous','persistent left superior vena cava','aortic arch hypoplasia']
clause=' OR '.join('TITLE_ABS:"'+x+'"' for x in terms)
lock=threading.Lock(); last=0.0
def throttle():
 global last
 with lock:
  t=time.monotonic();delay=max(0,last+.40-t)
  if delay:time.sleep(delay)
  last=time.monotonic()
def one(pair):
 gene,hgnc=pair;q=f'TITLE_ABS:"{gene}" AND ({clause}) AND SRC:MED'
 url='https://www.ebi.ac.uk/europepmc/webservices/rest/search?'+urllib.parse.urlencode(dict(query=q,format='json',pageSize=a.retmax,resultType='lite'))
 for attempt in range(3):
  throttle()
  try:
   with urllib.request.urlopen(url,timeout=30) as resp: res=json.load(resp)
   if 'hitCount' not in res or 'resultList' not in res:raise ValueError(str(res)[:300])
   return dict(gene=gene,hgnc=hgnc,status='complete',count=res['hitCount'],articles=[{k:r.get(k) for k in ['pmid','doi','title','pubYear']} for r in res['resultList']['result']],query=q)
  except Exception as ex: error=str(ex);time.sleep(2**attempt)
 return dict(gene=gene,hgnc=hgnc,status='error',count=None,articles=[],query=q,error=error)
with open(a.output,'w') as f,concurrent.futures.ThreadPoolExecutor(max_workers=16) as ex:
 for i,job in enumerate(concurrent.futures.as_completed([ex.submit(one,g) for g in genes]),1):
  f.write(json.dumps(job.result())+'\n');f.flush()
  if i%25==0:print(f'{i}/{len(genes)}',flush=True)
