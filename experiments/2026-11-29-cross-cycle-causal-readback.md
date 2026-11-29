# Cross-cycle causal readback experiment — 2026-11-29

## Question

Can a historical external outcome be safely converted into a later source-selection policy change, and does the available evidence support doing so now?

## Frozen inputs

- Repository branch under test: `experiment/verified-outcome-policy-feedback-v1`
- Historical outcome ledger: `value-engine/outcomes.ndjson`
- Captured public wallet response: `value-engine/evidence/rustchain-wallet-readback-2026-11-20.json`
- Readback verifier: `value-engine/receipt_readback.py`
- Shadow policy evaluator: `value-engine/policy_feedback.py`
- Input capture's declared canonical response SHA-256:
  `2aafc368cb80d581d71074a2d902f4ccf29c13e83fd3f8c5197a034985322ee7`

## Reproduction performed on 2026-11-29

The canonical JSON response was independently re-serialized using sorted keys, compact separators, UTF-8 encoding, and SHA-256. The recomputed digest was:

`2aafc368cb80d581d71074a2d902f4ccf29c13e83fd3f8c5197a034985322ee7`

It exactly matches the digest stored in the capture.

Both historical ledger rows were matched to the captured transaction by transaction hash. For each row, all seven checks matched: wallet/payout destination, incoming direction, confirmed status, amount, RTC currency, UTC receipt timestamp, and exact memo. Result: 2/2 payment readbacks reproduced.

This establishes consistency between the saved public API response and the historical ledger fields. It does not authenticate the API operator, prove the capture was unaltered before capture, or constitute a cryptographic signature.

## Attribution remains split

- Bounty #13949: the two-source chain is present in the repository evidence: public maintainer acceptance plus matching public wallet transfer (2 RTC).
- Bounty #1102: the public wallet transfer (5 RTC) and memo match, but the exact public claim/acceptance chain remains unresolved.

Total captured transfers: 7 RTC. Fiat cash: 0.

## Causal test and decision

The existing shadow evaluator's CI tests (recorded in PR #53) cover a structurally valid caller-supplied claim changing only a tie-break, rejection of invalid or unverified claims, and deterministic replay. Those tests demonstrate code-path behavior on test fixtures; they do not establish that a trusted real-world receipt can safely update policy or improve held-out decisions.

For this run, no caller-supplied verifier assertion was promoted to trusted input. The captured readback is corroborating evidence, but the repository itself states that the evaluator does not authenticate verifier identity or validate evidence references against external systems.

The previous triage result recorded in PR #53 had 6,593 unique observations and zero VERIFY candidates. The sensor's automatic schedule was paused; this experiment did not restart it.

**Verdict: READBACK_REPRODUCED / POLICY_LEARNING_BLOCKED_NO_AUTHENTICATED_FEEDBACK.**

No production policy, scheduler, permissions, or Ω promotion state was changed. No external action, contact, payment, or outreach was performed. No economic or capability improvement is claimed.

## Next falsifiable gate

A future shadow trial can proceed only when a receipt has independently checkable provenance and a frozen, nonempty set of eligible candidate decisions exists. It must compare baseline and candidate on identical held-out inputs, include an invalid-provenance negative control, replay byte-identically, and report human correction burden as measured or UNKNOWN. Until then, no policy update is justified.
