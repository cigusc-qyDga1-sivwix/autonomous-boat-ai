import copy
import unittest

from scripts.companion_archive_audit import report, validated_rows


def doc(day):
    row = dict(
        venue_code=1, race=1, phase="exhibition", cutoff_jst="10:00",
        frozen_at=day+"T09:40:00+09:00", readback_at=day+"T09:41:00+09:00",
        input_sha256="a"*64, source_sha256="b"*64, publication_commit="c"*40,
        finish="1-2-3", payout_per_100=300,
        independent_bets=[
            dict(combination=combination, virtual_yen=10000)
            for combination in ["1-2-4", "1-2-5", "1-2-6", "1-3-2", "1-2-3"]
        ],
        independent_payout_yen=30000,
    )
    return dict(schema="boatlab.companion-settlement.v1", status="final",
                event_date=day, excluded={}, rows=[row])


class TestArchiveAudit(unittest.TestCase):
    def test_time_blocks_and_prefix(self):
        docs = [doc("2026-12-25"), doc("2026-12-26")]
        original = copy.deepcopy(docs)
        result = report(docs, "2026-12-25")
        self.assertEqual(result["all"]["baseline"]["hits"], 2)
        self.assertEqual(result["all"]["stored_prefix_sensitivity"]["4"]["hits"], 0)
        self.assertEqual(result["earlier_block"]["baseline"]["races"], 1)
        self.assertEqual(result["later_block"]["baseline"]["races"], 1)
        self.assertFalse(result["prospective_validation"])
        self.assertEqual(docs, original)

    def test_lookahead_rejected(self):
        d = doc("2026-12-25")
        d["rows"][0]["readback_at"] = "2026-12-25T10:00:00+09:00"
        with self.assertRaises(ValueError):
            validated_rows([d])

    def test_wrong_payout_rejected(self):
        d = doc("2026-12-25")
        d["rows"][0]["independent_payout_yen"] = 100
        with self.assertRaises(ValueError):
            validated_rows([d])

    def test_duplicate_rejected(self):
        d = doc("2026-12-25")
        with self.assertRaises(ValueError):
            validated_rows([d, d])

    def test_no_holdout_rejected(self):
        with self.assertRaises(ValueError):
            report([doc("2026-12-25")], "2026-12-25")

    def test_missing_proof_rejected(self):
        d = doc("2026-12-25")
        d["rows"][0]["publication_commit"] = ""
        with self.assertRaises(ValueError):
            validated_rows([d])
