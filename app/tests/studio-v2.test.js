'use strict';
const test=require("node:test");
const assert=require('node:assert/strict');
const fs=require('node:fs');
const v2=require('../studio-v2.js');
const policy=require('../ticket-policy.js');
const html=fs.readFileSync('app/studio-v2.html','utf8');
const css=fs.readFileSync('app/studio-v2.css','utf8');
const js=fs.readFileSync('app/studio-v2.js','utf8');

const sample={
  event_date:'2026-11-16',mode:'auto-live',updated_at_utc:'2026-11-16T09:20:00Z',
  forecast_races:[{
    venue:'若松',race:8,cutoff_jst:'18:45',classification:'WATCH',phase:'exhibition',
    sha256:'a'.repeat(64),frozen_at_utc:'2026-11-16T09:30:00Z',
    entry_exhibition_gate:{final_eligible:true},
    exhibition_input_check:{verified_before_freeze:true},
    racers:[1,2,3,4,5,6].map(i=>({lane:i,course:i,exhibition_st:.12,exhibition_time:6.83})),
    bets:[{combination:'1-3-4',virtual_yen:30000},{combination:'1-4-3',virtual_yen:20000}]
  }],
  official_results:{}
};
const r=sample.forecast_races[0];
assert.equal(v2.frozenStatus(r,sample,policy),true);
assert.equal(v2.racePhase(r,sample,policy),'formal');
assert.equal(v2.frozenStatus({...r,classification:'SKIP'},sample,policy),false);
assert.equal(v2.frozenStatus({...r,phase:'baseline'},sample,policy),false);
assert.equal(v2.frozenStatus({...r,exhibition_input_check:{}},sample,policy),false);
assert.equal(v2.frozenStatus({...r,entry_exhibition_gate:{final_eligible:false}},sample,policy),false);
assert.equal(v2.frozenStatus({...r,frozen_at_utc:'2026-11-16T09:44:59Z'},sample,policy),false);
assert.equal(v2.frozenStatus({...r,sha256:'wrong'},sample,policy),false);
assert.equal(v2.frozenStatus(r,{...sample,mode:'manual'},policy),false);
assert.equal(v2.frozenStatus(r,sample,null),false);
assert.equal(v2.sumBets(r),50000);

// Confidence is model-relative, not a calibrated hit probability or an ROI claim.
// The 120 canonical outcome weights must be the SAME source as immutable tickets.
const allCombos=[];
for(let a=1;a<=6;a++)for(let b=1;b<=6;b++)if(a!==b)
 for(let c=1;c<=6;c++)if(c!==a&&c!==b)allCombos.push(a+'-'+b+'-'+c);
assert.equal(allCombos.length,120);
const scoredOutcomes=allCombos.map(combination=>({
 combination,relative_score:combination==='1-3-4'?8:combination==='1-4-3'?4:1
}));
const confidenceFixture={
 ...r,model_role:'main',relative_scores_uncalibrated:true,
 head_course_shares:[.69,.08,.07,.06,.05,.05].map((relative_share,i)=>({lane:i+1,relative_share})),
 head_weight_concentration:.69,head_weight_gap:.61,
 interaction_primary:{
  role_evaluation_source:'same_final_ranked_120_as_primary_bets',
  ranked_outcomes:scoredOutcomes
 }
};
const originalConfidenceSource=JSON.stringify(confidenceFixture);
const view=v2.confidenceView(confidenceFixture);
assert.equal(view.head.lane,1);
assert.equal(view.head.share,.69);
assert.ok(Math.abs(view.head.gap-.61)<1e-10);
assert.equal(view.coverage.selected,2);
assert.equal(view.coverage.possible,120);
assert.ok(Math.abs(view.coverage.share-12/130)<1e-10);
assert.equal(JSON.stringify(confidenceFixture),originalConfidenceSource,'confidence cannot mutate forecasts or stakes');
assert.deepEqual(v2.confidenceView({...confidenceFixture,bets:confidenceFixture.bets.map(b=>({...b,virtual_yen:1000}))}),view,
 'virtual allocation must not alter model confidence');
assert.equal(v2.confidenceView({...confidenceFixture,interaction_primary:{...confidenceFixture.interaction_primary,ranked_outcomes:[]}}).coverage,null,
 'missing canonical 120 outcome scores must fail closed');
assert.equal(v2.confidenceView({...confidenceFixture,interaction_primary:{...confidenceFixture.interaction_primary,
 ranked_outcomes:[...scoredOutcomes.slice(0,-1),{...scoredOutcomes[119],relative_score:NaN}]}}).coverage,null,
 'invalid model scores must fail closed');
assert.equal(v2.confidenceView({...confidenceFixture,model_role:'research_shadow'}).head,null,
 'research shadow cannot masquerade as main confidence');
assert.equal(v2.confidenceView({...confidenceFixture,head_weight_concentration:.9}).head,null,
 'inconsistent head share cannot be shown');
assert.equal(v2.confidenceView(r).head,null,'missing main evidence must be unknown');
assert.match(js,/function confidencePanel\(r,detail=false\)/);
assert.match(js,/closedNote\+confidencePanel\(r\)/);
assert.match(js,/confidencePanel\(r,true\)/);
assert.match(js,/BUY判定とは独立です/);
assert.match(css,/\.v2-confidence-caption/);
assert.match(css,/\.v2-confidence-explainer/);

assert.equal(v2.money(50000),'50,000円');
assert.equal(v2.validCombo('1-3-4'),true);
assert.equal(v2.validCombo('1-1-3'),false);
assert.equal(v2.validClock('24:12'),false);
assert.equal(v2.jstDay(new Date('2026-11-15T15:30:00Z')),'2026-11-16');
assert.equal(v2.cutoffMs('2026-11-16','18:45')-Date.parse('2026-11-16T09:45:00Z'),0);
// Cutoff at 11:00 JST remains visible until 11:10:00 (read-only).
const cutoff=Date.parse('2026-11-17T11:00:00+09:00');
const eleven={cutoff_jst:'11:00'};
assert.equal(v2.POST_CUTOFF_GRACE_MS,600000);
assert.equal(v2.recentCutoff(eleven,'2026-11-17',cutoff-1),false);
assert.equal(v2.visibleAroundCutoff(eleven,'2026-11-17',cutoff-1),true);
assert.equal(v2.recentCutoff(eleven,'2026-11-17',cutoff),true);
assert.equal(v2.recentCutoff(eleven,'2026-11-17',cutoff+599999),true);
assert.equal(v2.recentCutoff(eleven,'2026-11-17',cutoff+600000),true);
assert.equal(v2.recentCutoff(eleven,'2026-11-17',cutoff+600001),false);
assert.equal(v2.visibleAroundCutoff(eleven,'2026-11-17',cutoff+600001),false);
assert.equal(v2.visibleAroundCutoff({cutoff_jst:'invalid'},'2026-11-17',cutoff),false);
assert.equal(v2.recentCutoff(eleven,'2026-11-16',cutoff),false);
assert.equal(v2.sumBets(r),50000,'grace-period display never rewrites stakes');

assert.equal(v2.normalize(sample).forecast_races.length,1);
assert.throws(()=>v2.normalize({...sample,mode:'manual'}),/正式な自動予想/);
assert.equal(v2.normalize({...sample,forecast_races:[]}).forecast_races.length,0);

const key=sample.event_date+'|'+r.venue+'|'+r.race;
const official={source:'boatrace_official_pay',verified:true,finish:'1-3-4',
  payout_per_100:550,snapshot_sha256:r.sha256};
const source={...sample,official_results:{[key]:official}};
assert.deepEqual(v2.officialOutcome(r,source),{
  finish:'1-3-4',hit:true,payoutPer100:550,source:'boatrace_official_pay'});
assert.equal(v2.officialOutcome(r,{...source,official_results:{[key]:{...official,finish:'3-1-4'}}}).hit,false);
assert.equal(v2.officialOutcome(r,{...source,official_results:{[key]:{...official,verified:false}}}),null);
assert.equal(v2.officialOutcome(r,{...source,official_results:{[key]:{...official,snapshot_sha256:'b'.repeat(64)}}}),null);
assert.equal(v2.officialOutcome(r,{...source,official_results:{[key]:{...official,refunded_boats:[5]}}}),null);
assert.equal(v2.officialOutcome(r,{...source,settlement_alerts:{[key]:{status:'conflict'}}}),null);
assert.equal(v2.officialOutcome(r,{...source,official_results:{[key]:{...official,source:'user_input'}}}),null);


// Verified official dividends, with exact yen accounting for frozen virtual stakes.
assert.deepEqual(v2.virtualSettlement(r,source),{stakeYen:50000,payoutYen:165000,profitYen:115000,officialPayoutPer100:550});
assert.deepEqual(v2.virtualSettlement(r,{...source,official_results:{[key]:{...official,finish:'3-1-4'}}}),
  {stakeYen:50000,payoutYen:0,profitYen:-50000,officialPayoutPer100:550});
assert.deepEqual(v2.virtualSettlement({...r,bets:[...r.bets,{combination:'1-3-4',virtual_yen:1000}]},source),
  {stakeYen:51000,payoutYen:170500,profitYen:119500,officialPayoutPer100:550});
assert.equal(v2.virtualSettlement({...r,bets:[{combination:'1-3-4',virtual_yen:105}]},source),null);
assert.equal(v2.virtualSettlement({...r,bets:[{combination:'1-3-4',virtual_yen:-100}]},source),null);
assert.equal(v2.virtualSettlement({...r,bets:[{combination:'1-3-4',virtual_yen:0}]},source),null);
assert.equal(v2.virtualSettlement({...r,bets:[{combination:'1-3-4',virtual_yen:100},{combination:'invalid',virtual_yen:100}]},source),null);
assert.equal(v2.virtualSettlement(r,{...source,official_results:{[key]:{...official,refunded_boats:[5]}}}),null);
assert.equal(v2.virtualSettlement(r,{...source,settlement_alerts:{[key]:{status:'conflict'}}}),null);
assert.equal(v2.virtualSettlement(r,{...source,official_results:{[key]:{...official,verified:false}}}),null);
assert.equal(v2.virtualSettlement({...r,bets:[{combination:'1-3-4',virtual_yen:9007199254740900}]},source),null);


const dailyAudit={
 event_date:'2026-11-22',
 source:'verified BOATRACE official payouts + immutable pre-cutoff predictions',
 by_ticket_status:{
  formal:{verified_races:2,hits:1,virtual_stake_yen:100000,virtual_payout_yen:125000,virtual_profit_yen:25000,return_rate:9},
  provisional:{verified_races:1,hits:0,virtual_stake_yen:50000,virtual_payout_yen:0,virtual_profit_yen:-50000}
 }
};
assert.equal(v2.dailyMetrics(dailyAudit,'2026-11-22').return_rate,1.25,'ROI is recalculated from audited yen');
assert.equal(v2.dailyMetrics(dailyAudit,'2026-11-22').virtual_profit_yen,25000);
assert.equal(v2.dailyMetrics(dailyAudit,'2026-11-22','provisional').virtual_profit_yen,-50000);
assert.equal(v2.dailyMetrics(dailyAudit,'2026-11-21'),null,'other days must never appear as today');
assert.equal(v2.dailyMetrics({...dailyAudit,source:'unverified'},'2026-11-22'),null);
assert.equal(v2.dailyMetrics({...dailyAudit,by_ticket_status:{formal:{...dailyAudit.by_ticket_status.formal,virtual_profit_yen:0}}},'2026-11-22'),null,'inconsistent profit is withheld');
assert.equal(v2.dailyMetrics({...dailyAudit,by_ticket_status:{formal:{...dailyAudit.by_ticket_status.formal,virtual_payout_yen:null}}},'2026-11-22'),null,'missing payout is not zero');

assert.match(html,/<meta name="color-scheme" content="light">/);
assert.match(html,/name="apple-mobile-web-app-status-bar-style" content="black-translucent"/);
assert.match(html,/studio-v2\.css/);
assert.match(html,/studio-v2\.js/);
assert.match(html,/src="\.\/ticket-policy\.js"/);
assert.doesNotMatch(html,/src="\.\/app\.js"/);
assert.doesNotMatch(html,/premium-ui\.css|high-contrast-safe\.css|midnight-racing\.css/);
assert.match(html,/id="race-dialog"/);
assert.match(html,/data-tab="companion"/);
assert.match(html,/data-tab="forecasts"/);
assert.match(html,/data-tab="results"/);
assert.match(html,/data-tab="research"/);
assert.match(css,/\.v2-bottom-nav/);
assert.match(css,/\.v2-settlement-main strong/);
assert.match(js,/metric\('本日の仮想払戻'/);
assert.match(js,/公式3連単配当（100円あたり）/);
assert.match(js,/virtualSettlement\(r,state\.data\)/);
assert.match(css,/@media\(max-width:760px\)/);
assert.match(css,/@media\(prefers-reduced-motion:reduce\)/);
assert.match(html,/class="v2-skip" href="#content"/);
assert.match(css,/\.v2-race-deadline strong\{font-size:25px/);
assert.match(css,/\.v2-bottom-nav button small\{font-size:13px/);
assert.match(css,/\.v2-filter-label select,\.v2-search\{min-height:44px;font-size:16px/);
assert.match(js,/v2-race-deadline/);
assert.match(js,/function dailyLearning\(\)/);
assert.match(js,/dailyLearning\(\)\+/);
assert.match(css,/\.v2-learning\{/);
assert.match(js,/head_focus_learning/);
assert.match(js,/研究・未採用/);
assert.match(js,/function venueWeatherLearning\(\)/);
assert.match(js,/function onsiteWeatherCaptureStatus\(\)/);
assert.match(js,/function previewFeatureCoverage\(\)/);
assert.match(js,/previewFeatureCoverage\(\)\+/);
assert.match(js,/exhibition-preview-evidence\/latest\.json/);
assert.match(js,/重量調整/);
assert.match(html,/studio-v2\.css\?v=20270101-assessment/);
assert.match(js,/fetch\('\.\/data\/weather-research\/latest\.json'/);
assert.match(js,/onsiteWeatherCaptureStatus\(\)\+/);
assert.match(html,/studio-v2\.js\?v=20270101-assessment/);
assert.doesNotMatch(html,/cumulative-settlement\.js|cumulative-settlement\.css/);
assert.doesNotMatch(js,/BoatCumulative|cumulativeResults|refreshCumulative/);
assert.match(js,/function refreshTodayResults\(force=false\)/);
assert.match(js,/data-action="refresh-todays-results"/);
assert.match(js,/dailyMetrics\(a,jstDay\(\),'provisional'\)/);
assert.match(js,/audit-latest\.json\?daily=/);
assert.doesNotMatch(js,/data\/live\/settlement\//);
assert.match(js,/venueWeatherLearning\(\)\+/);
assert.match(js,/id="weather-venue-filter"/);
assert.match(js,/state.weatherVenue=e.target.value;render\(\)/);
assert.match(js,/venue_weather_learning/);
assert.match(js,/site_wave_time_verified/);
assert.match(css,/\.v2-weather-study\{/);
assert.match(css,/\.v2-weather-select select\{min-height:44px/);
assert.match(html,/studio-v2\.css\?v=20270101-assessment/);

assert.match(js,/phase==='shadow'\?'shadow':'pending'/);

assert.ok(js.includes('recent.slice(0,6).map(raceCard)'));
assert.ok(js.includes('recentShown.map(raceCard)'));
assert.ok(js.includes('visibleAroundCutoff(r,state.data.event_date,nowMs())'));
assert.match(js,/締切後10分｜保存済み予想/);
assert.match(js,/新規投票不可/);
assert.ok(css.includes('.v2-race.is-closed-recent{opacity:1'));
assert.ok(css.includes('.v2-recent-note'));
const homeSource=js.slice(js.indexOf('function home(){'),js.indexOf('function filterRaces(){'));
assert.ok(homeSource.indexOf('v2-section-heading')<homeSource.indexOf('v2-metrics'),'homepage displays near-term races before metrics');
assert.match(css,/--ink:#142a3e/);
assert.match(css,/--white:#fff/);
assert.match(js,/cache:'no-store'/);
assert.match(html,/canonical-exhibition-feed\.js\?v=20261116-canonical-v1/);
assert.ok(html.indexOf('canonical-exhibition-feed.js')<html.indexOf('studio-v2.js'),'canonical helper loads first');
assert.match(js,/const client=root\.BoatCanonicalExhibitionFeed;/);
assert.match(js,/client\.check\(\{current:state\.data\}\)/);
assert.match(js,/setInterval\(\(\)=>\{if\(!document\.hidden\)void pollCanonicalForecast\(\)\},60000\)/);
assert.match(js,/if\(!rollback\)\{state\.data=data;state\.source='Pages';\}/);
assert.match(js,/if\(state\.data\)void pollCanonicalForecast\(\)/);

assert.match(js,/setInterval\(\(\)=>\{if\(!document\.hidden&&!state\.loading\)void load\(\)\},300000\)/);
assert.match(js,/document\.addEventListener\('visibilitychange'/);
assert.match(js,/showModal\(\)/);
assert.doesNotMatch(js,/fetch\([^)]*boatrace\.jp/);
assert.doesNotMatch(js,/localStorage\.setItem|fetch\([^)]*method:'POST'/);

// Contrast ratios are for NORMAL TEXT, not oversized decorative typography.
function lum(hex){
 const rgb=hex.replace('#','');
 const values=[0,2,4].map(i=>parseInt(rgb.slice(i,i+2),16)/255)
  .map(x=>x<=.04045?x/12.92:((x+.055)/1.055)**2.4);
 return values[0]*.2126+values[1]*.7152+values[2]*.0722;
}
const ratio=(a,b)=>{const l=[lum(a),lum(b)].sort((x,y)=>y-x);return (l[0]+.05)/(l[1]+.05)};
for(const [label,fg,bg] of [
  ['ink on canvas','#142a3e','#f3f6fa'],
  ['body ink on white','#142a3e','#ffffff'],
  ['muted text on white','#506b7d','#ffffff'],
  ['confirmed chip','#075d49','#dcf6e8'],
  ['provisional chip','#7e4f0d','#fff0d0'],
  ['active tab','#ffffff','#0b6a64'],
  ['brand on navy','#ffffff','#101f34'],
  ['action button','#ffffff','#0b6871'],
]){
 assert.ok(ratio(fg,bg)>=4.5,label+' contrast below AA: '+ratio(fg,bg).toFixed(2));
}
console.log('BOAT LAB 2.0 preview: read-only model boundaries, official only, WCAG text contrast PASS');

test('companion feed only shows the newest verified pre-cutoff record per race',()=>{
 const archive=require('../data/companion/2026-12-22.json');
 const f={...archive,forecasts:archive.forecasts.slice(0,2)},r=f.forecasts[0];
 const rows=(...forecasts)=>v2.companionRows({...f,forecasts},f.event_date);
 assert.equal(rows(...f.forecasts).length,2);
 assert.deepEqual(v2.companionRows(f,'2026-12-21'),[]);
 assert.equal(rows(r,{...r,frozen_at:'2026-12-22T07:55:00+09:00',scenario:'updated'})[0].scenario,'updated');
 for(const x of [{...r,frozen_at:'2026-12-22T08:35:00+09:00'},{...r,source:'https://example.com'},{...r,phase:'exhibition'},{...r,bets:[r.bets[0],r.bets[0]]}])assert.deepEqual(rows(x),[]);
 assert.equal(rows({...r,phase:'skip',bets:[]}).length,1);
});

test('Race Studio is the default and keeps the archive separate',()=>{
 assert.match(html,/data-tab="companion"/);
 assert.match(js,/class="v2-water-hero"/);
 assert.match(js,/次の締切/);
 assert.match(js,/研究データは bsystem/);
});

test('companion evidence explains saved observations without rewriting forecasts',()=>{
 const row={model_version:'companion-independent-research-v1.2',phase:'exhibition',
  frozen_at:'2026-12-24T18:54:34+09:00',
  scenario:'展示確認・独立研究／選手コメント6艇／平均ST欠損（5艇・暫定評価）',
  missing_average_st_lanes:[5],
  bets:[{combination:'1-3-4'},{combination:'4-1-3'}],
  head_scenario_coverage:{top_head:1,alternative_head:4,added:['4-1-3']},
  exhibition:{boats:[{lane:1,course:1,st:.19,time:6.82},{lane:4,course:4,st:.14,time:6.89}]},
  comment_features:[{lane:4,turn:1,exit:0,stretch:0,source:'https://nikkansports.raceyosou.jp/boatrace/wakamatsu/sp/20261224/4',observed_at:'2026-12-24T18:54:33+09:00'}]};
 const original=JSON.stringify(row),e=v2.companionEvidence(row);
 assert.equal(e.version,'v1.2');
 assert.equal(e.quality,'平均ST欠損：⑤号艇（1艇・暫定評価）');
 assert.equal(e.scenario,'展示確認・独立研究／選手コメント6艇');
 assert.match(e.lead,/①号艇：1コース／展示ST 0.19／展示 6.82秒/);
 assert.match(e.other,/④号艇.*コメント分類：操縦・ターン＋/);
 assert.equal(JSON.stringify(row),original);
 const future={...row,comment_features:row.comment_features.map(c=>({...c,observed_at:'2026-12-24T18:55:00+09:00'}))};
 assert.doesNotMatch(v2.companionEvidence(future).other,/コメント分類/);
 const noAlt={...row,bets:[row.bets[0]]};
 assert.equal(v2.companionEvidence(noAlt).other,'');
 const old={phase:'provisional',scenario:'暫定',bets:[{combination:'1-2-3'}]};
 assert.deepEqual(v2.companionEvidence(old),{version:'版未確認',quality:'',scenario:'暫定',lead:'',other:''});
});

test('independent settlement reconciles the published paired archive, not the formal audit',()=>{
 const report=require('../data/companion-results/2026-12-25.json');
 const summary=v2.companionSettlement(report,'2026-12-25');
 assert.equal(summary.rows.length,152);assert.equal(summary.stake,7600000);
 assert.equal(summary.independent,7401680);assert.equal(summary.independentHits,84);
 assert.equal(summary.legacy,4646800);assert.equal(summary.legacyHits,62);
 assert.equal(summary.generated,168);assert.equal(summary.excluded,16);
 assert.equal(v2.companionSettlement(report,'2026-12-26'),null);
 const tampered=JSON.parse(JSON.stringify(report));tampered.rows[0].independent_payout_yen++;
 assert.equal(v2.companionSettlement(tampered,'2026-12-25'),null);
 const late=JSON.parse(JSON.stringify(report));late.rows[0].readback_at='2026-12-26T00:00:00Z';
 assert.equal(v2.companionSettlement(late,'2026-12-25'),null);
 assert.match(html,/独立版成績/);assert.match(js,/data\/companion-results\//);
});

test('companion assessment labels evidence without gating valid predictions or implying probability',()=>{
 const bets=[{combination:'1-2-3',virtual_yen:25000},{combination:'4-1-3',virtual_yen:25000}];
 const r={phase:'exhibition',bets,missing_average_st_lanes:[2],venue_evidence_used:false,
  exhibition:{boats:[1,2,3,4,5,6].map(lane=>({lane}))},frozen_at:'2027-01-01T10:00:00+09:00',
  comment_features:[{lane:1,source:'https://nikkansports.raceyosou.jp/boatrace/example',observed_at:'2027-01-01T10:01:00+09:00'}]};
 const before=JSON.stringify(r),a=v2.companionAssessment(r);
 assert.equal(a.label,'判定未校正');assert.equal(a.input,'展示6艇確認');assert.equal(a.st,'平均ST欠損 1艇');
 assert.equal(a.venue,'場別補正：未使用');assert.equal(a.comments,'0艇');assert.deepEqual(a.heads,[1,4]);
 assert.equal(JSON.stringify(r),before);assert.match(a.limitation,/的中確率・購入推奨を意味しません/);
 const provisional=v2.companionAssessment({...r,phase:'provisional'});assert.equal(provisional.input,'展示未反映');assert.deepEqual(provisional.heads,[1,4]);
 assert.equal(v2.companionAssessment({phase:'skip',bets:[]}).label,'研究見送り');
 assert.match(js,/本日事前保存/);assert.match(js,/aria-label="独立研究判定"/);
 assert.match(js,/rows=saved.filter\(r=>visibleAroundCutoff/);
});
