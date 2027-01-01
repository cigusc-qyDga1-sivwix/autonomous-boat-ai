"""Read-only historical diagnostic for BOAT LAB's independent settlements.

Input: already-settled, immutable companion-results files with publication proof.
This is a retrospective paper comparison, not a selection model, odds estimate,
betting recommendation or evidence of prospective profitability.
"""
import argparse
import json
import re
from collections import Counter
from datetime import date, datetime
from pathlib import Path

BUDGET = 50000
CAPS = (4, 5, 6, 8)
HEX64 = re.compile(r"[0-9a-f]{64}\Z")
HEX40 = re.compile(r"[0-9a-f]{40}\Z")


def stamp(value):
    t = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError("timezone required")
    return t


def combo(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[1-6]-[1-6]-[1-6]", value)) and len(set(value.split("-"))) == 3


def validated_rows(documents):
    rows, excluded, seen = [], Counter(), set()
    for doc in documents:
        if doc.get("schema") != "boatlab.companion-settlement.v1" or doc.get("status") != "final":
            raise ValueError("only final companion settlements are accepted")
        day = date.fromisoformat(doc["event_date"]).isoformat()
        for key, count in doc["excluded"].items():
            if type(count) is not int or count < 0:
                raise ValueError("invalid excluded counts")
            excluded[key] += count
        for r in doc["rows"]:
            key = (day, r["venue_code"], r["race"])
            if key in seen:
                raise ValueError(f"duplicate race: {key}")
            seen.add(key)
            cutoff = stamp(day + "T" + r["cutoff_jst"] + ":00+09:00")
            begin = stamp(day + "T00:00:00+09:00")
            if not begin <= stamp(r["frozen_at"]) <= stamp(r["readback_at"]) < cutoff:
                raise ValueError(f"invalid cutoff evidence: {key}")
            if not all(HEX64.fullmatch(r.get(k, "")) for k in ("input_sha256", "source_sha256")) or not HEX40.fullmatch(r.get("publication_commit", "")):
                raise ValueError(f"missing proof identifiers: {key}")
            bets = r["independent_bets"]
            tickets = [b["combination"] for b in bets]
            if not bets or len(bets) > 24 or len(set(tickets)) != len(tickets) or not all(combo(t) for t in tickets):
                raise ValueError(f"invalid tickets: {key}")
            if not all(type(b["virtual_yen"]) is int and b["virtual_yen"] > 0 and b["virtual_yen"] % 100 == 0 for b in bets) or sum(b["virtual_yen"] for b in bets) != BUDGET:
                raise ValueError(f"invalid virtual budget: {key}")
            payout = r["payout_per_100"]
            if not combo(r["finish"]) or type(payout) is not int or payout <= 0:
                raise ValueError(f"invalid official result: {key}")
            actual = sum(b["virtual_yen"] // 100 * payout for b in bets if b["combination"] == r["finish"])
            if actual != r["independent_payout_yen"]:
                raise ValueError(f"stored payout mismatch: {key}")
            if r["phase"] not in ("exhibition", "provisional"):
                raise ValueError(f"unknown phase: {key}")
            rows.append((day, r))
    return sorted(rows, key=lambda x: (x[0], x[1]["venue_code"], x[1]["race"])), dict(excluded)


def metrics(rows, cap=None):
    payouts, points = [], []
    for _, r in rows:
        bets = r["independent_bets"]
        if cap is None:
            paid = r["independent_payout_yen"]
            count = len(bets)
        else:
            # Preserve stored ordering; this is a prefix sensitivity diagnostic,
            # not a fresh model inference or an odds-based allocation.
            kept = bets[:cap]
            count = len(kept)
            units, remainder = divmod(BUDGET // 100, count)
            paid = sum((units + (i < remainder)) * r["payout_per_100"] for i, b in enumerate(kept) if b["combination"] == r["finish"])
        payouts.append(paid)
        points.append(count)
    n = len(payouts)
    hits = sum(p > 0 for p in payouts)
    total = sum(payouts)
    largest = max(payouts, default=0)
    return {
        "races": n,
        "hits": hits,
        "hit_rate": hits / n if n else None,
        "mean_points": sum(points) / n if n else None,
        "virtual_payout_yen": total,
        "virtual_return_ratio": total / (n * BUDGET) if n else None,
        "conditional_mean_payout_multiple": total / (hits * BUDGET) if hits else None,
        "return_ratio_excluding_largest_race": (total - largest) / ((n - 1) * BUDGET) if n > 1 else None,
    }


def report(documents, split_after):
    split_after = date.fromisoformat(split_after).isoformat()
    rows, excluded = validated_rows(documents)
    early = [x for x in rows if x[0] <= split_after]
    late = [x for x in rows if x[0] > split_after]
    if not early or not late:
        raise ValueError("both date blocks must contain verified races")
    def block(subset):
        return {
            "baseline": metrics(subset),
            "stored_prefix_sensitivity": {str(cap): metrics(subset, cap) for cap in CAPS},
            "by_phase": {phase: metrics([x for x in subset if x[1]["phase"] == phase]) for phase in ("exhibition", "provisional")},
        }
    return {
        "schema": "boatlab.independent-archive-audit.v1",
        "research_only": True,
        "prospective_validation": False,
        "publication_proof": "stored proof identifiers and timestamp ordering validated; independent re-fetch not performed",
        "split_after": split_after,
        "dates": sorted(set(d for d, _ in rows)),
        "excluded": excluded,
        "earlier_block": block(early),
        "later_block": block(late),
        "all": block(rows),
        "warning": "Retrospective fixed-budget prefix sensitivity, not a tuned model, calibrated probability, combined odds, or evidence of future profit.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("settlement_dir", type=Path)
    parser.add_argument("--split-after", required=True)
    args = parser.parse_args()
    documents = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(args.settlement_dir.glob("????-??-??.json"))]
    print(json.dumps(report(documents, args.split_after), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
