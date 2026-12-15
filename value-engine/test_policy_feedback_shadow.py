"""Offline regressions for shadow-only cross-cycle policy feedback."""
import copy
import unittest
from policy_feedback_shadow import build_record, replay_policy, digest

NOW = "2026-12-15T19:00:00Z"
LATER = "2026-12-15T20:00:00Z"
POLICY = {
    "opportunity_classes": ["funded_task", "agent_native_job"],
    "hard_gates": {"primary_source_verified": True,
                   "settlement_route_verified_before_production": True},
    "source_priority_adjustments": {},
}


def receipt(**overrides):
    value = {
        "receipt_id": "receipt-001", "verification": "INDEPENDENT_READBACK",
        "status": "PAID", "contradictory": False,
        "source_revision": "a" * 40,
        "evidence_locator": "https://example.invalid/receipt/001",
        "evidence_sha256": "b" * 64, "amount": 5, "currency": "RTC",
        "opportunity_class": "agent_native_job",
    }
    value.update(overrides)
    return value


def candidate(r=None):
    return build_record(
        r or receipt(), POLICY, source_revision="a" * 40,
        triggering_cycle="cycle-290",
        delta={"source_priority_adjustments": {"agent_native_job": 1}},
        reason="A separately verified paid outcome supports a bounded shadow priority test.",
        created_at=NOW, expires_at="2026-12-22T19:00:00Z")


class PolicyFeedbackShadowTests(unittest.TestCase):
    def test_verified_outcome_changes_subsequent_policy(self):
        result = replay_policy(POLICY, [candidate()], now=LATER)
        self.assertEqual(result["status"], "SHADOW_CANDIDATE_READY")
        self.assertEqual(result["policy"]["source_priority_adjustments"]["agent_native_job"], 1)
        self.assertEqual(result["policy"]["hard_gates"], POLICY["hard_gates"])
        self.assertFalse(result["authorization_granted"])
        self.assertFalse(result["production_policy_changed"])

    def test_missing_verification_cannot_create_record(self):
        with self.assertRaisesRegex(ValueError, "BLOCKED_NO_VERIFIED_FEEDBACK"):
            candidate(receipt(verification="UNVERIFIED"))

    def test_contradictory_receipt_cannot_create_record(self):
        with self.assertRaisesRegex(ValueError, "BLOCKED_NO_VERIFIED_FEEDBACK"):
            candidate(receipt(contradictory=True))

    def test_stale_record_does_not_change_policy(self):
        result = replay_policy(POLICY, [candidate()], now="2026-12-23T19:00:00Z")
        self.assertEqual(result["status"], "BLOCKED_NO_VERIFIED_FEEDBACK")
        self.assertEqual(result["policy"], POLICY)

    def test_tampered_record_is_rejected(self):
        item = candidate()
        item["proposed_policy"]["source_priority_adjustments"]["agent_native_job"] = 2
        result = replay_policy(POLICY, [item], now=LATER)
        self.assertEqual(result["policy"], POLICY)
        self.assertIn("record hash mismatch", result["rejected_receipts"][0]["reason"])

    def test_wrong_policy_base_is_rejected(self):
        changed = copy.deepcopy(POLICY)
        changed["objective"] = "different base"
        result = replay_policy(changed, [candidate()], now=LATER)
        self.assertEqual(result["policy"], changed)
        self.assertIn("policy chain/base hash mismatch",
                      result["rejected_receipts"][0]["reason"])

    def test_delta_cannot_boost_a_different_class_than_the_receipt(self):
        with self.assertRaisesRegex(ValueError, "policy delta must target the receipt opportunity class"):
            build_record(
                receipt(), POLICY, source_revision="a" * 40,
                triggering_cycle="cycle-290",
                delta={"source_priority_adjustments": {"funded_task": 1}},
                reason="mismatched class", created_at=NOW,
                expires_at="2026-12-22T19:00:00Z")

    def test_non_finite_paid_amount_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "positive and finite"):
            candidate(receipt(amount=float("nan")))

    def test_replay_is_deterministic(self):
        item = candidate()
        first = replay_policy(POLICY, [item], now=LATER)
        second = replay_policy(POLICY, [item], now=LATER)
        self.assertEqual(first, second)
        self.assertEqual(first["policy_sha256"], digest(first["policy"]))


if __name__ == "__main__":
    unittest.main()
