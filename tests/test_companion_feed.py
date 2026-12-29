import unittest,copy
from datetime import datetime
from scripts.companion_feed import build,adapt,parse_comments,comment_url,HISTORY,SCHEMA
NOW=datetime.fromisoformat("2026-12-24T08:20:00+09:00")
DAY="2026-12-24"
def fixture():
    rows=[{'lane':n,'course':n,'racer_id':4000+n,'name':f'選手{n}','national_win_rate':5.5,'average_start_timing':.15,'motor_top_2_percent':33,'exhibition_st':None,'exhibition_time':None} for n in range(1,7)]
    v={'venue':'徳山','race':1,'phase':'baseline','cutoff_jst':'08:43','frozen_at_utc':'2026-12-23T22:00:00+00:00','sha256':'a'*64,'racers':rows,'bets':[{'combination':'1-2-3','virtual_yen':25000},{'combination':'2-1-3','virtual_yen':25000}],'model_version':'test'}
    r={'venue':'徳山','venue_code':'18','race':1,'cutoff_jst':'08:43','versions':[v],'official_pay':{'result':'9-9-9'}}
    return {'event_date':DAY,'race_records':{'18-1':r}}
def empty():return {'schema':HISTORY,'event_date':DAY,'records':[]},{'schema':SCHEMA,'event_date':DAY,'forecasts':[]}
class TestFeed(unittest.TestCase):
    def test_forecast_and_no_mutation(self):
        doc=fixture(); before=copy.deepcopy(doc);h,p=empty()
        comments=lambda *args: {1:{'text':'ターンも流れる','source':'https://example.org','observed_at':NOW.isoformat()}}
        pub,history=build(doc,h,p,NOW,comments,lambda:NOW)
        self.assertEqual(doc,before)
        r=pub['forecasts'][0]; self.assertEqual(r['phase'],'provisional');self.assertEqual(len(r['bets']),2);self.assertEqual(sum(x['virtual_yen'] for x in r['bets']),50000)
        self.assertEqual(len(r['comment_features']),1);self.assertEqual(len(history['records']),1)
        self.assertFalse(history['records'][0]['publication_verified'])
        p2,h2=build(doc,history,pub,NOW,comments,lambda:NOW)
        self.assertEqual(h2,history);self.assertEqual(p2,pub)
    def test_late_fails(self):
        doc=fixture();h,p=empty()
        now=datetime.fromisoformat(DAY+'T08:39:00+09:00')
        self.assertFalse(adapt(doc,now))
        self.assertFalse(build(doc,h,p,NOW,lambda *args:{},lambda:now)[0]['forecasts'])
    def test_exhibition_only_intake_extension(self):
        doc=fixture();h,p=empty();v=doc['race_records']['18-1']['versions'][0];v['phase']='exhibition';v['frozen_at_utc']=DAY+'T08:38:05+09:00'
        for e in v['racers']:e.update(exhibition_st=.11,exhibition_time=6.8)
        n=datetime.fromisoformat(DAY+'T08:38:30+09:00')
        pub,h=build(doc,h,p,n,lambda *args:{},lambda:n)
        self.assertEqual(pub['forecasts'][0]['phase'],'exhibition')
        self.assertEqual(len(h['records']),1)
        n=datetime.fromisoformat(DAY+'T08:39:00+09:00');self.assertFalse(adapt(doc,n))
        self.assertFalse(build(doc,*empty(),n,lambda *args:{},lambda:n)[0]['forecasts'])
    def test_missing_st_still_generates_provisional(self):
        doc=fixture();h,p=empty();doc['race_records']['18-1']['versions'][0]['racers'][5]['average_start_timing']=None
        pub,h=build(doc,h,p,NOW,lambda *args:{},lambda:NOW)
        self.assertEqual(pub['forecasts'][0]['missing_average_st_lanes'],[6])
        self.assertEqual(len(h['records']),1)
    def test_legal_low_win_rate_and_late_st_published(self):
        doc=fixture();h,p=empty();v=doc['race_records']['18-1']['versions'][0];v['phase']='exhibition'
        for e in v['racers']:e.update(exhibition_st=.11,exhibition_time=6.8)
        v['racers'][5]['national_win_rate']=.92
        v['racers'][2]['exhibition_st']=.59;v['racers'][3]['exhibition_st']=.71
        before=copy.deepcopy(doc);pub,h=build(doc,h,p,NOW,lambda *args:{},lambda:NOW)
        self.assertEqual(doc,before); self.assertEqual(len(pub['forecasts']),1)
        row=pub['forecasts'][0];self.assertEqual(row['phase'],'exhibition')
        self.assertEqual([b['st'] for b in row['exhibition']['boats']][2:4],[.59,.71])
        self.assertEqual(len(row['bets']),2);self.assertEqual(sum(b['virtual_yen'] for b in row['bets']),50000)
        self.assertEqual(len(h['records']),1)
    def test_invalid_snapshot(self):
        doc=fixture();doc['race_records']['18-1']['versions'][0]['frozen_at_utc']='2026-12-24T08:44:00+09:00'
        self.assertFalse(adapt(doc,NOW))
    def test_comment_identity(self):
        raw='<h2>12月24日</h2><h2>1R 一般戦</h2><section><h3>選手コメント</h3><dl><dt class="no1"></dt><dd><strong><a href="https://boatrace.jp/racer?toban=4001">選手1</a></strong>ターンが流れる。</dd></dl></section>'
        entries=fixture()['race_records']['18-1']['versions'][0]['racers']
        url=comment_url(DAY,20,1)
        self.assertEqual(parse_comments(raw,DAY,20,1,entries,url,NOW)[1]['text'],'ターンが流れる。')
        entries[0]['racer_id']=9999;self.assertFalse(parse_comments(raw,DAY,20,1,entries,url,NOW))
if __name__=='__main__': unittest.main()
class TestCompare(unittest.TestCase):
    def test_requires_timely_publication_and_official_result(self):
        from scripts.companion_compare import compare
        d=fixture();h,p=empty();pub,h=build(d,h,p,NOW,lambda *args:{},lambda:NOW)
        d['race_records']['18-1']['official_pay']={'verified':True,'source':'boatrace_official_pay','finish':'2-1-3','payout_per_100':300}
        self.assertEqual(compare(h,d,{})['paired'],0)
        key=pub['forecasts'][0]['input_sha256']
        out=compare(h,d,{key:'2026-12-24T08:25:00+09:00'})
        self.assertEqual(out['paired'],1)
        self.assertEqual(out['arms']['legacy']['return'],75000)
        self.assertEqual(out['by_model_version'][pub['forecasts'][0]['model_version']]['paired'],1)
        self.assertEqual(out['by_model_version'][pub['forecasts'][0]['model_version']]['arms']['legacy']['head_miss'],0)
        self.assertEqual(compare(h,d,{key:'2026-12-24T08:44:00+09:00'})['paired'],0)
