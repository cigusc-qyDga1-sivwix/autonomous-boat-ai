from copy import deepcopy
from datetime import datetime

import pytest
from scripts.formal_head_options import ALL, apply

AT = datetime.fromisoformat("2026-12-04T09:30:00+09:00")
CUTOFF = datetime.fromisoformat("2026-12-04T10:00:00+09:00")

def sample(masses=(.46,.33,.06,.06,.05,.04)):
    scores = [{"combination": c, "relative_score": masses[int(c[0])-1]/20}
              for c in sorted(ALL)]
    racers = [{"lane": i, "course": i, "exhibition_time": 6.8, "exhibition_st": .16,
              "average_start_timing": .17} for i in range(1, 7)]
    racers[1]["exhibition_time"] = 6.75
    return {"phase": "exhibition", "classification": "WATCH", "venue": "徳山",
            "model_version": "four-factor-v2.7-normal-exhibition-conditional-untrained",
            "exhibition_input_check": {"verified_before_freeze": True, "six_boats_matched": 6},
            "frozen_at_utc": AT.isoformat(), "racers": racers,
            "interaction_primary": {"ranked_outcomes": scores},
            "bets": [{"combination": a, "virtual_yen": 10000} for a in
                     ["1-2-3", "1-2-4", "1-2-5", "1-2-6", "1-3-2"]]}

def test_keeps_control_and_budget_adds_only_branch_eligible_seconds():
    s = sample()
    old = deepcopy(s["bets"])
    apply(s, CUTOFF, AT)
    assert s["point_count"] == 6
    assert s["formal_head_options"]["control_bets"] == old
    assert s["bets"][-1]["combination"].startswith("2-1-")
    assert {b["combination"] for b in old} <= {b["combination"] for b in s["bets"]}
    assert sum(b["virtual_yen"] for b in s["bets"]) == 50000
    assert s["interaction_primary"]["ticket_role_counts"]["2"]["first"] == 1
    prev = deepcopy(s)
    apply(s, CUTOFF, AT)
    assert s == prev

@pytest.mark.parametrize("case", ["clear_favorite","late","missing_proof","negative_st",
    "other_model","past_race","weak_alternative","already_present","result_leak"])
def test_no_inappropriate_expansion(case):
    s = sample((.65,.2,.05,.04,.03,.03)) if case == "clear_favorite" else sample()
    when = CUTOFF if case == "late" else AT
    if case == "missing_proof": s.pop("exhibition_input_check")
    if case == "negative_st": s["racers"][2]["exhibition_st"] = -.03
    if case == "other_model": s["model_version"] = "learned_formal"
    if case == "past_race": s["frozen_at_utc"] = "2026-12-03T09:30:00+09:00"
    if case == "weak_alternative": s["racers"][1]["exhibition_time"] = 6.79
    if case == "already_present": s["bets"][-1]["combination"] = "2-1-5"
    if case == "result_leak": s["racers"][1]["actual_finish"] = "2-1-5"
    old = deepcopy(s)
    apply(s, CUTOFF, when)
    assert s == old

def test_outer_attack_must_have_immediate_receiver_and_inside_beaten():
    s = sample((.45,.08,.07,.3,.05,.05))
    # Don't accidentally admit course 2.
    s["racers"][1]["exhibition_time"] = 6.8
    s["racers"][3].update(exhibition_time=6.75, exhibition_st=.12, average_start_timing=.15)
    apply(s, CUTOFF, AT)
    assert s["formal_head_options"]["added"][0]["path"] == "outer_attack"
    assert s["bets"][-1]["combination"].startswith(("4-1-", "4-5-"))
    s2 = sample((.45,.08,.07,.3,.05,.05))
    s2["racers"][3].update(exhibition_time=6.75, exhibition_st=.12, average_start_timing=.15)
    s2["racers"][2]["exhibition_st"] = .09
    apply(s2, CUTOFF, AT)
    assert "formal_head_options" not in s2

def test_linked_build_after_source_validation_and_immutability(monkeypatch):
    from scripts import autonomous_daily as m
    from test_autonomous_daily import data, race
    monkeypatch.setattr(m, "ACTIVE_LEARNED_MODEL", None)
    real_predict = m.prediction
    sample_snapshot = sample()
    fixture = race(cutoff="2026-12-04 10:00:00", show_preview=True)
    for b in sample_snapshot["racers"]:
        i = str(b["lane"])
        fixture["racers"][i]["average_start_timing"] = b["average_start_timing"]
        fixture["preview"]["racers"][i].update(start_timing=b["exhibition_st"],exhibition_time=b["exhibition_time"])
    def predict(*a, **kw):
        result = real_predict(*a, **kw)
        if result["phase"] == "exhibition":
            result["bets"] = deepcopy(sample_snapshot["bets"])
            result["interaction_primary"]["ranked_outcomes"] = sample_snapshot["interaction_primary"]["ranked_outcomes"]
        return result
    monkeypatch.setattr(m, "prediction", predict)
    ledger, ui, _ = m.build(None, data(fixture), AT, "fixture")
    v = ledger["race_records"]["18-1"]["versions"]
    assert len(v) >= 2
    assert "formal_head_options" not in v[0]
    assert v[-1]["formal_head_options"]["new_points"] == 6
    assert v[-1]["sha256"] == m.stable_hash({k:x for k,x in v[-1].items() if k!="sha256"})
    assert ui["forecast_races"][0]["formal_head_options"]["new_points"] == 6
    pre = deepcopy(v)
    ledger2, _, _ = m.build(ledger, data(fixture), CUTOFF, "fixture")
    assert ledger2["race_records"]["18-1"]["versions"] == pre
