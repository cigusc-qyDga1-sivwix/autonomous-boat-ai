"""Independent BOAT LAB 2.0 paper-only publisher. Never writes the legacy ledger."""
from __future__ import annotations
import argparse, concurrent.futures, hashlib, html, json, re, os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlsplit, parse_qs
from .companion_model import predict, pair, VERSION
from . import companion_relative_st as relative
JST=timezone(timedelta(hours=9))
SCHEMA="boatlab.companion.v1"
HISTORY="boatlab.companion.history.v1"
MARGIN=timedelta(minutes=5)
# The workflow still enforces a strict >3-minute pre-push gate. Give a
# newly available exhibition a one-minute wider intake window only.
EXHIBITION_MARGIN=timedelta(minutes=4)
# Only public reporting sources that have been verified or explicitly permitted.
NIKKAN={18:"tokuyama",20:"wakamatsu"}
def stamp(v):
    t=datetime.fromisoformat(v.replace('Z','+00:00'))
    if t.tzinfo is None: raise ValueError("naive time")
    return t
def today(now): return now.astimezone(JST).date().isoformat()
def clean(v): return re.sub(r'\s+', '',html.unescape(str(v or '')))
def text_only(v): return html.unescape(re.sub(r'<[^>]*>','',v)).strip()
def parse_comments(raw, day, code, race, entries, url, observed):
    """Extract only the attributed comment block; no predictions or result data."""
    if code not in NIKKAN or url!=comment_url(day,code,race): return {}
    y,m,d=map(int,day.split('-'))
    # Page must explicitly identify the requested date and selected race.
    if not (re.search(fr'{m}月{d}日',raw) or re.search(fr'<h2>{m}/{d}[　 ]',raw)) or not re.search(fr'>\s*{race}R\s*[　 ]',raw): return {}
    if code==18:
        marker=re.search(fr'選手コメント\s+{race}R</h2>\s*<table class="comment_table">(.*?)</table>',raw,re.S)
        if not marker:return {}
        ids=re.findall(r'toban=(\d+)',raw[:marker.start()])
        if len(ids)!=6 or len(set(ids))!=6:return {}
        by_lane={int(e['lane']):e for e in entries}
        result={}
        for n,name,comment in re.findall(r'<th[^>]*><i num="([1-6])"></i>(.*?)</th>\s*<td>(.*?)</td>',marker.group(1),re.S):
            n=int(n);e=by_lane.get(n);comment=text_only(comment)
            if e and str(e.get('racer_id'))==ids[n-1] and clean(e.get('name'))==clean(text_only(name)) and 0<len(comment)<=300:
                result[n]={'text':comment,'source':url,'observed_at':observed.isoformat()}
        return result
    marker=re.search(r'<h3[^>]*>\s*選手コメント\s*</h3>(.*?)</section>',raw,re.S)
    if not marker: return {}
    by_lane={int(e['lane']):e for e in entries}
    result={}
    for block in re.findall(r'<dl[^>]*>(.*?)</dl>',marker.group(1),re.S):
        lane=re.search(r'class=["\']no([1-6])["\']',block)
        name=re.search(r'<strong>\s*<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>\s*</strong>(.*?)</dd>',block,re.S)
        if not lane or not name: continue
        n=int(lane.group(1)); e=by_lane.get(n)
        ids=parse_qs(urlsplit(name.group(1)).query).get('toban',[])
        if not e or not ids or str(e.get('racer_id'))!=ids[0] or clean(e.get('name'))!=clean(text_only(name.group(2))): continue
        comment=text_only(name.group(3))
        if 0<len(comment)<=300 and n not in result:
            result[n]={'text':comment,'source':url,'observed_at':observed.isoformat()}
    return result
def comment_url(day,code,race): return f"https://nikkansports.raceyosou.jp/boatrace/{NIKKAN[code]}/{'sp/' if code==20 else ''}{day.replace('-','')}/{race}"
def fetch_comments(day,code,race,entries):
    if code not in NIKKAN: return {}
    url=comment_url(day,code,race)
    try:
        req=Request(url,headers={'User-Agent':'BOAT LAB research (read-only)'})
        with urlopen(req,timeout=6) as response:
            if response.geturl()!=url: return {}
            raw=response.read(500000).decode('utf-8','replace')
        return parse_comments(raw,day,code,race,entries,url,datetime.now(JST))
    except (OSError,ValueError): return {}
def key(row):return (int(row['venue_code']),int(row['race']))
def load(path,default):
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else default
def write(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data,ensure_ascii=False,separators=(',',':'))+'\n',encoding='utf-8')
    os.replace(tmp,path)
def ticketset(rows):
    if not isinstance(rows,list) or not 1<=len(rows)<=24: return None
    out=[]
    for r in rows:
        t=r.get('combination'); y=r.get('virtual_yen')
        if not isinstance(t,str) or not re.fullmatch('[1-6]-[1-6]-[1-6]',t) or len(set(t.split('-')))!=3 or type(y)!=int or y<=0 or y%100: return None
        out.append({'combination':t,'virtual_yen':y})
    return out if len({r['combination'] for r in out})==len(out) and sum(r['virtual_yen'] for r in out)==50000 else None
def site_environment(v, *, venue_code, race, day, recorded_at):
    """Research-only archived preview observation, not a race-time measurement."""
    used=v.get('weather_used'); raw=v.get('weather_observed')
    if v.get('phase')!='exhibition' or not isinstance(used,dict) or not isinstance(raw,dict): return None
    if used.get('source')!='boatrace_preview' or used.get('site_observed') is not True: return None
    integration=v.get('weather_lab_integration')
    if not isinstance(integration,dict) or integration.get('result_data_used') is not False: return None
    # Raw/used agreement, finite physical values, and explicit source.
    # Direction codes, tides and grid forecasts are not verified venue observations.
    values={}
    from math import isfinite
    for name,lo,hi in [('wind_speed',0,60),('wave_height',0,100),('air_temperature',-30,55),('water_temperature',-5,45)]:
        a,b=raw.get(name),used.get(name)
        if type(a) not in (int,float) or type(b) not in (int,float): continue
        if isfinite(a) and isfinite(b) and a==b and lo<=a<=hi: values[name]=a
    if not values: return None
    # Retain explicit race-label evidence only if the same pre-cutoff source
    # freeze contains a time-matched official capture. Missing is not False.
    q=used.get('race_conditions'); condition=None
    if isinstance(q,dict):
        try:
            captured=stamp(q['captured_at']); deadline=stamp(q['cutoff_at'])
            source=urlsplit(q['source_url'])
            expected={'rno':[str(race)],'jcd':[f'{venue_code:02d}'],'hd':[day.replace('-','')]}
            if (q.get('source_kind')=='official_pre_cutoff_beforeinfo_label'
                and q.get('event_date')==day and q.get('venue_code')==venue_code and q.get('race')==race
                and deadline==stamp(day+'T'+v['cutoff_jst']+':00+09:00')
                and timedelta(minutes=5)<=deadline-captured<=timedelta(minutes=15)
                and captured<=stamp(recorded_at)<deadline
                and (source.scheme,source.netloc,source.path)==('https','www.boatrace.jp','/owpc/pc/race/beforeinfo')
                and parse_qs(source.query)==expected and q.get('stabilizer_status') in ('used','not_indicated')):
                condition={key:q[key] for key in ('source_kind','source_url','captured_at','cutoff_at','stabilizer_status','distance_m')}
        except (TypeError,ValueError,KeyError): pass
    return {**({'race_conditions':condition} if condition else {}),'source':'boatrace_preview','source_kind':'archived_site_preview_via_unofficial_api','source_observation_time':'not_provided','recorded_at':recorded_at,'source_sha256':v['sha256'],'event_date':day,'venue_code':venue_code,'race':race,'values':values}
def adapt(ledger,now,*,include_environment=False):
    """Whitelist only frozen pre-cutoff input observations. Ignore result/payout fields."""
    day=today(now)
    if ledger.get('event_date')!=day: return []
    pending=[]
    for r in (ledger.get('race_records') or {}).values():
        try:
            code,race=int(r['venue_code']),int(r['race'])
            if code==3 or r.get('official_withdrawal') or not 1<=race<=12:continue
            deadline=stamp(day+'T'+r.get('current_cutoff_jst',r['cutoff_jst'])+':00+09:00')
            if deadline-now<=EXHIBITION_MARGIN or deadline-now>timedelta(hours=3): continue
            candidates=[]
            for v in r.get('versions',[]):
                t=stamp(v['frozen_at_utc'])
                if today(t)==day and t<=now and t<deadline and v.get('phase') in ('exhibition','baseline','provisional') and v.get('cutoff_jst')==deadline.strftime('%H:%M') and v.get('venue')==r['venue'] and int(v.get('race'))==race and len(v.get('racers',[]))==6 and re.fullmatch('[a-f0-9]{64}',v.get('sha256','')):
                    candidates.append((t,v))
            if not candidates:continue
            t,v=max(candidates,key=lambda x:(x[1]['phase']=='exhibition',x[0]))
            if deadline-now <= (EXHIBITION_MARGIN if v['phase']=='exhibition' else MARGIN):continue
            baseline=ticketset(v.get('bets'))
            if not baseline:continue
            entries=[]
            for b in v['racers']:
                # use measured stats, not the old model's relative scores or rank.
                context=(b.get('racer_context') or {}); values=context.get('values') or {}
                entries.append({'lane':int(b['lane']),'course':int(b['course']), 'name':b.get('name'),'racer_id':b.get('racer_id'),'national_win_rate':b.get('national_win_rate'),'local_win_rate':values.get('local_win'),'motor_2rate':b.get('motor_top_2_percent'),'average_st':b.get('average_start_timing'),'exhibition_st':b.get('exhibition_st') if v['phase']=='exhibition' else None,'exhibition_time':b.get('exhibition_time') if v['phase']=='exhibition' else None})
            s={'event_date':day,'venue':r['venue'],'venue_code':code,'race':race,'cutoff_jst':deadline.strftime('%H:%M'),'observed_at':now.isoformat(),'entries':entries}
            if day>=relative.ACTIVATE_FROM:
                for entry,b in zip(entries,v['racers']):entry['average_start_timing_imputed']=b.get('average_start_timing_imputed')
            if v['phase']=='exhibition':s['exhibition_observed_at']=t.isoformat()
            if include_environment:
                observation=site_environment(v,venue_code=code,race=race,day=day,recorded_at=t.isoformat())
                if observation is not None: s['environment_observation']=observation
            pending.append((s,v['sha256'],t.isoformat(),baseline,v.get('model_version')))
        except (KeyError,ValueError,TypeError): continue
    return pending
def build(ledger,history,existing,now,comment_fetch=fetch_comments,clock=lambda:datetime.now(JST)):
    day=today(now)
    if ledger.get('event_date')!=day: raise ValueError('wrong day ledger')
    if history.get('event_date')!=day or existing.get('event_date')!=day:raise ValueError('wrong day output')
    records=list(history['records'])
    # Retain original records and never overwrite old submitted prediction entries.
    current={key(row):row for row in existing.get('forecasts',[])}
    last={key(x['forecast']):x for x in records}
    pending=adapt(ledger,now)
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futures=[pool.submit(comment_fetch,day,s['venue_code'],s['race'],s['entries']) if s['venue_code'] in NIKKAN and stamp(day+'T'+s['cutoff_jst']+':00+09:00')-now<=timedelta(minutes=45) else None for s,*_ in pending]
        for (s,sha,base_at,baseline,model),f in zip(pending,futures):
            comments=f.result() if f else {}
            n=clock(); deadline=stamp(day+'T'+s['cutoff_jst']+':00+09:00')
            margin=EXHIBITION_MARGIN if 'exhibition_observed_at' in s else MARGIN
            if today(n)!=day or deadline-n<=margin:continue
            s['observed_at']=n.isoformat()
            for e in s['entries']:
                if e['lane'] in comments:e['comment']=comments[e['lane']]
            # Deduplicate repeated observations (timestamps do not themselves constitute improvement).
            experimental=s['event_date']>=relative.ACTIVATE_FROM and relative.FROZEN_PRIORS['train_through']<s['event_date'] and relative.priors_verified()
            active_version=relative.DISPLAY_VERSION if experimental else VERSION
            marker=hashlib.sha256(json.dumps([active_version,sha,[(i,c.get('text')) for i,c in sorted(comments.items())]]+( [relative.PRIORS_SHA256] if experimental else []),ensure_ascii=False).encode()).hexdigest()
            k=key(s);prior=last.get(k)
            if prior and (prior['marker']==marker or (prior['forecast']['phase']=='exhibition' and 'exhibition_observed_at' not in s)):continue
            if prior and prior['source_sha256']==sha and prior['forecast'].get('comment_features') and not comments:continue
            try:
                p=pair(s,points=len(baseline)); row=p['with_comments']; without=p['without_comments']
                if experimental:
                    v13_bets=[dict(b) for b in row['bets']]
                    v13_hash=row['input_sha256']
                    row['bets'],st_used,res_used=relative.predict(row,s,s['entries'],relative.FROZEN_PRIORS)
                    without['bets'],_,_=relative.predict(without,s,s['entries'],relative.FROZEN_PRIORS)
                    row['model_version']=active_version
                    row['scenario']+='／試験v1.4（効果未検証・'+('展開補正' if res_used else 'v1.3暫定準拠')+'）'
                    row['candidate_features']={'relative_average_st':st_used,'inside_residual':res_used,'experimental':True,'priors_train_through':relative.FROZEN_PRIORS['train_through'],'priors_sha256':relative.PRIORS_SHA256}
                    row['v13_input_sha256']=v13_hash
                    row['input_sha256']=hashlib.sha256(json.dumps([v13_hash,active_version,relative.PRIORS_SHA256],separators=(',',':')).encode()).hexdigest()
                    # This was the base model's coverage audit, not the rescored tickets.
                    row.pop('head_scenario_coverage',None)
            except (ValueError,TypeError,KeyError):continue
            ranked=row.pop('ranked_outcomes',None); without.pop('ranked_outcomes',None)
            record={'marker':marker,'source_sha256':sha,'source_frozen_at':base_at,'baseline_model':model,'baseline_bets':baseline,'forecast':row,'comment_ablation_bets':without['bets'],'benchmark_kind':'same_frozen_card_same_points_same_virtual_budget; comment enrichment may be later','publication_verified':False}
            if experimental:
                record['v13_comparison_bets']=v13_bets
                record['v13_comparison_model']=VERSION
                record['benchmark_kind']+='; v1.3 same-input comparator, v1.4 experimental'
            records.append(record);last[k]=record;current[k]=row
    return {'schema':SCHEMA,'event_date':day,'forecasts':sorted(current.values(),key=lambda r:(r['cutoff_jst'],key(r)))},{'schema':HISTORY,'event_date':day,'records':records}
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--app',type=Path,default=Path('app'));args=ap.parse_args()
    now=datetime.now(JST);day=today(now)
    ledger_path=args.app/'data/live'/f'{day}.json'
    if not ledger_path.exists(): print('WAIT: no same-day source ledger');return
    feed=args.app/'data/companion'/f'{day}.json';hist=args.app/'data/companion-history'/f'{day}.json'
    old=load(feed,{'schema':SCHEMA,'event_date':day,'forecasts':[]});history=load(hist,{'schema':HISTORY,'event_date':day,'records':[]})
    pub,audit=build(load(ledger_path,{}),history,old,now)
    if len(audit['records'])>len(history['records']):
        write(hist,audit);write(feed,pub)
        print(f'New research freezes: {len(audit["records"])-len(history["records"])}; current rows: {len(pub["forecasts"])}')
    else:print('No new eligible independent forecasts')
if __name__=='__main__':main()

