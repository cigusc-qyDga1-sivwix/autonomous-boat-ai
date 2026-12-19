# Research only. Run from an isolated folder containing a current-main checkout
# at ./repo, live date archive at ./live.json, the saved model at ./model.json,
# and exact scripts/race_flow_experimental_primary.py from 2956658e at ./patched.py.
# Nothing is written outside the scratch folder; output must read back before cutoff.
import argparse,json,sys
from pathlib import Path
from datetime import datetime,timezone,timedelta
from collections import defaultdict
sys.path.insert(0,str(Path('repo').resolve()))
from scripts import learned_formal as lf
import patched
now=datetime.now(timezone.utc)
model=lf.load_model(now,Path('model.json'))
assert model
data=json.load(open('live.json'))
items=[]
for k,r in data['race_records'].items():
 for s in r['versions']:
  if s.get('phase')!='exhibition' or not (s.get('exhibition_origin') or {}).get('captured_before_cutoff') or r['venue']=='江戸川': continue
  boats=s.get('racers',[])
  if len(boats)!=6 or not all(x.get('exhibition_time') is not None and isinstance(x.get('exhibition_st'),(float,int)) and 0<=x['exhibition_st']<=.5 for x in boats):continue
  cut=datetime.fromisoformat(s['cutoff_iso_jst']); f=datetime.fromisoformat(s['frozen_at_utc'])
  if f<=now<cut-timedelta(minutes=2) and lf.verify_model(model,f): items.append((cut,k,s))
if not items: raise SystemExit('NO ELIGIBLE EXHIBITION at '+now.isoformat()+' archive '+str(data.get('last_updated_at_utc')))
cut,k,s=min(items,key=lambda z:(z[0],z[1],-datetime.fromisoformat(z[2]['frozen_at_utc']).timestamp()))
def total(rows):
 d=defaultdict(float)
 for r in rows:d[r['combination'][0]]+=r['score']
 return dict(d)
def one(cb,sha):
 totals={}
 def log(rank,*a,**kw):
  totals['before']=total(rank); rs,au=cb(rank,*a,**kw); totals['after']=total(rs); return rs,au
 lf.rescore_experimental=log;lf.EXPERIMENT_POLICY_SHA=sha
 p=lf.apply(s,model)
 return {'bets':p['bets'],'totals':totals,'audit':p.get('experimental_race_flow')}
b=one(lf.rescore_experimental,lf.EXPERIMENT_POLICY_SHA);q=one(patched.rescore,patched.POLICY_SHA256)
assert len(b['bets'])==len(q['bets']) and all(sum(a['virtual_yen'] for a in t['bets'])==50000 for t in (b,q))
fixed=datetime.now(timezone.utc);assert fixed<cut-timedelta(minutes=2)
o={'fixed_at_utc':fixed.isoformat(),'cutoff':cut.isoformat(),'race':k,'input_time':s['frozen_at_utc'],'input_sha':lf.digest(s),'model_sha':model['model_sha256'],'baseline':b,'patch':q}
path=Path('pair-'+str(int(fixed.timestamp()))+'.json')
with path.open('x') as f:json.dump(o,f,ensure_ascii=False)
assert json.loads(path.read_text())==o and datetime.now(timezone.utc)<cut
print(path, k, fixed.isoformat(),cut.isoformat(),[(x['combination'],x['virtual_yen']) for x in b['bets']],[(x['combination'],x['virtual_yen']) for x in q['bets']])
