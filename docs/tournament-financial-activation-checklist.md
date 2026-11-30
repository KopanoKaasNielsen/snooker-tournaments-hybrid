# Tournament financial activation checklist — all activation blocked

This is a future review checklist, not approval to implement or activate money movement. Phase 1 adds no posting service or database migration. A structurally valid specification remains non-postable.

Before separate activation approval:

- [ ] Approve legal custody/account ownership, fund segregation, complete chart of accounts and authoritative asset/liability opening balances.
- [ ] Review additive journal/account/reservation/settlement/approval schema, immutable cross-references, trigger protections and migration/downgrade/retention plan. Preserve Task 04A receipt semantics and legacy data; never silently backfill or stamp the original database.
- [ ] Implement and independently test balanced atomic posting, same-currency conservation, available/reserved checks, deadlock/lock-contention retry handling and crash/retry recovery. This implementation is **not authorised in Phase 1**.
- [ ] Define and approve signed/server-to-server provider settlement evidence, receiving custodian identity, reconciliation, reversals/chargebacks and loss/recovery rules. Both production evidence verifiers stay fail-closed until separately approved.
- [ ] Reconcile cash/assets to player/custody/refund/prize liabilities; detect duplicate provider events, missing evidence, orphan lines and unexpected operations. Define reconciliation freshness, independent sign-off and fail-closed thresholds.
- [ ] Approve token unit/value/ownership/recipients/custody/rounding/accounting and a locked policy version. No token deduction, reserve or liability before this.
- [ ] Approve refund reasons, exact partial rules, administrative charges, cancellation timing, recovery and reservation release policies.
- [ ] Approve fee consent and full-payment confirmation contract; require unique original receipt per fee, independent authorisation and eligible cleared available source funds.
- [ ] Approve authoritative bracket completeness, tie/disqualification rules, independent locked results approval and corrected-revision handling. Completion must never trigger a payout.
- [ ] Approve immutable funded prize schedule, token-before-prizes accounting, exact largest-remainder allocations, zero-share handling and per-beneficiary duplicate prevention.
- [ ] Independently review JWT/RBAC, maker/checker, current ownership, destination scope, replay/tamper protection, secrets, audit retention and deployment database privileges.
- [ ] Review PostgreSQL locking/trigger port separately if applicable; current foundation is SQLite-only.
- [ ] Resolve or explicitly accept documented dependency risks, review Bandit/pip-audit/npm audit outcomes and replace advisory CI scanning with approved blocking policy where appropriate.
- [ ] Run strict Python 3.11/3.12, frontend, migration/schema/trigger, reconciliation, concurrency, rollback and security verification; obtain an actual hosted CI run after an independently authorised commit/push.
- [ ] Obtain explicit security, business, accounting, reconciliation and operational activation approval. Any HTTP activation or provider connection needs separate permission.

Original database preservation, zero financial HTTP writes and unchanged legacy behaviour remain mandatory throughout. A future implementation task must stop for approval before changing historical data or Task 04A ledger semantics.
