import unittest,copy
from scripts.companion_model import predict,pair
class TestResearch(unittest.TestCase):
    def fixture(self):
        return dict(event_date='2026-12-24',venue='架空',venue_code=20,race=1,cutoff_jst='10:00',observed_at='2026-12-24T09:40:00+09:00',exhibition_observed_at='2026-12-24T09:30:00+09:00',source='https://www.boatrace.jp/test',entries=[dict(lane=i,course=i,national_win_rate=5.5,local_win_rate=5.5,motor_2rate=33,average_st=.15,flying=0,exhibition_st=.11,exhibition_time=6.8) for i in range(1,7)])
    def test_fixture(self):
        x=self.fixture(); x['entries'][0]['comment']=dict(text='操縦性が駄目でターンも流れる',source='https://example.org/comment',observed_at='2026-12-24T09:25:00+09:00'); before=copy.deepcopy(x); p=pair(x)
        a,b=p['without_comments'],p['with_comments']; self.assertEqual(x,before); self.assertEqual(a['input_sha256'],b['input_sha256']); self.assertEqual(len(b['ranked_outcomes']),120); self.assertEqual(len(b['bets']),8); self.assertEqual(sum(x['virtual_yen'] for x in b['bets']),50000); self.assertNotEqual(a['ranked_outcomes'],b['ranked_outcomes']); self.assertEqual(b['comment_features'][0]['turn'],-1); self.assertEqual(b['phase'],'exhibition')
    def test_no_leak(self):
        x=self.fixture(); x['observed_at']='2026-12-24T10:00:00+09:00'; self.assertRaises(ValueError,predict,x)
        x=self.fixture(); x['finish']='1-2-3'; self.assertRaises(ValueError,predict,x)
    def test_late_comment(self):
        x=self.fixture(); x['entries'][0]['comment']=dict(text='ターンも流れる',source='https://example.org',observed_at='2026-12-24T10:00:00+09:00'); p=pair(x); self.assertEqual(p['with_comments']['ranked_outcomes'],p['without_comments']['ranked_outcomes'])
    def test_partial_exhibition(self):
        x=self.fixture(); del x['entries'][0]['exhibition_st']; self.assertEqual(predict(x)['phase'],'provisional'); self.assertNotIn('exhibition',predict(x))
    def test_fastest_weak_turn_and_negation(self):
        x=self.fixture(); x['entries'][0]['exhibition_time']=6.72; x['entries'][0]['comment']=dict(text='操縦性が駄目でターンも流れる',source='https://example.org',observed_at='2026-12-24T09:00:00+09:00'); p=pair(x); a,b=p['without_comments'],p['with_comments']; self.assertNotEqual(a['ranked_outcomes'],b['ranked_outcomes']); self.assertEqual(b['comment_features'][0]['turn'],-1)
        x['entries'][0]['comment']['text']='ターンも流れる感じはない'; self.assertEqual(predict(x)['comment_features'][0]['turn'],0)
    def test_negative_st_no_bonus_and_missing_neutral(self):
        x=self.fixture(); x['entries'][1]['exhibition_st']=-.08; a=predict(x); x['entries'][1]['exhibition_st']=.12; b=predict(x); self.assertEqual(a['ranked_outcomes'],b['ranked_outcomes']); x['entries'][2]['comment']={'text':'流れる','source':'https://example.org'}; self.assertEqual(predict(x)['ranked_outcomes'],b['ranked_outcomes'])
    def test_venue_data(self):
        x=self.fixture(); base=predict(x); x['venue_evidence']=dict(verified=True,source='https://example.org',venue_code=20,observed_at='2026-12-24T09:00:00+09:00',through_date='2026-12-23',sample_races=300,course_win_shares=[.48,.14,.12,.11,.09,.06]); v=predict(x); self.assertTrue(v['venue_evidence_used']); self.assertNotEqual(v['ranked_outcomes'],base['ranked_outcomes']); x['venue_evidence']['through_date']='2026-12-24'; self.assertFalse(predict(x)['venue_evidence_used']); self.assertEqual(predict(x)['ranked_outcomes'],base['ranked_outcomes'])
    def test_opponent_strength_not_own_strength(self):
        x=self.fixture(); x['entries'][3]['comment']=dict(text='足は普通。伸びがいい人には行かれる。出足は悪くない。',source='https://example.org',observed_at='2026-12-24T09:00:00+09:00')
        c=predict(x)['comment_features'][0];self.assertEqual(c['stretch'],-1);self.assertEqual(c['exit'],1)
        x['entries'][3]['comment']['text']='伸びがいい。';self.assertEqual(predict(x)['comment_features'][0]['stretch'],1)
    def test_missing_average_st_flag_and_no_input_imputation(self):
        x=self.fixture();x['entries'][5]['average_st']=None; before=copy.deepcopy(x);p=predict(x)
        self.assertEqual(x,before);self.assertEqual(p['missing_average_st_lanes'],[6])
        self.assertEqual(p['data_quality'],'provisional_missing_average_st');self.assertIn('平均ST欠損',p['scenario'])
        self.assertEqual(p['phase'],'exhibition');self.assertEqual(sum(e['virtual_yen'] for e in p['bets']),50000)
        x['entries'][4]['average_st']=None;x['entries'][3]['average_st']=None
        self.assertRaises(ValueError,predict,x)
    def test_head_scenario_respects_gap_and_budget(self):
        x=self.fixture();p=predict(x,points=8);self.assertGreaterEqual(len({b['combination'][0] for b in p['bets']}),2)
        self.assertEqual(len(p['bets']),8);self.assertEqual(sum(b['virtual_yen'] for b in p['bets']),50000)
        x['entries'][0].update(national_win_rate=8.5,local_win_rate=8.5,motor_2rate=75,average_st=.07,exhibition_time=6.60)
        for e in x['entries'][1:]:e.update(national_win_rate=3.5,local_win_rate=3.5,motor_2rate=15,average_st=.25,exhibition_time=6.99)
        p=predict(x,points=8);self.assertEqual(p['head_scenario_coverage']['added'],[]);self.assertEqual({b['combination'][0] for b in p['bets']},{'1'})
    def test_rookie_and_measured_late_st(self):
        x=self.fixture(); x['entries'][5]['national_win_rate']=.92
        x['entries'][2]['exhibition_st']=.59; x['entries'][3]['exhibition_st']=.71
        x['entries'][0]['course']=2; x['entries'][1]['course']=1
        before=copy.deepcopy(x); p=predict(x)
        self.assertEqual(x,before); self.assertEqual(p['phase'],'exhibition')
        self.assertEqual([b['st'] for b in p['exhibition']['boats']][2:4],[.59,.71])
        self.assertEqual(p['exhibition']['boats'][0]['course'],2)
        self.assertEqual(len(p['ranked_outcomes']),120)
        self.assertEqual(sum(t['virtual_yen'] for t in p['bets']),50000)
        x['entries'][2]['exhibition_st']=.50; x['entries'][3]['exhibition_st']=.50
        self.assertEqual(predict(x)['ranked_outcomes'],p['ranked_outcomes'])
        x['entries'][2]['exhibition_st']=-.59; q=predict(x)
        self.assertEqual(q['exhibition']['boats'][2]['st'],-.59)
        x['entries'][2]['exhibition_st']=.12
        self.assertEqual(predict(x)['ranked_outcomes'],q['ranked_outcomes'])
        x['entries'][2]['exhibition_st']=None
        self.assertEqual(predict(x)['phase'],'provisional')
        for bad in (-.01,10.01,None,float('nan')):
            x['entries'][5]['national_win_rate']=bad
            self.assertRaises(ValueError,predict,x)
    def test_invalid(self):
        x=self.fixture(); x['entries'][1]['course']=1; self.assertRaises(ValueError,predict,x)
if __name__=='__main__':unittest.main()
