"""Independent uncalibrated race scenario model, for paper research only."""
from datetime import datetime, timedelta, timezone
from itertools import permutations
from math import exp, isfinite, log
import hashlib,json,re

VERSION='companion-independent-research-v1.3'
JST=timezone(timedelta(hours=9))

def time(s):
    t=datetime.fromisoformat(s.replace('Z','+00:00'))
    if t.tzinfo is None: raise ValueError('timestamp lacks timezone')
    return t

def value(x,lo,hi,default):
    try: v=float(x)
    except (ValueError,TypeError): return default
    return v if isfinite(v) and lo<=v<=hi else default

def comment_adjustment(c, deadline, frozen, day):
    if not isinstance(c,dict) or not str(c.get('source','')).startswith('https://'): return (0.,0.,0.,False)
    try: t=time(c['observed_at'])
    except (ValueError,TypeError,KeyError): return (0.,0.,0.,False)
    if t>=deadline or t>frozen or t.astimezone(JST).date().isoformat()!=day: return (0.,0.,0.,False)
    # conservative rules: phrase-specific; no isolated 'いい'/'悪い' polarity.
    s=str(c.get('text','')); present=bool(s.strip()); s=re.sub(r'ターン.{0,5}流れる.{0,5}(ことはない|感じはない|わけではない)|乗りづらく.{0,3}(ない|無い)|操縦性.{0,3}悪く.{0,3}(ない|無い)', '', s); negative_turn=r'ターン.{0,5}(流れる|流れて|合わない)|操縦性.{0,4}(駄目|悪い)|乗りづら|乗りにく|回り足.{0,4}(悪い|弱い)';
    positive_turn=r'乗り心地.{0,5}悪くはない|回り足.{0,3}(いい|良い)|乗りやす';
    # An explicitly stronger opponent is not a positive statement about the speaker.
    opponent_stretch=r'伸び(?:が|の)?(?:いい|良い|強い)(?:人|相手|選手|艇).{0,12}(?:行かれる|伸びられる|負ける|やられる)'
    s=re.sub(opponent_stretch,'伸びが弱い',s)
    weak_stretch=r'伸び.{0,5}(弱い|悪い|つかない|下がる)|行き足.{0,3}(弱い|悪い)';
    strong_stretch=r'伸び返す|伸び.{0,3}(いい|良い|強い)';
    weak_exit=r'出足.{0,4}(弱い|悪い)|出口.{0,4}(進まない|悪い)';
    strong_exit=r'出足.{0,4}(いい|良い|悪くない)|出足系';
    def signed(pos,neg): return float(bool(re.search(pos,s)))-float(bool(re.search(neg,s)))
    return (signed(positive_turn,negative_turn),signed(strong_stretch,weak_stretch),signed(strong_exit,weak_exit),present)

def environment_evidence(snapshot, frozen, cutoff, day):
    """Only display/record verified archived preview observations; no weight changes."""
    env=snapshot.get('environment_observation')
    keys={'source','source_kind','source_observation_time','recorded_at','source_sha256','event_date','venue_code','race','values'}
    if not isinstance(env,dict) or set(env) not in (keys,keys|{'race_conditions'}): return None
    if env['source']!='boatrace_preview' or env['source_kind']!='archived_site_preview_via_unofficial_api' or env['source_observation_time']!='not_provided': return None
    if env['event_date']!=day or env['venue_code']!=int(snapshot['venue_code']) or env['race']!=int(snapshot['race']): return None
    if not isinstance(env['source_sha256'],str) or not re.fullmatch('[a-f0-9]{64}',env['source_sha256']): return None
    try:
        t=time(env['recorded_at']); exhibition=time(snapshot['exhibition_observed_at'])
    except (KeyError,ValueError,TypeError,AttributeError): return None
    if t!=exhibition or t>frozen or t>=cutoff or t.astimezone(JST).date().isoformat()!=day: return None
    limits={'wind_speed':(0,60),'wave_height':(0,100),'air_temperature':(-30,55),'water_temperature':(-5,45)}
    vals=env['values']
    if not isinstance(vals,dict) or not vals or not set(vals)<=limits.keys(): return None
    if any(type(v) not in (int,float) or not isfinite(v) or not limits[k][0]<=v<=limits[k][1] for k,v in vals.items()): return None
    c=env.get('race_conditions')
    if c is not None:
        from urllib.parse import urlsplit,parse_qs
        try:
            if set(c)!={'source_kind','source_url','captured_at','cutoff_at','stabilizer_status','distance_m'}: return None
            if c['source_kind']!='official_pre_cutoff_beforeinfo_label' or c['stabilizer_status'] not in ('used','not_indicated'): return None
            ct=time(c['captured_at']); cd=time(c['cutoff_at']); u=urlsplit(c['source_url'])
            if not (cd==cutoff and ct<=t and timedelta(minutes=5)<=cd-ct<=timedelta(minutes=15)): return None
            if (u.scheme,u.netloc,u.path)!=('https','www.boatrace.jp','/owpc/pc/race/beforeinfo'): return None
            if parse_qs(u.query)!={'rno':[str(snapshot['race'])],'jcd':[f"{int(snapshot['venue_code']):02d}"],'hd':[day.replace('-','')]}: return None
            if c['distance_m'] is not None and (type(c['distance_m'])!=int or not 600<=c['distance_m']<=3000): return None
        except (TypeError,ValueError,KeyError,AttributeError): return None
    return {**env,'values':dict(vals),'scoring_used':False,'calibrated_effect':False}

def predict(snapshot, *, use_comments=True, points=8):
    """Generate ranked triples without odds or outcomes. Expects same-date audited inputs."""
    prohibited={'result','results','finish','payout','official_results','outcome','actual_finish','actual_course','actual_st'}
    if prohibited & snapshot.keys(): raise ValueError('post-event inputs not allowed')
    day=snapshot['event_date']; frozen=time(snapshot['observed_at']); cutoff=time(day+'T'+snapshot['cutoff_jst']+':00+09:00')
    if frozen>=cutoff or frozen.astimezone(JST).date().isoformat()!=day: raise ValueError('not before cutoff on race day')
    entries=list(snapshot['entries']); lanes=[int(e['lane']) for e in entries]; courses=[int(e.get('course',e['lane'])) for e in entries]
    if len(entries)!=6 or sorted(lanes)!=list(range(1,7)) or sorted(courses)!=list(range(1,7)): raise ValueError('six unique lanes/courses required')
    if not 1<=points<=24 or not 1<=int(snapshot['race'])<=12 or not 1<=int(snapshot['venue_code'])<=24: raise ValueError('invalid point count')
    expo=all(value(e.get('exhibition_time'),6,7.999999,None) is not None and value(e.get('exhibition_st'),-.99,.99,None) is not None for e in entries)
    # Missing partial exhibition treated as wholly provisional, never as verified.
    if expo:
        try: observed=time(snapshot['exhibition_observed_at']); expo=observed<=frozen and observed<cutoff and observed.astimezone(JST).date().isoformat()==day
        except (KeyError,TypeError,ValueError): expo=False
    if not expo: courses=lanes[:] # actual exhibition order cannot be inferred from a partial feed
    # Course priors are heuristic log weights, not calibrated probabilities.
    prior=[1.65,.35,.2,.04,-.38,-.65]
    venue_used=False
    # Optional verified historic course win shares, not descriptive venue guesses.
    # The supplied window must close strictly before the target day. Shrink toward course prior.
    ve=snapshot.get('venue_evidence')
    if isinstance(ve,dict) and ve.get('verified') is True and str(ve.get('source','')).startswith('https://') and ve.get('venue_code')==int(snapshot['venue_code']):
        try:
            asof=time(ve['observed_at']); sample=int(ve['sample_races']); shares=[float(x) for x in ve['course_win_shares']]
            if asof<=frozen and asof<cutoff and ve['through_date']<day and sample>=200 and len(shares)==6 and all(isfinite(x) and .003<=x<=.95 for x in shares) and abs(sum(shares)-1)<.02:
                baseline=[exp(x)/sum(exp(y) for y in prior) for x in prior]
                prior=[p+max(-.35,min(.35,.35*log(b/a))) for p,a,b in zip(prior,baseline,shares)]; venue_used=True
        except (TypeError,ValueError,KeyError): pass
    times=[float(e['exhibition_time']) for e in entries] if expo else []
    mid=sum(times)/6 if expo else 0
    boats={}; evidence=[]; missing_st=[]
    for e,c in zip(entries,courses):
        n=int(e['lane']);
        if prohibited & e.keys(): raise ValueError('observed race outcome inputs not allowed')
        win=value(e.get('national_win_rate'),0,10,None); local=value(e.get('local_win_rate'),1,9,win); motor=value(e.get('motor_2rate'),0,100,None); st=value(e.get('average_st'),.05,.35,None)
        if None in (win,motor): raise ValueError('required pre-race strength/motor input missing')
        # Missing average ST is unknown, not an invented measured value.
        if st is None: missing_st.append(n)
        st_signal=(.16-st)*4 if st is not None else 0.
        raw=(win-5.3)*.35+(local-win)*.10+(motor-33)*.012+st_signal-.22*value(e.get('flying'),0,3,0)
        # Tiny samples on new motors and exhibition ST are not decisive; no hard F exclusion.
        speed=(mid-float(e['exhibition_time']))*3 if expo else 0
        # Preserve all measured ST in the published evidence; bound only scoring.
        # A legitimate late start should not invalidate a complete exhibition.
        start=(.12-min(.5,float(e['exhibition_st'])))*1.3 if expo and float(e['exhibition_st'])>=0 else 0 # Negative exhibition ST is not evidence of a legal quick start.
        turn,stretch,exit,seen=comment_adjustment(e.get('comment'),cutoff,frozen,day) if use_comments else (0.,0.,0.,False)
        boats[n]={'course':c,'strength':raw,'speed':speed,'start':start,'turn':turn,'stretch':stretch,'exit':exit,'win':prior[c-1]+raw+speed+start+.65*turn+.14*stretch+.10*exit,'remain':raw*.65+speed*.4+.14*turn+.35*exit}
        if seen:evidence.append({'lane':n,'turn':turn,'stretch':stretch,'exit':exit,'source':e['comment']['source'],'observed_at':e['comment']['observed_at']})
    if len(missing_st)>2: raise ValueError('too many missing average-ST observations')
    inside=next(n for n,b in boats.items() if b['course']==1)
    # Each head scenario has its own second/third condition; inner boat failure need not imply disappearance.
    outcomes=[]
    for a,b,c in permutations(lanes,3):
        head,second,third=boats[a],boats[b],boats[c]; outside=head['course']>1
        v=head['win']
        if outside:
            v-=.35*boats[inside]['turn']; v+=.12*head['stretch']
            # Inner competitor may remain after losing the first mark, not automatic second.
            v+=.28 if b==inside else 0; v+=.15 if c==inside else 0
            v+=.14 if second['course']>head['course'] else 0
        else:
            v+=.22 if second['course']==2 else 0; v+=.12 if third['course']==2 else 0
        v+=second['remain']+.30*(6-second['course'])/5+third['remain']*.70+.22*(6-third['course'])/5
        outcomes.append((f'{a}-{b}-{c}',v))
    ranked=sorted(outcomes,key=lambda x:(-x[1],x[0])); top=ranked[:points]
    # Fixed-budget head-scenario coverage: an alternative is eligible only when
    # its best complete finishing path is competitive on the original score.
    # Never automatically expand the point count. Clear single-head fields stay narrow.
    best_head=ranked[0][0].split('-')[0]
    alternate=next((x for x in ranked if x[0].split('-')[0]!=best_head),None)
    coverage=[]
    if points>=4 and alternate and ranked[0][1]-alternate[1]<=1.5:
        alt_head=alternate[0].split('-')[0]
        desired=2 if points>=8 and ranked[0][1]-alternate[1]<=1.15 else 1
        present=sum(t.split('-')[0]==alt_head for t,_ in top)
        for choice in (x for x in ranked if x[0].split('-')[0]==alt_head and x not in top):
            if present>=desired: break
            replace_index=next((i for i in range(len(top)-1,-1,-1) if top[i][0].split('-')[0]==best_head),None)
            if replace_index is None or sum(t.split('-')[0]==best_head for t,_ in top)<=1: break
            top[replace_index]=choice; present+=1; coverage.append(choice[0])
        top=sorted(top,key=lambda x:(-x[1],x[0]))
    # Identical uniform virtual budget and point count for each arm; paper only.
    q,r=divmod(500,points)
    bets=[{'combination':t,'virtual_yen':100*(q+(i<r))} for i,(t,_) in enumerate(top)]
    scored=[{'combination':t,'relative_score':round(exp(s-ranked[0][1]),7)} for t,s in ranked]
    result={'venue':snapshot['venue'],'venue_code':int(snapshot['venue_code']),'race':int(snapshot['race']),'cutoff_jst':snapshot['cutoff_jst'],'frozen_at':snapshot['observed_at'],'phase':'exhibition' if expo else 'provisional','source':f"https://www.boatrace.jp/owpc/pc/race/{'beforeinfo' if expo else 'racelist'}?hd={day.replace('-', '')}&jcd={int(snapshot['venue_code']):02d}&rno={int(snapshot['race'])}",'scenario':('展示確認・独立研究' if expo else '暫定・展示未確認')+'／選手コメント'+str(len(evidence))+'艇','bets':bets,'model_version':VERSION,'research_only':True,'relative_scores_uncalibrated':True,'comment_features':evidence,'venue_evidence_used':venue_used,'ranked_outcomes':scored,'input_sha256':hashlib.sha256(json.dumps(snapshot,sort_keys=True,ensure_ascii=False).encode()).hexdigest()}
    result['head_scenario_coverage']={'added':coverage,'top_head':int(best_head),'alternative_head':int(alternate[0].split('-')[0]) if alternate else None,'log_score_gap':round(ranked[0][1]-alternate[1],4) if alternate else None}
    result['missing_average_st_lanes']=missing_st
    result['data_quality']='provisional_missing_average_st' if missing_st else ('exhibition' if expo else 'provisional')
    if missing_st: result['scenario']+='／平均ST欠損（'+','.join(map(str,missing_st))+'艇・暫定評価）'
    if expo: result['exhibition']={'observed_at':snapshot['exhibition_observed_at'],'boats':[{'lane':int(e['lane']),'course':c,'st':float(e['exhibition_st']),'time':float(e['exhibition_time'])} for e,c in zip(entries,courses)]}
    if 'environment_observation' in snapshot:
        result['environment_evidence']=environment_evidence(snapshot,frozen,cutoff,day) if expo else None
    return result

def pair(snapshot, points=8):
    return {'without_comments':predict(snapshot,use_comments=False,points=points),'with_comments':predict(snapshot,use_comments=True,points=points),'comparison_kind':'isolated_comment_ablation_not_legacy_baseline'}

