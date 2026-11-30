"""Real ordinary-source fallback, safe timing, and independent head controls."""
import unittest
from copy import deepcopy
from itertools import permutations

from scripts.conditional_exhibition_v27 import rescore, status_report, MODEL

FROZEN = '2026-11-30T23:15:00+00:00'
CUTOFF = '2026-12-01T08:35:00+09:00'


def source():
    scores = [{'combination': '-'.join(p), 'relative_score': 1/120}
              for p in permutations('123456', 3)]
    boats = [{'lane': c, 'course': c, 'average_start_timing': .19,
              'exhibition_st': .16, 'exhibition_time': 6.85} for c in range(1, 7)]
    boats[3].update(average_start_timing=.15, exhibition_st=.10, exhibition_time=6.80)
    boats[4].update(average_start_timing=.17, exhibition_st=.12, exhibition_time=6.81)
    return scores, boats


def run(scores, boats, frozen=FROZEN):
    return rescore(scores, boats, frozen_at_utc=frozen, cutoff_at_utc=CUTOFF)


def live_interaction_function():
    # Exercise the actual production function without loading unrelated
    # network collectors or a local model file just to test ticket selection.
    import ast
    import hashlib
    import json
    import math
    from datetime import datetime
    from pathlib import Path
    from scripts.conditional_one_mark_v26 import rescore as old_rescore
    from scripts.interaction_scenarios import evaluate
    from scripts.adaptive_main_points import allocate_dynamic, stake_dynamic
    from scripts.justified_main_points import justified_selection, justified_stakes
    from scripts.conditional_second_primary import diversify
    from scripts.racer_course_tactics import profile
    tree = ast.parse(Path('scripts/autonomous_daily.py').read_text())
    definitions = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                   and n.name in ('interaction_primary', 'number', 'stable_hash')]
    module = ast.Module(body=[ast.ImportFrom(module='__future__',
                        names=[ast.alias(name='annotations')], level=0)] + definitions,
                        type_ignores=[])
    namespace = {'datetime': datetime, 'math': math, 'json': json, 'hashlib': hashlib,
                 'permutations': permutations, 'VIRTUAL_BUDGET_YEN': 50000,
                 'evaluate_interactions': evaluate, 'allocate_dynamic': allocate_dynamic,
                 'stake_dynamic': stake_dynamic, 'justified_selection': justified_selection,
                 'justified_stakes': justified_stakes, 'diversify_second_pair': diversify,
                 'validate_tactics_profile': profile,
                 'rescore_conditional_v26': old_rescore, 'rescore_conditional_v27': rescore}
    exec(compile(ast.fix_missing_locations(module), 'autonomous_daily.py', 'exec'), namespace)
    return namespace['interaction_primary']


class ConditionalExhibitionV27Tests(unittest.TestCase):
    def test_production_selection_changes_bets_and_matches_old_point_budget(self):
        from datetime import datetime
        scores, boats = source()
        for boat in boats:
            boat['relative_weight'] = 1.
        previous = {'model_version':'control', 'bets':[
            {'combination':row['combination'], 'virtual_yen':10000} for row in scores[:5]]}
        original = deepcopy((scores, boats, previous))
        choose = live_interaction_function()
        kwargs = dict(adaptive_points=True, justified_points=True, exhibition_verified=True,
                      entry_aware=True, linked_ranked=scores, conditional_second_main=True,
                      formal_conditional_v26=True)
        control, _ = choose(previous, boats, FROZEN, datetime.fromisoformat(CUTOFF), **kwargs)
        new, meta = choose(previous, boats, FROZEN, datetime.fromisoformat(CUTOFF),
                           formal_conditional_v27=True, **kwargs)
        self.assertEqual(len(new), len(control))
        self.assertEqual(sum(x['virtual_yen'] for x in new), 50000)
        self.assertNotEqual(new, control)
        self.assertEqual(set(meta['point_policy']['ticket_reasons']), {x['combination'] for x in new})
        self.assertEqual(meta['formal_conditional_v26']['status'], 'APPLIED_UNCALIBRATED')
        self.assertEqual((scores, boats, previous), original)

    def test_ordinary_only_actually_changes_pairs_and_supported_head(self):
        scores, boats = source()
        original = deepcopy((scores, boats))
        output, meta = run(scores, boats)
        self.assertEqual(meta['status'], 'APPLIED_UNCALIBRATED')
        self.assertEqual(meta['evidence_mode'], 'normal_st_time_only')
        self.assertTrue(meta['ordinary_six_boats_complete'])
        self.assertTrue(meta['head_adjustments'])
        self.assertFalse(meta['head_marginals_preserved'])
        new = {r['combination']: r['relative_score'] for r in output}
        self.assertGreater(new['4-5-1'], 1/120)
        self.assertGreater(sum(v for k,v in new.items() if k.startswith('4-')), 1/6)
        self.assertAlmostEqual(sum(new.values()), 1.)
        self.assertEqual((scores, boats), original)

    def test_neutral_source_has_no_blanket_inside_penalty(self):
        scores, boats = source()
        for boat in boats:
            boat.update(average_start_timing=.19, exhibition_st=.16, exhibition_time=6.85)
        output, meta = run(scores, boats)
        self.assertEqual(output, scores)
        self.assertEqual(meta['adjusted_outcome_count'], 0)
        self.assertFalse(meta['head_adjustments'])

    def test_receiver_advantage_does_not_alone_change_head_mass(self):
        scores, boats = source()
        boats[0].update(average_start_timing=.14, exhibition_st=.08, exhibition_time=6.78)
        output, meta = run(scores, boats)
        self.assertTrue(meta['conditional_evidence'])
        self.assertTrue(meta['head_marginals_preserved'])
        self.assertFalse(meta['head_adjustments'])
        for lane in '123456':
            self.assertAlmostEqual(sum(r['relative_score'] for r in output if r['combination'].startswith(lane+'-')), 1/6)

    def test_missing_f_and_imputed_source_fail_closed(self):
        scores, boats = source()
        for key,value in [('exhibition_time', None), ('exhibition_st', -.01),
                          ('average_start_timing_imputed', True)]:
            bad = deepcopy(boats)
            bad[3][key] = value
            output, meta = run(scores, bad)
            self.assertEqual(output, scores)
            self.assertEqual(meta['status'], 'NO_COMPLETE_NORMAL_EXHIBITION_EVIDENCE')

    def test_rejects_result_duplicate_course_and_late_sources(self):
        scores, boats = source()
        for key,value in [('actual_finish', 1), ('course', 1)]:
            bad = deepcopy(boats)
            bad[3][key] = value
            with self.assertRaises(ValueError):
                run(scores, bad)
        with self.assertRaises(ValueError):
            run(scores, boats, '2026-11-30T23:34:00+00:00')

    def test_before_activation_never_backfills_new_model(self):
        scores, boats = source()
        output, meta = run(scores, boats, '2026-11-30T23:05:00+00:00')
        self.assertEqual(output, scores)
        self.assertEqual(meta['status'], 'BEFORE_ACTIVATION')

    def test_available_slow_turn_can_veto_fast_ordinary_head_signal(self):
        scores, boats = source()
        for boat in boats:
            boat['original_exhibition'] = {'turn_time': 5.60}
        boats[3]['original_exhibition']['turn_time'] = 5.90
        # Also test a partial original set: missing other boats must not erase
        # the observed turn disadvantage of this particular attacker.
        for partial in (False, True):
            sample = deepcopy(boats)
            if partial:
                sample[5].pop('original_exhibition')
            output, meta = run(scores, sample)
            self.assertFalse(any(x['lane'] == 4 for x in meta['head_adjustments']))
            self.assertEqual(len(meta['implementation_sha256']), 64)

    def test_detailed_evidence_is_used_without_ordinary_double_count(self):
        scores, boats = source()
        for boat in boats:
            boat['original_exhibition'] = {'turn_time': 5.70}
        boats[3]['original_exhibition']['turn_time'] = 5.61
        output, meta = run(scores, boats)
        self.assertEqual(meta['evidence_mode'], 'detailed_turn_plus_normal')
        self.assertEqual(meta['status'], 'APPLIED_UNCALIBRATED')
        self.assertEqual(len(output), 120)

    def test_swapped_entry_uses_actual_courses_and_no_six_course_follower(self):
        scores, boats = source()
        boats[3]['lane'], boats[5]['lane'] = 6, 4
        output, meta = run(scores, boats)
        self.assertEqual(meta['conditional_evidence'][0]['attacking_lane'], 6)
        self.assertEqual(meta['head_adjustments'][0]['lane'], 6)
        new = {r['combination']:r['relative_score'] for r in output}
        self.assertGreater(new['6-5-1'], 1/120)

    def test_live_report_distinguishes_version_from_actual_change(self):
        report = status_report([{'model_version': MODEL, 'venue': '鳴門', 'race': 1,
                                 'frozen_at_utc': FROZEN, 'sha256': 'abc',
                                 'formal_conditional_v27': {'status':'APPLIED_UNCALIBRATED',
                                    'evidence_mode':'normal_st_time_only',
                                    'head_adjustments':[{'lane':4}], 'ordinary_six_boats_complete':True,
                                    'actual_ticket_or_allocation_changed':False, 'same_point_count':True,
                                    'control_model':'v2.6'}}], '2026-12-01')
        self.assertEqual(report['forecasts'], 1)
        self.assertEqual(report['actual_changed_races'], 0)
        self.assertEqual(report['matched_point_controls'], 1)


if __name__ == '__main__':
    unittest.main()
