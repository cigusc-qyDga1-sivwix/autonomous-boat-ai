"""Forward-only ordinary-exhibition fallback and bounded head/pair revision.

No fabricated turn times, outcomes, odds, or automatic BUY promotion. Ordinary
ST/time signals are uncalibrated hypotheses; detailed v2.6 remains the first
choice when its complete evidence is available. Every run records its mode.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
from math import isfinite
from pathlib import Path

try:
    from .conditional_one_mark_v26 import rescore as legacy_rescore
except ImportError:
    from conditional_one_mark_v26 import rescore as legacy_rescore

VERSION = 'conditional-exhibition-v2.7-forward-untrained'
MODEL = 'four-factor-v2.7-normal-exhibition-conditional-untrained'
ACTIVATION_UTC = datetime.fromisoformat('2026-11-30T23:10:00+00:00')


def _number(value, low, high):
    return float(value) if type(value) in (float, int) and isfinite(value) and low <= value <= high else None


def rescore(ranked, racers, *, frozen_at_utc, cutoff_at_utc):
    # Legacy validation rejects malformed rankings, duplicate entry, late
    # snapshots, and outcome-derived fields before any ordinary fallback.
    detailed, previous = legacy_rescore(
        ranked, racers, frozen_at_utc=frozen_at_utc, cutoff_at_utc=cutoff_at_utc)
    frozen = datetime.fromisoformat(frozen_at_utc.replace('Z', '+00:00'))
    audit = {
        'version': VERSION, 'model_role': 'formal_primary', 'calibrated': False,
        'implementation_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'generated_pre_cutoff': True, 'result_data_used': False, 'odds_used': False,
        'frozen_at_utc': frozen_at_utc, 'no_additional_stake': True,
        'status': 'BEFORE_ACTIVATION', 'evidence_mode': 'unavailable',
        'ordinary_six_boats_complete': False, 'head_marginals_preserved': True,
        'head_adjustments': [], 'conditional_evidence': [],
        'adjusted_outcome_count': 0, 'detailed_v26_status': previous['status'],
    }
    if frozen.astimezone(timezone.utc) < ACTIVATION_UTC:
        return [dict(x) for x in ranked], audit
    by_course = {}
    for boat in racers:
        avg = None if boat.get('average_start_timing_imputed') else _number(boat.get('average_start_timing'), .01, .40)
        # A displayed F is retained as source data, never scored as fast ST.
        st = _number(boat.get('exhibition_st'), 0, .45)
        exhibit = _number(boat.get('exhibition_time'), 5, 10)
        if None in (avg, st, exhibit):
            audit.update(status='NO_COMPLETE_NORMAL_EXHIBITION_EVIDENCE')
            return [dict(x) for x in ranked], audit
        by_course[boat['course']] = {'lane': boat['lane'], 'avg': avg, 'st': st, 'time': exhibit}
    audit['ordinary_six_boats_complete'] = True
    full_detail = previous['status'] != 'NO_COMPLETE_PRE_CUTOFF_SIX_BOAT_EVIDENCE'
    audit['evidence_mode'] = 'detailed_turn_plus_normal' if full_detail else 'normal_st_time_only'
    # Never run a second ordinary pair multiplier on top of detailed v2.6.
    base = detailed if full_detail else [dict(x) for x in ranked]
    inside = by_course[1]
    qualified, head_changes = {}, {}
    for course in range(2, 7):
        attacker = by_course[course]
        receiver = by_course[course - 1]
        # Available original turn measurements can contradict a fast straight
        # or displayed ST. Do not discard that evidence merely because some
        # other boat lacks the full detailed six-boat set.
        original_attacker = next(b for b in racers if b['course'] == course)
        original_receiver = next(b for b in racers if b['course'] == course - 1)
        original_inside = next(b for b in racers if b['course'] == 1)
        turn_attacker = _number((original_attacker.get('original_exhibition') or {}).get('turn_time'), 4, 15)
        turn_receiver = _number((original_receiver.get('original_exhibition') or {}).get('turn_time'), 4, 15)
        turn_inside = _number((original_inside.get('original_exhibition') or {}).get('turn_time'), 4, 15)
        if turn_attacker is not None and turn_receiver is not None and turn_attacker > turn_receiver + .05:
            continue
        avg_edge = receiver['avg'] - attacker['avg']
        st_edge = receiver['st'] - attacker['st']
        time_edge = receiver['time'] - attacker['time']
        if avg_edge >= .015 - 1e-9 and st_edge >= .025 - 1e-9 and time_edge >= .025 - 1e-9:
            qualified[course] = True
            audit['conditional_evidence'].append({
                'attacking_course': course, 'attacking_lane': attacker['lane'],
                'receiver_course': course - 1, 'receiver_lane': receiver['lane'],
                'average_st_edge_sec': round(avg_edge, 4),
                'exhibition_st_edge_sec': round(st_edge, 4),
                'exhibition_time_edge_sec': round(time_edge, 4),
                'turn_time_used': full_detail,
            })
            # A receiver advantage alone does not justify predicting an
            # outside winner: require corroboration versus actual course 1.
            if (not (turn_attacker is not None and turn_inside is not None and turn_attacker > turn_inside + .05)
                    and inside['avg'] - attacker['avg'] >= .015 - 1e-9
                    and inside['st'] - attacker['st'] >= .025 - 1e-9
                    and inside['time'] - attacker['time'] >= .025 - 1e-9):
                head_changes[course] = 1.08
                audit['head_adjustments'].append({
                    'course': course, 'lane': attacker['lane'], 'multiplier': 1.08,
                    'reason': 'normal_exhibition_advantage_vs_receiver_and_course1',
                })
    lane_courses = {boat['lane']: course for course, boat in by_course.items()}
    scores, conditional_factors = {}, {}
    for row in base:
        combo = row['combination']
        head, second, third = (lane_courses[int(x)] for x in combo.split('-'))
        factor = 1.
        if not full_detail:
            if head == 1 and second >= 4 and second in qualified:
                factor *= 1.08
            if head >= 3 and head in qualified and second == head + 1:
                attacker, runner = by_course[head], by_course[second]
                if runner['avg'] <= attacker['avg'] + .035 and runner['time'] <= attacker['time'] + .07:
                    factor *= 1.12
                    if third == 1 and inside['time'] <= attacker['time'] + .10:
                        factor *= 1.03
            if head >= 2 and head in qualified and second == 1:
                if inside['time'] <= by_course[head]['time'] + .10:
                    factor *= 1.04
            if (head == 1 and second >= 4 and second in qualified
                    and third == second + 1 and third <= 6
                    and by_course[third]['time'] <= by_course[second]['time'] + .07):
                factor *= 1.04
        conditional_factors[combo] = min(1.15, factor)
        scores[combo] = row['relative_score'] * conditional_factors[combo]
    # Keep pair changes separate from first-place evidence. Conditional
    # reranking alone must not silently alter a head's total relative mass.
    for course in range(1, 7):
        lane = str(by_course[course]['lane'])
        combos = [r['combination'] for r in base if r['combination'].split('-')[0] == lane]
        before = sum(r['relative_score'] for r in base if r['combination'] in combos)
        after = sum(scores[k] for k in combos)
        for combo in combos:
            scores[combo] *= before / after * head_changes.get(course, 1.)
    total = sum(scores.values())
    scores = {key: value / total for key, value in scores.items()}
    old = {row['combination']: row['relative_score'] for row in ranked}
    changed = sum(abs(scores[k] - old[k]) > 1e-12 for k in scores)
    output = [{'combination': key, 'relative_score': scores[key]}
              for key in sorted(scores, key=lambda k: (-scores[k], k))]
    audit.update({
        'status': 'APPLIED_UNCALIBRATED' if changed else 'NO_SUPPORTED_NORMAL_OR_DETAILED_CHANGE',
        'head_marginals_preserved': not bool(head_changes),
        'adjusted_outcome_count': changed, 'max_normal_pair_multiplier': 1.15,
        'max_head_multiplier': 1.08, 'normal_signal_thresholds_unvalidated': True,
        'changed_top12': [r['combination'] for r in output[:12]] !=
                         [r['combination'] for r in sorted(ranked, key=lambda r: (-r['relative_score'], r['combination']))[:12]],
    })
    return output if changed else [dict(x) for x in ranked], audit


def status_report(forecasts, event_date):
    """Small source-time proof for operations; never calculate results/ROI."""
    from collections import Counter
    rows = []
    for row in forecasts:
        proof = row.get('formal_conditional_v27')
        if row.get('model_version') != MODEL or not isinstance(proof, dict):
            continue
        rows.append({
            'venue': row['venue'], 'race': row['race'], 'frozen_at_utc': row['frozen_at_utc'],
            'snapshot_sha256': row.get('sha256'), 'status': proof.get('status'),
            'implementation_sha256': proof.get('implementation_sha256'),
            'evidence_mode': proof.get('evidence_mode'),
            'ordinary_six_boats_complete': proof.get('ordinary_six_boats_complete'),
            'head_adjustment_count': len(proof.get('head_adjustments', [])),
            'actual_ticket_or_allocation_changed': proof.get('actual_ticket_or_allocation_changed'),
            'same_point_count': proof.get('same_point_count'),
            'control_model': proof.get('control_model'),
        })
    return {'schema': 'boatlab.conditional-v27-live-proof.v1', 'event_date': event_date,
            'model': MODEL, 'forecasts': len(rows),
            'status_counts': dict(Counter(r['status'] for r in rows)),
            'evidence_mode_counts': dict(Counter(r['evidence_mode'] for r in rows)),
            'actual_changed_races': sum(r['actual_ticket_or_allocation_changed'] is True for r in rows),
            'matched_point_controls': sum(r['same_point_count'] is True for r in rows),
            'no_result_or_payout_inputs': True, 'races': rows}
