"""Bounded formal ticket overlay: keep the control and add supported head paths."""
from datetime import datetime, timezone
from itertools import permutations
from math import isfinite

VERSION = "formal-head-options-v1"
START = datetime.fromisoformat("2026-12-03T15:00:00+00:00")
ALL = {"-".join(map(str, combo)) for combo in permutations(range(1, 7), 3)}
UNSAFE = {"result", "payout", "official_pay", "actual_finish", "odds", "kimarite"}

def numeric(value, low, high):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value) and low <= value <= high

def apply(snapshot, cutoff, completed_at):
    """Called only after six-boat source comparison and the normal append guard."""
    if (snapshot.get("venue") == "江戸川" or snapshot.get("phase") != "exhibition"
        or snapshot.get("classification") not in ("WATCH", "BUY")
        or snapshot.get("formal_head_options") or UNSAFE.intersection(snapshot)):
        return
    proof = snapshot.get("exhibition_input_check") or {}
    if proof.get("verified_before_freeze") is not True or proof.get("six_boats_matched") != 6:
        return
    frozen = datetime.fromisoformat(snapshot["frozen_at_utc"])
    if not START <= frozen.astimezone(timezone.utc) <= completed_at < cutoff:
        return
    linked = snapshot.get("interaction_primary") or {}
    if not str(snapshot.get("model_version", "")).startswith("four-factor-v2.7-"):
        return  # Never mix heuristic rows with a different formal scorer.
    boats = snapshot.get("racers") or []
    by_course = {b.get("course"): b for b in boats}
    if len(boats) != 6 or set(by_course) != set(range(1, 7)) or {b.get("lane") for b in boats} != set(range(1, 7)):
        return
    if any(UNSAFE.intersection(b) or b.get("average_start_timing_imputed")
           or not numeric(b.get("average_start_timing"), .01, .40)
           or not numeric(b.get("exhibition_st"), 0, .45)
           or not numeric(b.get("exhibition_time"), 5, 10) for b in boats):
        return
    ranked = linked.get("ranked_outcomes") or []
    points = snapshot.get("bets") or []
    if len(ranked) != 120 or not 1 <= len(points) < 24:
        return
    if any(UNSAFE.intersection(r) or not numeric(r.get("relative_score"), 1e-15, 1) for r in ranked):
        return
    combos = {r.get("combination"): r["relative_score"] for r in ranked}
    if set(combos) != ALL or abs(sum(combos.values()) - 1) > .0001:
        return
    if (any(x.get("combination") not in combos or type(x.get("virtual_yen")) != int
            or x["virtual_yen"] < 1000 or x["virtual_yen"] % 1000 for x in points)
        or sum(x["virtual_yen"] for x in points) != 50000
        or len({x["combination"] for x in points}) != len(points)):
        return
    masses = {h: sum(score for k, score in combos.items() if k.startswith(f"{h}-")) for h in range(1, 7)}
    ordered = sorted(masses, key=lambda h: (-masses[h], h))
    covered = {int(x["combination"][0]) for x in points}
    if masses[ordered[0]] > .60 or len(covered) >= 3:
        return
    inside = by_course[1]
    def gap(boat, other, key):
        return round(other[key] - boat[key], 4)
    changes = []
    for head in ordered[:3]:
        if head in covered or masses[head] < .5 * masses[ordered[0]]:
            continue
        course = next(c for c, boat in by_course.items() if boat["lane"] == head)
        b = by_course[course]
        seconds = {inside["lane"]}
        if course == 1:
            path = "inside_hold"
            contenders = [q for q in boats if q is not b]
            if not (b["exhibition_time"] <= min(q["exhibition_time"] for q in contenders) + .03
                    and b["average_start_timing"] <= min(q["average_start_timing"] for q in contenders) + .02
                    and b["exhibition_st"] <= min(q["exhibition_st"] for q in contenders) + .04):
                continue
            seconds = {q["lane"] for q in contenders if q["exhibition_time"] <= b["exhibition_time"] + .10}
        elif course == 2:
            path = "inside_gap_sashi"
            if not (gap(b, inside, "exhibition_time") >= .04
                    and gap(b, inside, "exhibition_st") >= -.02
                    and gap(b, inside, "average_start_timing") >= -.02):
                continue
        else:
            path = "outer_attack"
            if not all(gap(b, r, "exhibition_st") >= .025
                       and gap(b, r, "average_start_timing") >= .015
                       and gap(b, r, "exhibition_time") >= .025
                       for r in (inside, by_course[course - 1])):
                continue
            q = by_course.get(course + 1)
            if q and q["exhibition_time"] <= b["exhibition_time"] + .07 and q["average_start_timing"] <= b["average_start_timing"] + .035:
                seconds.add(q["lane"])
        eligible = [(score, combo) for combo, score in combos.items()
                    if combo.startswith(f"{head}-") and int(combo[2]) in seconds]
        if not eligible:
            continue
        score, combo = sorted(eligible, key=lambda x: (-x[0], x[1]))[0]
        weakest = min(combos[x["combination"]] for x in points)
        if score < .55 * weakest:
            continue
        changes.append({"lane": head, "course": course, "path": path, "combination": combo,
                        "relative_head_mass": round(masses[head], 6),
                        "exhibition_st_advantage_vs_inside": gap(b, inside, "exhibition_st"),
                        "average_st_advantage_vs_inside": gap(b, inside, "average_start_timing"),
                        "exhibition_time_advantage_vs_inside": gap(b, inside, "exhibition_time")})
        covered.add(head)
        if len(covered) >= 3 or len(points) + len(changes) >= 24:
            break
    if not changes:
        return
    expanded = [dict(x) for x in points]
    for change in changes:
        donor = max(expanded[:len(points)], key=lambda x: x["virtual_yen"])
        if donor["virtual_yen"] < 2000:
            return
        donor["virtual_yen"] -= 1000
        expanded.append({"combination": change["combination"], "virtual_yen": 1000})
    assert sum(x["virtual_yen"] for x in expanded) == 50000
    counts = {str(i): {"first": 0, "second": 0, "third": 0} for i in range(1, 7)}
    for x in expanded:
        for role, lane in zip(("first", "second", "third"), x["combination"].split("-")):
            counts[lane][role] += 1
    snapshot.update(bets=expanded, point_count=len(expanded),
        point_reason=snapshot.get("point_reason", "") + f"／別の勝ち筋で1着候補を追加（最終{len(expanded)}点）",
        interaction_primary={**linked, "ticket_role_counts": counts},
        formal_head_options={"version": VERSION, "calibrated": False, "result_data_used": False,
            "control_bets": points, "old_points": len(points), "new_points": len(expanded),
            "added": changes, "virtual_budget_yen": 50000})
