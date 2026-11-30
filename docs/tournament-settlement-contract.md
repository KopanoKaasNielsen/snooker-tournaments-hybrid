# Settlement and operation contract — non-postable

## Independent settlement evidence

The separate settlement adapter protocol binds payment UUID, future operation UUID, tournament policy, pool identity, BWP, exact amount and beneficiary-account digest. An observation specifies provider identifier, event/payload SHA-256 digests, monotonic sequence, previous-event digest, provider event time and independently checked time. Raw credentials, card numbers and bank tokens must not enter audit metadata.

State meanings:

| State | Meaning | Funds available? |
|---|---|---|
| REQUESTED | Payment request recorded | No |
| PENDING | Awaiting provider decision | No |
| CONFIRMED | Trusted provider confirms payment event | No settlement inference |
| SETTLED | Independently verified receiving custody/bank settlement | Only after reviewed backing/reconciliation/hold rules |
| REVERSED | Previously observed payment undone | No; freeze/reconcile affected backing |
| CHARGED_BACK | Disputed/recovered settled payment | No assumption of recoverability; approved loss/recovery policy needed |

Proposed transitions: REQUESTED to PENDING or CONFIRMED; PENDING to CONFIRMED or REVERSED; CONFIRMED to SETTLED or REVERSED; SETTLED to REVERSED or CHARGED_BACK. Reversal/chargeback is terminal in this version; recovery requires a separately reviewed identity and contract. Duplicate identical event replay is observationally idempotent. Reused event digest with changed binding/content conflicts. Out-of-order observations must be held for review, not overwrite later state. Structural checks use a caller-supplied UTC clock for deterministic tests; that does not verify a provider signature.

`UnavailableSettlementVerifier` always raises `VerificationUnavailable`, irrespective of reference or purported status. The existing Task 04B production verifier remains unchanged and unavailable too. No live adapter, webhook, provider SDK, credential or route is added. The new protocol is not injected into FinancialOperationService. A well-formed SettlementObservationSpec is a proposal, not trusted proof; any adapter must later be separately approved, authenticate provider signatures/server-to-server records, verify receiving bank/custodian ownership, detect replays and bind the complete immutable request. An HTTP 200, client flag, administrator assertion or previously POSTED wallet debit is insufficient.

## Future fee funding specification

Bind one policy, pool, owner, player-wallet account, registration, eligibility attestation, fee obligation and exact full price to explicit owner consent. Free or waived entries contribute zero and cannot generate a positive collection. Only pending paid registration is eligible for this proposed contract. Require an independent administrator, current owner/assignment checks, sufficient cleared and unreserved wallet liability, globally unique journal/request keys and unique semantic fee identity `(policy, registration, obligation)`. The proposed lines debit player liability and credit tournament custody. No debit is actually made.

A future confirmation receipt must name that exact registration, price, owner consent, policy and successful balanced journal, with genuine backing/settlement provenance. It must be committed with the fee state, ledger and audit in one transaction. An intent, proposal, standalone Task 04A debit or Task 04C fee reference cannot confirm payment. No fee-bearing HTTP route is added or enabled.

## Future refund specification

Bind refund reason, original balanced funding receipt, owner, registration, policy, approved explicit amount, destination, independent approver and exact request digest. Principal headroom is `original principal - already posted refunds - valid reserved refunds`; pending review metadata is not proof of an actual reservation. Full refund means the approved remaining amount, not automatically the original amount when prior refunds exist. Partial amount selection is always explicit; no percentage is chosen. Reserve/recognition and fulfilment require balanced accounting, verified backing, independent authority and whole-unit retries. Neither a review record nor a provider response means a successful refund.

## Future prize settlement specification

Require the latest locked authoritative standings revision, unchanged match/membership fingerprint, independent active non-beneficiary/non-proposer administrator approval of that exact digest, funded and reconciled distributable custody, separately approved token policy, immutable payout schedule, unique `(schedule, revision, position, beneficiary)` identities and exact largest-remainder 60/30/10 amounts (normalise for fewer winners). Approval must be rechecked under the eventual posting lock. Tournament completion is not financial authority.

Only a hypothetical distributable amount is accepted in current previews. Positive shares illustrate custody-to-prize-liability recognition; a zero share creates no journal line or payment. Later fulfilment would discharge each approved liability once. No schedule is postable while token/custody/settlement policy is unresolved. No client `approved_token_policy=true` escape hatch exists; the token specification is immutable and unresolved by construction.

## Identity, replay and approval validation

Each proposed line has its own UUID4 identity. Full-specification retries compare complete immutable payloads; changed refund reasons/amounts or payout bindings conflict even if the arithmetic journal is unchanged. Known transaction/request/semantic/line identities are checked for conflicts. These checks are pure and do not allocate durable database keys or guarantee cross-process uniqueness; future posting needs the reviewed additive database contract.

The settlement binding includes a custodian-identity digest as well as the beneficiary-account digest. Shape review checks expected binding, state sequence, previous-event link, timestamps, provider identity and event reuse, including replay of a superseded historical event. It cannot verify signatures, actual custodian ownership or external bank settlement. A well-formed SETTLED proposal never enables funding or authorises a transfer.
