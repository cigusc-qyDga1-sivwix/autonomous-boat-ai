"""Paper comparison using frozen companion record and verified, timely publication evidence."""
from datetime import datetime, timedelta, timezone
import argparse,json
from pathlib import Path
JST=timezone(timedelta(hours=9))
def compare(history,ledger,proof):
    day=history['event_date']
    if ledger.get('event_date')!=day:raise ValueError('mismatched dates')
    # proof maps forecast input SHA to verified remote read-back timestamp.
    # Without verified evidence, NEVER count a forecast as prospective.
    selected={}
    for rec in history['records']:
        row=rec['forecast'];sha=row['input_sha256']
        try:
            observed=datetime.fromisoformat(proof[sha])
            freeze=datetime.fromisoformat(row['frozen_at'])
            cutoff=datetime.fromisoformat(day+'T'+row['cutoff_jst']+':00+09:00')
            if not freeze<=observed<cutoff:continue
            key=f"{row['venue_code']}-{row['race']}"
            if key not in selected or freeze>datetime.fromisoformat(selected[key]['forecast']['frozen_at']):selected[key]=rec
        except (KeyError,ValueError,TypeError):continue
    sums={tag:{'hit':0,'stake':0,'return':0} for tag in ['independent','legacy','no_comment']}
    n=0;excluded=0
    for key,rec in selected.items():
        base=(ledger.get('race_records') or {}).get(key) or {}
        pay=base.get('official_pay') or {}
        if pay.get('verified') is not True or pay.get('source')!='boatrace_official_pay' or pay.get('void_trifecta') or pay.get('refunded_boats') or base.get('official_withdrawal') or base.get('settlement_alert') or base.get('payouts'):
            excluded+=1;continue
        r=rec['forecast'];v=next((v for v in base.get('versions',[]) if v.get('sha256')==rec['source_sha256']),None)
        if not v or v.get('bets')!=rec['baseline_bets']:
            excluded+=1;continue
        arms={'independent':r['bets'],'legacy':rec['baseline_bets'],'no_comment':rec['comment_ablation_bets']}
        if len({len(a) for a in arms.values()})!=1 or any(sum(x['virtual_yen'] for x in a)!=50000 for a in arms.values()):
            excluded+=1;continue
        finish=pay.get('finish');div=pay.get('payout_per_100')
        if not isinstance(div,int) or div<100 or not isinstance(finish,str):
            excluded+=1;continue
        n+=1
        for tag, bets in arms.items():
            winning=sum(x['virtual_yen'] for x in bets if x['combination']==finish)
            totals=sums[tag]; totals['hit']+=bool(winning);totals['stake']+=50000;totals['return']+=winning*div//100
    for totals in sums.values():
        totals['roi']=round(totals['return']/totals['stake'],4) if totals['stake'] else None
    return {'date':day,'paired':n,'excluded_after_readback':excluded,'without_proof':len({(r['forecast']['venue_code'],r['forecast']['race']) for r in history['records']})-len(selected),'arms':sums,'caution':'Same frozen source card, points and virtual budget; comment enrichment can be later than legacy freeze. Not a controlled estimate of legacy vs new model causal effect. No actual wager.'}
def main():
    ap=argparse.ArgumentParser();ap.add_argument('history',type=Path);ap.add_argument('ledger',type=Path);ap.add_argument('proof',type=Path);args=ap.parse_args()
    print(json.dumps(compare(*[json.loads(x.read_text()) for x in (args.history,args.ledger,args.proof)]),ensure_ascii=False,indent=2))
if __name__=='__main__':main()
