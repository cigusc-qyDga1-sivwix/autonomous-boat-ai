"""Isolated retrospective-only relative ST / conditional residual research.

The existing model controls observed racer strength, local win rate, motor, ST,
exhibition, comment features; no new venue or course-specific ST inputs invented.
Correction priors fitted exclusively to earlier dates, with fixed shrinkage.
"""
import math,collections
ALPHA=40.0
CAP=.35
VERSION='relative-st-inner-residual-research-v0.1'

def probs(row):
    scores={o['combination']:o['relative_score'] for o in row['ranked_outcomes']}
    z=sum(scores.values());return {k:v/z for k,v in scores.items()}

def bin_st(entries,raw):
    if len(entries)!=6 or len(raw)!=6:return None
    try:
        if any(x.get('average_start_timing_imputed') is not False for x in raw):return None
        v={int(e['course']):float(e['average_st']) for e in entries}
        if len(v)!=6 or any(not .05<=n<=.35 for n in v.values()):return None
        gap=round(v[1]-min(v[c] for c in range(2,7)),2)
        return 'fast' if gap<=0 else 'mid' if gap<=.04 else 'slow'
    except (ValueError,TypeError,KeyError):return None

def pos(t,inner):
    return 0 if t[1]==inner else 1 if t[2]==inner else 2

def features(row,s,raw):
    if row['phase']!='exhibition':return None
    c={str(e['lane']):int(e['course']) for e in s['entries']}
    if sorted(c.values())!=list(range(1,7)):return None
    inner=next(k for k,v in c.items() if v==1)
    return inner,c,bin_st(s['entries'],raw)

def fit(train):
    """train items are explicit disjoint earlier-date pairs of row, snapshot, raw, outcome."""
    h=collections.defaultdict(lambda:[0,0,0.0])
    r=collections.defaultdict(lambda:[[0,0.0],[0,0.0],[0,0.0]])
    for row,s,raw,outcome in train:
        if not s['event_date']<'2026-12-29':raise ValueError('holdout day forbidden in fit')
        f=features(row,s,raw)
        if not f:continue
        inner,c,b=f;p=probs(row)
        t=outcome.split('-')
        if b:
            a=h[b];a[0]+=1;a[1]+=int(t[0]==inner);a[2]+=sum(v for k,v in p.items() if k[0]==inner)
        if t[0]!=inner:
            course=c[t[0]];a=r[course];head_mass=sum(v for k,v in p.items() if k[0]==t[0])
            for i in range(3):
                a[i][0]+=int(pos(t,inner)==i)
                a[i][1]+=sum(v for k,v in p.items() if k[0]==t[0] and pos(k.split('-'),inner)==i)/head_mass
    def cap(x):return min(CAP,max(-CAP,x))
    hist={}
    for k,(n,o,e) in h.items():
        q=e/n
        # beta shrink toward base expected conditional mix; half-strength on log odds.
        pp=(o+ALPHA*q)/(n+ALPHA)
        hist[k]={'n':n,'observed':o,'expected':e,'log_odds':cap(.5*math.log((pp/(1-pp))/(q/(1-q))))}
    residual={}
    for course,a in r.items():
        n=sum(o for o,e in a)
        if n==0:continue
        residual[str(course)]={'n':n,'observed':[o for o,e in a],'expected':[e for o,e in a],'log_ratios':[cap(.5*math.log((o+ALPHA*(e/n))/(n+ALPHA)/(e/n))) for o,e in a]}
    return {'version':VERSION,'train_through':'2026-12-28','alpha':ALPHA,'cap':CAP,'head':hist,'residual':residual}

def predict(base,s,raw,priors):
    """Rescore only eligible frozen exhibition observations. No outcomes are inputs."""
    if priors['train_through']>=s['event_date']:raise ValueError('priors not as-of')
    f=features(base,s,raw)
    if not f:return base['bets'],False,False
    inner,c,b=f;p=probs(base)
    # Reweight residual class conditional on candidate outside winner; preserve the
    # model's total score mass for each hypothetical winning lane independently.
    adjusted={}
    for lane in c:
        group={k:v for k,v in p.items() if k[0]==lane};mass=sum(group.values())
        coeff=priors['residual'].get(str(c[lane]),{}).get('log_ratios',[0,0,0]) if lane!=inner else [0,0,0]
        if lane!=inner:
            w={k:v*math.exp(coeff[pos(k.split('-'),inner)]) for k,v in group.items()}
            z=sum(w.values());group={k:v*mass/z for k,v in w.items()}
        if lane==inner and b:
            h=priors['head'].get(b,{}).get('log_odds',0);group={k:v*math.exp(h) for k,v in group.items()}
        adjusted.update(group)
    ranked=sorted(adjusted.items(),key=lambda x:(-x[1],x[0]))
    n=len(base['bets']);top=ranked[:n];best=ranked[0][0][0]
    alt=next((x for x in ranked if x[0][0]!=best),None)
    if alt and n>=4:
        gap=math.log(ranked[0][1]/alt[1])
        if gap<=1.5:
            ah=alt[0][0];desired=2 if n>=8 and gap<=1.15 else 1
            present=sum(k[0]==ah for k,w in top)
            for entry in (x for x in ranked if x[0][0]==ah and x not in top):
                if present>=desired:break
                idx=next((i for i in range(len(top)-1,-1,-1) if top[i][0][0]==best),None)
                if idx is None or sum(k[0]==best for k,w in top)<=1:break
                top[idx]=entry;present+=1
    top=sorted(top,key=lambda x:(-x[1],x[0]));q,r=divmod(500,n)
    bets=[{'combination':k,'virtual_yen':100*(q+(i<r))} for i,(k,w) in enumerate(top)]
    return bets,bool(b),True

# Frozen on 12/29 using only 12/25–28 eligible outcomes. No same-day refit.
ACTIVATE_FROM="2026-12-30"
DISPLAY_VERSION="companion-independent-research-v1.4"
PRIORS_SHA256="80bfcff0f93e4cf0781a09cf996d493ef8b497bf2046ebb8b32cba311875cd10"
FROZEN_PRIORS={'version': 'relative-st-inner-residual-research-v0.1', 'train_through': '2026-12-28', 'alpha': 40.0, 'cap': 0.35, 'head': {'slow': {'n': 56, 'observed': 20, 'expected': 22.852205837597012, 'log_odds': -0.06228341367857077}, 'mid': {'n': 243, 'observed': 142, 'expected': 123.4967093535184, 'log_odds': 0.13184101412895127}, 'fast': {'n': 124, 'observed': 81, 'expected': 70.49008974951737, 'log_odds': 0.1337904451600596}}, 'residual': {'2': {'n': 68, 'observed': [33, 11, 24], 'expected': [16.547505905838772, 15.97024985556698, 35.482244238594255], 'log_ratios': [0.2430659481165139, -0.1090487070362839, -0.11392199035721097]}, '3': {'n': 63, 'observed': [23, 13, 27], 'expected': [16.877852870771957, 15.12459954574377, 30.997547583484284], 'log_ratios': [0.10018941879521563, -0.04491883614399224, -0.041082748121708236]}, '5': {'n': 32, 'observed': [14, 6, 12], 'expected': [8.57808631389746, 7.357496686464117, 16.064416999638425], 'log_ratios': [0.12378852989428224, -0.04278021246042369, -0.05964394336897045]}, '4': {'n': 49, 'observed': [8, 9, 32], 'expected': [13.453788205292733, 11.682309443924614, 23.863902350782652], 'log_ratios': [-0.12627479031944447, -0.06757286262277347, 0.08601233221219762]}, '6': {'n': 11, 'observed': [8, 0, 3], 'expected': [3.101665770650674, 2.541088985072635, 5.357245244276691], 'log_ratios': [0.14656778818608038, -0.12147308930519474, -0.04985728049461034]}}, 'sample_counts': {'2026-12-25_all': 168, 'source_excluded': 110, 'label_excluded': 40, '2026-12-25_training': 126, '2026-12-26_all': 144, '2026-12-26_training': 98, '2026-12-27_all': 180, '2026-12-27_training': 144, '2026-12-28_all': 168, '2026-12-28_training': 142}}


def priors_verified():
    import hashlib,json
    return hashlib.sha256(json.dumps(FROZEN_PRIORS,indent=2).encode()).hexdigest()==PRIORS_SHA256
