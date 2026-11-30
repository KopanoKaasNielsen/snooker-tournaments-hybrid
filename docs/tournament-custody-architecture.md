# Tournament custody architecture — Task 04D Phase 1

Status: non-operational specification. No financial activation, new database account, journal posting, reservation or liability creation is authorised. Baseline commit `2a9b3bd`, branch `feature/tournament-financial-custody`, migration head `j20261120tv1`.

## Existing boundaries

Task 04A provides exact BWP wallet balances and append-only per-wallet receipts, with sequence/continuity triggers and atomic `BEGIN IMMEDIATE` writes. It is a single-wallet subledger, not double-entry accounting. Task 04B binds an immutable operation to owner, wallet, currency and amount, requires an independent active administrator (neither owner nor requester), checks evidence outside the writer lock, reauthenticates inside it, and atomically posts receipt, operation state and audit. Its default verifier is unavailable. VERIFIED and POSTED do not assert external bank settlement.

Task 04C opts only explicitly new tournaments into immutable BWP_TOURNAMENT_V1. Its pool accounts are NON_SPENDABLE with cleared/spendable balances fixed to zero. Fee references are posted-debit provenance candidates; sponsorship digests, refund reviews and hypothetical prize schedules are not financial assets or obligations. Legacy currency is unknown. No record is adopted, relabelled, migrated or backfilled here.

## Proposed account model (no persisted accounts in this phase)

| Proposed account class | Normal balance | Meaning |
|---|---|---|
| PLAYER_FUNDS | Credit | Liability owed to one player, backed by separately reconciled assets |
| TOURNAMENT_CUSTODY | Credit | Funds owed/held exclusively for one explicitly opted-in tournament |
| EXTERNAL_UNSETTLED | Debit | Provider receivable; never available or spendable cash |
| CLEARED_CASH | Debit | Independently evidenced settled custodial asset; legal bank/custodian approval still required |
| REFUND_LIABILITY | Credit | Independently approved amount owed against one original balanced fee receipt |
| PRIZE_LIABILITY | Credit | Independently approved amount owed under one immutable funded prize schedule |
| Token allocation | Unresolved | **No account, reserve or liability may be created** until business/accounting approval |

These classes are proposed accounting semantics requiring review, not claims about legal ownership, bank segregation or payment settlement. Actual custody ownership, provider accounts and insolvency treatment need explicit approval. Proposed account references distinguish account UUID, BWP, player owner and/or policy/pool scope. A Task 04C pool UUID is a scope anchor, not a spendable account UUID.

Posted normal balance, reserved balance and available balance must be distinct: `available = posted_normal_balance - reserved`, both non-negative and reserved no greater than posted. Reservations are a separately audited allocation of existing liability; they do not create money and cannot also be counted as another spendable balance. Unsettled assets do not back available funds. There is no reservation implementation here. Token reserves are expressly forbidden.

## Proposed balanced journal contract

Every future journal has a canonical UUID4 transaction identity, immutable idempotency key, semantic identity, policy version, BWP currency, immutable request digest and audit provenance. Each positive integer-thebe line names one authorised account, DEBIT/CREDIT side and source purpose. Debits equal credits exactly in BWP; mixed currencies, zero/negative/sub-thebe lines and same-account transfer tricks are rejected. Account existence, active roles, current ownership, custody scope, source availability, holds, evidence and independence must be re-read under the eventual posting transaction. Structural validation of a caller-created object proves none of these facts.

Proposed stages:

- Fee transfer: debit PLAYER_FUNDS liability, credit the correct TOURNAMENT_CUSTODY liability. No new cash is created; existing backing must already be cleared, reconciled and unreserved.
- Refund recognition: debit TOURNAMENT_CUSTODY, credit REFUND_LIABILITY for an explicitly approved amount. Future fulfilment debits that liability and credits PLAYER_FUNDS (internal) **or** CLEARED_CASH (external). Never execute both or debit custody twice.
- Prize recognition: debit TOURNAMENT_CUSTODY, credit per-winner PRIZE_LIABILITY according to the approved schedule. Fulfilment similarly discharges the liability once. Recognition is not successful payout.
- External collection/settlement: independently reconciled provider receivable and cash asset stages; the exact chart of accounts, failure loss allocation and bank reconciliation must be approved before implementation. A provider CONFIRMED event is not SETTLED cash.

The pure specification module checks arithmetic, bindings, remaining principal and proposal digests. Every returned review is permanently `postable=false` and includes activation/trust blockers. It never authenticates a caller, creates durable identities, reserves keys in the existing money namespace, creates accounts or executes writes. UUIDs and receipts in specifications are hypothetical references requiring future durable uniqueness. Preview acceptance is not authorisation.

## Future atomicity and compatibility plan

No migration is required for Phase 1. Do not add a second credit to Task 04A's fee posting or reinterpret its one-wallet receipt as a balanced transfer. A future approved implementation needs additive journal/account/line/reservation/settlement/approval tables, immutable cross-reference to the original receipt where appropriate, and an explicit reconciled opening-balance/adoption plan. Existing wallet values, sequence chains and receipts remain unchanged. Dual-writing two independent posters would double-charge or produce contradictory balances and is prohibited.

The future transaction must insert unique request and semantic identities, lock source/destination accounts in a stable order, revalidate evidence/permissions/revisions/available funds, append all balanced lines, update materialised balances and reservations, bind fee/refund/prize state and immutable receipt/audit, then commit once. Faults roll back all participants. A committed retry returns the same original receipt; changed actor, reason, amount, destination or revision conflicts. No network call belongs inside this writer lock.

SQLite requires BEGIN IMMEDIATE before reads, bounded lock handling and full-unit retries with the same key. PostgreSQL needs a separately reviewed row-lock/serialisation/trigger implementation. Neither database may allow an administrator to bypass insufficient funds, independence, evidence, token-policy or reconciliation requirements.

## Read-only diagnostics

`TournamentCustodyDiagnostics.inspect` authenticates a real current JWT/session and requires administrator authority using Task 04C's guarded read transaction and all existing trigger checks. It observes policy/pool identity, original operation/receipt bindings, scoped wallet chains, duplicate provenance, refund review caps, result/approval drift, hypothetical unfunded schedules and unexpected money-key use. It never repairs data or opens an active custody account. Healthy inactive metadata can be structurally consistent while activation blockers remain. Missing custody/settlement/token capabilities are reported explicitly, not hidden as zero-risk success. A hypothetical schedule is not reported as an actual payable liability.

Snapshot diagnostic helpers used in unit tests accept fabricated proposals only to test validation branches. They have no trust status, route, persistence or posting consumer. Reconciliation is not proof of external settlement. Provider/cash reconciliation and journal-level debit/credit reconciliation remain future work because those data do not yet exist.

## Completed Phase 1 contract hardening

`inspect_journal` defaults to transfer-specification validation: accounts must have compatible classifications and tournament scope; an account cannot appear on both sides; line IDs must be unique; known transaction, line and semantic identities cannot conflict; supplied available/cleared snapshots must cover the proposed debits. `transfer=False` deliberately checks gross accounting structure without claiming that an offsetting structure is a valid transfer. Both reviews remain non-postable. Cross-request checks operate only on explicitly supplied immutable history; they do not implement a durable request registry.

Fee proposals bind immutable consent, owner, eligibility, registration, obligation, exact price, policy/pool and source snapshot. Refund proposals require applicant ownership and an original balanced-fee specification, with an explicitly approved reason and amount. Approval digests bind the complete proposal (excluding its approval envelope), including destinations and reasons. Settlement backing objects remain untrusted proposals; stale, mismatched, pending or reversed observations fail shape review. The production verifier has no success implementation.

Prize allocations use explicit immutable `PrizeAllocationSpec` records: tournament/policy/pool, revision, position, player, beneficiary owner, destination wallet, proposed payable account, payout UUID and amount. They are matched by position/player against exact allocations and explicit eligible-owner/destination bindings, not by tuple order. Zero shares have identities but no monetary journal line. Real authoritative membership and account ownership must still be loaded from trusted server data in a separately approved future workflow.

The authenticated diagnostic reader also checks consent request digests, fee obligation/price/registration/eligibility links, current player/wallet ownership, source operation/receipt/audit consistency, legacy activity and fee timing. Null references become diagnostics instead of SQLAlchemy null-primary-key warnings. Trigger absence/change fails closed. Superseded schedules are labelled separately and excluded from the current hypothetical total. Missing settlement remains an activation blocker; no synthetic settlement row is invented.

Dedicated tests deny SQL mutation statements and compare complete database snapshots across diagnosis. Offline corruption is created only in disposable fixtures, with exact triggers restored before inspection. A source manifest is captured before full verification so changes to Python implementation/tests/migrations/scripts can be detected before reporting results.
