"""Shadow-only deterministic cross-cycle policy feedback candidate.

Not imported by production sensor/triage. Hashes bind bytes but do not
authenticate a verifier or make storage immutable; caller must authenticate
the independent readback receipt.
"""
from __future__ import annotations
import copy
import hashlib
import json
import math
from datetime import datetime


SCHEMA = "value-engine.policy-feedback/v1"
MAX_ABS_ADJUSTMENT = 2


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def instant(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("timestamp must include timezone")
    return parsed


def apply_delta(policy, delta):
    if set(delta) != {"source_priority_adjustments"}:
        raise ValueError("only source priority adjustments may change")
    changes = delta["source_priority_adjustments"]
    if not isinstance(changes, dict) or len(changes) != 1:
        raise ValueError("exactly one opportunity class adjustment required")
    name, step = next(iter(changes.items()))
    if name not in policy.get("opportunity_classes", []):
        raise ValueError("unknown opportunity class")
    if type(step) is not int or step not in (-1, 1):
        raise ValueError("adjustment must be exactly -1 or +1")
    result = copy.deepcopy(policy)
    adjustments = result.setdefault("source_priority_adjustments", {})
    if not isinstance(adjustments, dict):
        raise ValueError("malformed source priority adjustments")
    old = adjustments.get(name, 0)
    if type(old) is not int or abs(old) > MAX_ABS_ADJUSTMENT:
        raise ValueError("existing adjustment outside bounded range")
    if abs(old + step) > MAX_ABS_ADJUSTMENT:
        raise ValueError("adjustment cap reached")
    adjustments[name] = old + step
    return result


def build_record(receipt, base_policy, *, source_revision, triggering_cycle,
                 delta, reason, created_at, expires_at):
    if not isinstance(receipt, dict):
        raise ValueError("receipt must be an object")
    if not isinstance(base_policy, dict):
        raise ValueError("base policy must be an object")
    if receipt.get("verification") != "INDEPENDENT_READBACK":
        raise ValueError("BLOCKED_NO_VERIFIED_FEEDBACK")
    if receipt.get("status") != "PAID" or receipt.get("contradictory") is not False:
        raise ValueError("BLOCKED_NO_VERIFIED_FEEDBACK")
    if receipt.get("source_revision") != source_revision:
        raise ValueError("receipt/source revision mismatch")
    if not isinstance(receipt.get("receipt_id"), str) or not receipt["receipt_id"]:
        raise ValueError("receipt_id missing")
    if not isinstance(receipt.get("evidence_locator"), str) or not receipt["evidence_locator"]:
        raise ValueError("evidence locator missing")
    evidence_hash = receipt.get("evidence_sha256")
    if (not isinstance(evidence_hash, str) or len(evidence_hash) != 64
            or any(c not in "0123456789abcdef" for c in evidence_hash)):
        raise ValueError("evidence SHA-256 missing or malformed")
    if (type(receipt.get("amount")) not in (int, float)
            or not math.isfinite(receipt["amount"]) or receipt["amount"] <= 0):
        raise ValueError("paid amount must be positive and finite")
    if not isinstance(receipt.get("currency"), str) or not receipt["currency"]:
        raise ValueError("currency missing")
    opportunity_class = receipt.get("opportunity_class")
    if opportunity_class not in base_policy.get("opportunity_classes", []):
        raise ValueError("unknown opportunity class")
    if instant(expires_at) <= instant(created_at):
        raise ValueError("expiry must follow creation")
    changed_classes = set(delta.get("source_priority_adjustments", {}))
    if changed_classes != {opportunity_class}:
        raise ValueError("policy delta must target the receipt opportunity class")
    if not isinstance(triggering_cycle, str) or not triggering_cycle:
        raise ValueError("triggering cycle missing")
    if not isinstance(reason, str) or not reason:
        raise ValueError("reason missing")
    proposed = apply_delta(base_policy, delta)
    record = {
        "schema": SCHEMA, "receipt": copy.deepcopy(receipt),
        "receipt_sha256": digest(receipt), "source_revision": source_revision,
        "triggering_cycle": triggering_cycle,
        "evidence_locator": receipt["evidence_locator"],
        "evidence_sha256": evidence_hash,
        "old_policy": copy.deepcopy(base_policy),
        "old_policy_sha256": digest(base_policy),
        "proposed_policy_delta": copy.deepcopy(delta),
        "proposed_policy": proposed, "reason": reason,
        "created_at": created_at, "expires_at": expires_at,
    }
    record["record_sha256"] = digest(record)
    return record


def replay_policy(base_policy, records, *, now):
    clock = instant(now)
    current = copy.deepcopy(base_policy)
    applied, rejected, seen = [], [], set()
    for index, record in enumerate(records):
        receipt = record.get("receipt", {})
        label = str(receipt.get("receipt_id", index))
        try:
            if record.get("schema") != SCHEMA:
                raise ValueError("unsupported schema")
            payload = {k: v for k, v in record.items() if k != "record_sha256"}
            if record.get("record_sha256") != digest(payload):
                raise ValueError("record hash mismatch")
            if not isinstance(receipt, dict) or record.get("receipt_sha256") != digest(receipt):
                raise ValueError("receipt hash mismatch")
            if receipt.get("verification") != "INDEPENDENT_READBACK":
                raise ValueError("receipt not independently verified")
            if receipt.get("status") != "PAID" or receipt.get("contradictory") is not False:
                raise ValueError("receipt not a clean PAID outcome")
            if (type(receipt.get("amount")) not in (int, float)
                    or not math.isfinite(receipt["amount"]) or receipt["amount"] <= 0
                    or not isinstance(receipt.get("currency"), str) or not receipt["currency"]):
                raise ValueError("receipt amount/currency invalid")
            if receipt.get("opportunity_class") not in current.get("opportunity_classes", []):
                raise ValueError("receipt opportunity class invalid")
            if set(record.get("proposed_policy_delta", {}).get("source_priority_adjustments", {})) != {receipt["opportunity_class"]}:
                raise ValueError("policy delta does not target receipt opportunity class")
            if receipt.get("source_revision") != record.get("source_revision"):
                raise ValueError("source revision mismatch")
            if receipt.get("evidence_locator") != record.get("evidence_locator"):
                raise ValueError("evidence locator mismatch")
            if receipt.get("evidence_sha256") != record.get("evidence_sha256"):
                raise ValueError("evidence hash mismatch")
            if label in seen:
                raise ValueError("duplicate receipt")
            if clock < instant(record["created_at"]) or clock >= instant(record["expires_at"]):
                raise ValueError("record not currently valid")
            if record.get("old_policy_sha256") != digest(current):
                raise ValueError("policy chain/base hash mismatch")
            if record.get("old_policy") != current:
                raise ValueError("old policy does not match replay state")
            proposed = apply_delta(current, record["proposed_policy_delta"])
            if proposed != record.get("proposed_policy"):
                raise ValueError("proposed policy does not match bounded delta")
            current = proposed
            seen.add(label)
            applied.append(label)
        except (KeyError, TypeError, ValueError) as exc:
            rejected.append({"receipt_id": label, "reason": str(exc)})
    return {
        "status": "SHADOW_CANDIDATE_READY" if applied else "BLOCKED_NO_VERIFIED_FEEDBACK",
        "policy": current, "applied_receipts": applied,
        "rejected_receipts": rejected, "policy_sha256": digest(current),
        "correction_burden": "UNKNOWN", "authorization_granted": False,
        "production_policy_changed": False,
    }
