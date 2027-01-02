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

class TestForwardRelativeST(unittest.TestCase):
    def future(self):
        d=fixture();d['event_date']='2026-12-30';v=d['race_records']['18-1']['versions'][0]
        v['frozen_at_utc']='2026-12-29T23:05:00+00:00';v['phase']='exhibition'
        for e in v['racers']:e.update(average_start_timing_imputed=False,exhibition_st=.11,exhibition_time=6.8)
        h,p=empty();h['event_date']=p['event_date']=d['event_date']
        n=datetime.fromisoformat('2026-12-30T08:20:00+09:00')
        return d,h,p,n
    def test_future_experiment_and_comparator(self):
        from scripts.companion_compare import compare
        d,h,p,n=self.future();before=copy.deepcopy(d)
        pub,h=build(d,h,p,n,lambda *args:{},lambda:n);r=pub['forecasts'][0];a=h['records'][0]
        self.assertEqual(d,before);self.assertEqual(r['model_version'],'companion-independent-research-v1.4')
        self.assertTrue(r['candidate_features']['experimental']);self.assertTrue(r['candidate_features']['relative_average_st'])
        self.assertTrue(r['candidate_features']['inside_residual']);self.assertEqual(r['candidate_features']['priors_train_through'],'2026-12-28')
        self.assertIn('効果未検証',r['scenario']);self.assertEqual(a['v13_comparison_model'],'companion-independent-research-v1.3')
        self.assertNotEqual(r['input_sha256'],r['v13_input_sha256']);self.assertNotIn('head_scenario_coverage',r)
        for arm in (r['bets'],a['v13_comparison_bets'],a['baseline_bets'],a['comment_ablation_bets']):
            self.assertEqual(len(arm),2);self.assertEqual(sum(b['virtual_yen'] for b in arm),50000)
        p2,h2=build(d,h,pub,n,lambda *args:{},lambda:n);self.assertEqual(p2,pub);self.assertEqual(h2,h)
        d['race_records']['18-1']['official_pay']={'verified':True,'source':'boatrace_official_pay','finish':'2-1-3','payout_per_100':300}
        c=compare(h,d,{r['input_sha256']:'2026-12-30T08:25:00+09:00'},)
        self.assertEqual(c['paired'],1);self.assertEqual(c['experimental_vs_v13']['paired'],1)
        self.assertEqual(c['experimental_vs_v13']['arms']['v13']['stake'],50000)
        self.assertEqual(compare(h,d,{r['input_sha256']:'2026-12-30T08:44:00+09:00'})['experimental_vs_v13']['paired'],0)
    def test_pre_activation_preserves_model(self):
        d=fixture();h,p=empty();pub,h=build(d,h,p,NOW,lambda *args:{},lambda:NOW)
        self.assertEqual(pub['forecasts'][0]['model_version'],'companion-independent-research-v1.3')
        self.assertNotIn('v13_comparison_bets',h['records'][0])
    def test_provisional_explicit_fallback(self):
        d,h,p,n=self.future();v=d['race_records']['18-1']['versions'][0];v['phase']='baseline'
        pub,h=build(d,h,p,n,lambda *args:{},lambda:n);r=pub['forecasts'][0]
        self.assertFalse(r['candidate_features']['inside_residual']);self.assertIn('v1.3暫定準拠',r['scenario'])
        self.assertEqual(r['bets'],h['records'][0]['v13_comparison_bets'])
    def test_invalid_prior_does_not_activate(self):
        from scripts import companion_relative_st as relative
        d,h,p,n=self.future(); prior=relative.PRIORS_SHA256
        try:
            relative.PRIORS_SHA256='0'*64
            pub,h=build(d,h,p,n,lambda *args:{},lambda:n)
            self.assertEqual(pub['forecasts'][0]['model_version'],'companion-independent-research-v1.3')
            self.assertNotIn('v13_comparison_bets',h['records'][0])
        finally: relative.PRIORS_SHA256=prior
    def test_future_prior_rejected(self):
        from scripts import companion_relative_st as relative
        from scripts.companion_model import predict
        from scripts.companion_feed import adapt
        d,h,p,n=self.future(); s, *_=adapt(d,n)[0]; model=predict(s,points=2)
        future=copy.deepcopy(relative.FROZEN_PRIORS);future['train_through']='2026-12-30'
        self.assertRaises(ValueError,relative.predict,model,s,s['entries'],future)
        self.assertRaises(ValueError,relative.fit,[(model,s,s['entries'],'1-2-3')])

class TestEnvironmentResearch(unittest.TestCase):
    def test_verified_site_observation_opt_in_and_scoring_unchanged(self):
        from scripts.companion_model import predict
        d=fixture();v=d['race_records']['18-1']['versions'][0];v['phase']='exhibition'
        for r in v['racers']:r.update(exhibition_st=.11,exhibition_time=6.8)
        v['weather_observed']={'wind_speed':5,'wave_height':4,'water_temperature':12,'wind_direction_number':3}
        v['weather_used']={**v['weather_observed'],'source':'boatrace_preview','site_observed':True}
        v['weather_lab_integration']={'result_data_used':False}
        before=copy.deepcopy(d)
        baseline=adapt(d,NOW)[0][0]; candidate=adapt(d,NOW,include_environment=True)[0][0]
        self.assertEqual(d,before); self.assertNotIn('environment_observation',baseline)
        p=predict(baseline); c=predict(candidate)
        self.assertEqual(p['bets'],c['bets']);self.assertEqual(p['ranked_outcomes'],c['ranked_outcomes'])
        self.assertEqual(c['environment_evidence']['values'],{'wind_speed':5,'wave_height':4,'water_temperature':12})
        self.assertFalse(c['environment_evidence']['scoring_used'])
        self.assertEqual(c['environment_evidence']['recorded_at'],candidate['exhibition_observed_at'])
        self.assertNotIn('environment_evidence',p)
        for field,value in [('race',2),('source_sha256','invalid'),('recorded_at',DAY+'T08:44:00+09:00')]:
            bad=copy.deepcopy(candidate);bad['environment_observation'][field]=value
            self.assertIsNone(predict(bad)['environment_evidence'])
        bad=copy.deepcopy(candidate);bad['environment_observation']['values']['result']=1
        self.assertIsNone(predict(bad)['environment_evidence'])
        v['weather_used']['source']='open-meteo-jma'
        self.assertNotIn('environment_observation',adapt(d,NOW,include_environment=True)[0][0])
        v['weather_used']['source']='boatrace_preview';v['weather_used']['wave_height']=99
        self.assertNotIn('wave_height',adapt(d,NOW,include_environment=True)[0][0]['environment_observation']['values'])
        v['weather_lab_integration']['result_data_used']=True
        self.assertNotIn('environment_observation',adapt(d,NOW,include_environment=True)[0][0])
    def test_default_build_unmodified(self):
        d=fixture();h,p=empty()
        v=d['race_records']['18-1']['versions'][0]
        v['weather_used']={'source':'open-meteo-jma','site_observed':False,'wind_speed':5}
        pub,_=build(d,h,p,NOW,lambda *args:{},lambda:NOW)
        self.assertNotIn('environment_evidence',pub['forecasts'][0])

class TestStabilizerEvidence(unittest.TestCase):
    def test_board_opt_in_immutable_and_rejected_after_freeze(self):
        from scripts.companion_model import predict
        d=fixture();v=d['race_records']['18-1']['versions'][0];v['phase']='exhibition'
        v['frozen_at_utc']=DAY+'T08:20:00+09:00'
        n=datetime.fromisoformat(DAY+'T08:21:00+09:00')
        # Freeze must be near enough to cutoff for actual official capture.
        v['cutoff_jst']=d['race_records']['18-1']['cutoff_jst']='08:31'
        for b in v['racers']: b.update(exhibition_st=.11,exhibition_time=6.8)
        v['weather_observed']={'wind_speed':7,'wave_height':6}
        c={'event_date':DAY,'venue_code':18,'race':1,'cutoff_at':DAY+'T08:31:00+09:00',
           'captured_at':DAY+'T08:19:00+09:00','source_kind':'official_pre_cutoff_beforeinfo_label',
           'source_url':'https://www.boatrace.jp/owpc/pc/race/beforeinfo?rno=1&jcd=18&hd=20261224',
           'stabilizer_status':'used','distance_m':1200}
        v['weather_used']={**v['weather_observed'],'source':'boatrace_preview','site_observed':True,'race_conditions':c}
        v['weather_lab_integration']={'result_data_used':False}
        before=copy.deepcopy(d);base=adapt(d,n)[0][0];candidate=adapt(d,n,include_environment=True)[0][0]
        self.assertEqual(d,before);self.assertEqual(predict(base)['bets'],predict(candidate)['bets'])
        evidence=predict(candidate)['environment_evidence']
        self.assertEqual(evidence['race_conditions']['stabilizer_status'],'used')
        self.assertFalse(evidence['scoring_used'])
        bad=copy.deepcopy(candidate);bad['environment_observation']['race_conditions']['captured_at']=DAY+'T08:22:00+09:00'
        self.assertIsNone(predict(bad)['environment_evidence'])
        c['captured_at']=DAY+'T08:22:00+09:00'
        self.assertNotIn('race_conditions',adapt(d,n,include_environment=True)[0][0]['environment_observation'])

