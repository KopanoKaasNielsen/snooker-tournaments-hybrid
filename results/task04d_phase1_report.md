# Task 04D Phase 1 — custody, settlement and refund foundation

## Executive summary

The existing uncommitted drafts were preserved and completed as non-operational contract specifications and authenticated read-only diagnostics. No custody posting service, provider integration, financial HTTP route, account credit, refund, payout, token mint/deduction/reservation or database migration was added. Every specification/review remains non-postable; structural consistency never certifies trusted evidence or financial readiness.

Both final full strict backend suites completed successfully against the final unchanged Python source: **348 passed on each version, 0 failures/errors/skips, 0 warnings**. This includes all 323 existing tests and 25 new Task 04D tests. Frontend verification retained all 33 tests.

## Baseline verification and preservation

- Branch `feature/tournament-financial-custody`; HEAD `2a9b3bd`. Task 04C is committed. Hosted CI run `45129747231` was confirmed successful by the user for that baseline; it does **not** verify these uncommitted Task 04D changes.
- Preserved the initial `.gitignore` modification, two Python drafts and five document drafts. The ignore exception permits only `results/task04d_phase1_report.md` under the ignored results directory; it does not expose other results or secrets.
- Reviewed Task 04A wallet/ledger/SQLite protections, Task 04B operation/maker-checker/evidence/audit boundaries, Task 04C policy/pool/registration/results models, migrations and tests. Financial HTTP mutations and V1 legacy-path guards remain unchanged.
- Original `snooker.db` SHA-256 before implementation: `7de882a4d5bf8f194c5f31f4aabbaed1178879bc7798f58efb7b3ad8205b28fa`.
- Migration head remains `j20261120tv1`; eight historical revisions, no new migration or model/table change. Source-database migration/stamping/seeding was never performed.
- No repository virtual environment was used. Fresh external development environments are `/tmp/snooker-04d-final/py311` (Python 3.11.15) and `/tmp/snooker-04d-final/py312` (Python 3.12.3). A separate runtime-only Python 3.12 environment and separate pinned scanner environment were created under the same temporary directory.

## Defects identified and resolutions

1. **Offsetting/circular transfer acceptance:** generic equality of debits/credits could accept debit and credit to each of two accounts. Transfer validation now rejects accounts appearing on both sides, invalid class pairs, cross-tournament scope, missing/distinct accounts, duplicate line IDs and conflicting transaction/request/semantic/line identities. `transfer=False` explicitly reviews gross accounting structure only. Neither mode authorises money movement.
2. **Available-balance semantics:** supplied balances are checked for their reducing side: liability debits and asset credits. Positive integer-thebe values, BWP and available/reserved bounds are validated. No balance or reservation is persisted.
3. **Ambiguous prize beneficiary positions:** positional owner/payout tuples were replaced with explicit frozen allocation records. Each binds tournament/policy/pool, approved revision, finishing position, eligible player, owner, final destination wallet, proposed liability account, payout UUID and exact amount. Validation is order-independent, rejects duplicates/mismatches/stale revisions, and compares full journal account metadata against the allocation, not just its UUID.
4. **Incomplete fee/refund reference binding:** fee specifications now bind explicit consent, eligibility, obligation, registration, owner, price, source snapshot and proposed settlement backing. Refund specifications bind applicant, original balanced-fee receipt specification, principal, reason, explicit amount, funding and independent approval. Complete proposal digests bind amounts/reasons/destinations; changed retries conflict. These are untrusted proposed references, not verified durable receipts.
5. **Settlement-state conflation/replay:** separate settlement contracts distinguish REQUESTED, PENDING, CONFIRMED, SETTLED, REVERSED and CHARGED_BACK, checking immutable request/custodian/account/currency/amount bindings, event digests, sequencing, predecessor, time, replay and transition rules. The production adapter always fails closed. A SETTLED object is not independently authenticated settlement proof.
6. **Diagnostic omissions:** added obligation/registration/eligibility/consent-digest/ownership/timing/audit checks, global duplicate reference checks, legacy activity detection, stale/superseded schedule separation, exact preview validation and unexpected money-key detection. Null references now produce diagnostics without SQLAlchemy null-primary-key warnings. Missing/altered triggers fail closed.
7. **Pre-existing rate-limit test flakiness:** a full run observed `401` instead of expected `429` when the eleven requests crossed a fixed minute bucket. Only that existing test's clock was made deterministic; every prior assertion is retained and an additional next-minute reset assertion was added. No production authentication, rate-limit threshold, password verification or warning filter changed.

## Architecture and contract changes

`app/tournament_custody_contracts.py` contains immutable proposal types for player liability, tournament custody, unsettled receivables, cleared cash, refund/prize liabilities, balances, lines, journals, consent, approval, settlement observations, original fees and explicit prize allocations. Integer thebe and the existing exact largest-remainder 60/30/10 calculator are retained. Token unit/value/recipient/accounting choices are absent; TokenPolicySpecification remains UNRESOLVED with an exact rational 1/10 direction and no postable/approved constructor option.

Proposed balanced recognition stages debit player liability/credit tournament custody for fees, debit custody/credit refund liability for approved refunds, and debit custody/credit per-winner prize liability for an approved funded schedule. Future fulfilment must discharge the corresponding liability once, not debit custody again. Proposed external assets/settlement require independent custody/backing approval. None of these journals is executed or stored.

Known-history comparisons are pure checks on supplied snapshots; they do not implement cross-process durable uniqueness. Real future authorisation must load actual accounts, current JWT/RBAC/ownership, consent, approvals, settlement, revisions and balances under an approved atomic transaction. No caller-created digest, role identifier, cleared amount or state is trusted by this phase.

No schema is required for the safe Phase 1 scope. A future double-entry journal/account/reservation/settlement schema needs separate migration approval and a compatibility/adoption plan. Existing Task 04A single-wallet receipts must not be reinterpreted, duplicated or silently converted. No schema-dependent action has been enabled to bypass this blocker.

## Read-only reconciliation improvements

`TournamentCustodyDiagnostics.inspect` reuses Task 04C's guarded read transaction, current JWT/session authentication, administrator permission and all four SQLite trigger families. It checks:

- Policy/pool identity, inactive/non-spendable/zero-money invariants and unresolved token policy.
- Fee reference → obligation → registration → eligibility → owner consent, exact policy price, original tournament/player, current owner/wallet and timing.
- Original Task 04B POSTED fee operation, receipt and stored audit/maker-checker consistency, without treating it as settlement or a custody transfer.
- Scoped wallet sequence, exact ledger arithmetic/current balance and legacy activity requiring review.
- Missing, duplicate or conflicting funding identities; missing independent settlement evidence remains an explicit activation blocker.
- Original fee principal caps for review requests, missing parents and malformed values. Review headroom is not a real reservation or posted refund.
- Stale results/approvals, superseded schedules, malformed or non-exact hypothetical allocations and unexpected operations/ledger keys. Superseded schedules do not inflate the current hypothetical total.

The report separates INTEGRITY issues from ACTIVATION_BLOCKER diagnostics; `financial_activation_enabled` is always false and no active custody account ID is fabricated. Inaccessible or altered integrity protections raise a fail-closed error rather than silently continuing. No balance is repaired and no financial operation is created.

## Tests added and coverage

There are **25 dedicated Task 04D tests** in `tests/test_custody_contracts.py` (12) and `tests/test_custody_diagnostics.py` (13), plus the unchanged assertions and additional deterministic boundary assertion in the existing authentication test. All 323 previous backend tests and 33 frontend tests are retained; final collection is **348 backend tests**.

Coverage includes valid/invalid accounting and transfer structures, circular offsets, normal-balance reductions, classification/scope, positive exact BWP/thebe, available balances, UUID/line/transaction/semantic/key conflicts, consent/eligibility/owner binding, settlement replay/transition/reversal/chargeback/staleness/binding/ownership rejection, fail-closed verifier, refund principal/applicant/reason/approval/retry checks, explicit prize beneficiaries and zero/odd-thebe allocations for one/two/three winners, stale results, real diagnostic authentication/RBAC, malformed/null/missing references, ownership/ledger drift, duplicate reference projections, trigger removal/replacement, superseded schedules, unexpected operation keys, HTTP financial denial and original-database preservation.

Read-only proof uses SQL instrumentation rejecting DML/DDL/BEGIN IMMEDIATE and complete before/after database row snapshots. Corruption experiments drop and restore exact guards only on disposable fixtures; no test relaxes a production constraint or warning policy.

## Actual verification results

| Verification | Result |
|---|---|
| Fresh Python 3.11.15 strict full pytest | Exit 0; **348 passed**, 0 failed/errors/skips, 0 warnings; **1440.57s (24m00s)** |
| Fresh Python 3.12.3 strict full pytest | Exit 0; **348 passed**, 0 failed/errors/skips, 0 warnings; **1183.13s (19m43s)** |
| Focused contracts (initial and final hardened) | 12 passed; final hardened run 15.84s |
| Initial diagnostic subset | 10 passed, 1 deselected (explicit targeted selection); not a complete suite |
| Focused contracts + diagnostics before extra null test | 24 passed in 49.52s |
| Extra null-reference regression | 1 passed in 4.01s, warnings as errors |
| Deterministic rate-limit test on both Python versions | Both passed; original eleven-request assertions retained plus reset assertion |
| Runtime dependency consistency | Fresh dev environments `pip check` passed on both versions; runtime-only Python 3.12 also passed |
| Runtime startup / preserved API contract | Both dev environments and runtime-only Python 3.12 passed strict imported-module, migrated startup, health and unauthenticated-denial checks; OpenAPI snapshot unchanged |
| Migration / ORM / SQLite triggers | Both Python versions passed fresh upgrade, one-head check, empty downgrade/re-upgrade, ORM consistency and trigger checks; disposable copy preserved all original rows/values |
| Black | Both versions passed; 72 Python files unchanged after formatting |
| Bandit 1.9.4 | Passed; no findings |
| pip-audit 2.10.1, complete resolved external dev environment | No known vulnerabilities found after network-enabled retry |
| npm ci | Passed on outside-sandbox retry; no lockfile/dependency changes |
| Frontend Jest | 5 suites, **33 passed**, 0 failed; 9.994s |
| TypeScript typecheck | Passed |
| Production build | Passed; 104 modules; dist/index.html, CSS 1.44 kB, JS 241.69 kB; 1.64s |
| npm audit | Exit 1: **2 moderate**, 0 high/critical; unresolved Router package entries |
| actionlint 1.7.7 | Passed; workflow unchanged |
| git diff --check | Passed at checkpoints; final check recorded below |
| Original database checksum | Unchanged at checkpoints; final proof recorded below |

Full-suite commands use `timeout 2700 /tmp/snooker-04d-final/py311/bin/python -m pytest -q -W error --basetemp /tmp/snooker-04d-final/final-tests311` and the corresponding py312/final-tests312 command. Migration verification uses `python -m scripts.verify_migrations --existing-copy-from snooker.db`: the source is backed up via read-only access; adoption stamps/upgrades affect only a new disposable copy. Runtime checks use `python -W error -m scripts.verify_dependency_environment`, plus `--runtime-only` in the separate runtime environment. Security tools are isolated and pinned through requirements-security.txt. The final Python source/test/migration/script manifest is checked before report completion.

### Failed/interrupted checks, accurately retained

Sandbox dependency and interpreter downloads failed DNS access; authorised outside-sandbox retries succeeded. The initial scanner installation reported a resolver conflict after index DNS failures; the same unchanged pinned requirements installed successfully with network access. Sandbox npm ci failed esbuild execution (EPERM); the outside-sandbox clean install/check chain passed. Sandbox pip-audit/npm audit failed DNS access; network-enabled scans produced the outcomes above. No vulnerability ignore or dependency upgrade was introduced.

Early full runs were intentionally interrupted to add null-reference and account-validation hardening; these are not passes. The first pair stopped with 38/24 tests passed and exit 2. A later interruption produced a pytest fixture-cleanup KeyError on Python 3.12 (exit 1) and 66 completed tests on Python 3.11 (exit 2), not a completed regression result. A subsequent Python 3.12 run observed the real minute-boundary rate-limit test failure (`401 != 429`; 59 passed/1 failed before interruption); Python 3.11 had 38 passed before interruption. Their partial results are superseded by the successful completed final runs recorded above. No installed third-party package was patched.

Remaining npm advisories are [GHSA-wrjc-x8rr-h8h6](https://github.com/advisories/GHSA-wrjc-x8rr-h8h6) and [GHSA-337j-9hxr-rhxg](https://github.com/advisories/GHSA-337j-9hxr-rhxg). npm proposes a major Router upgrade to 7.18.7. No unrelated frontend upgrade was performed. Existing CI scanners remain advisory, not blocking security gates. Baseline hosted CI success is not a hosted verification of this uncommitted implementation.

## Outstanding policy decisions and limitations

- Token definition, unit/value, ownership, recipients, custody, rounding, accounting and reversal/redemption rules remain unapproved. The approved funded-pool basis/deduction direction is preserved, not reopened or executed.
- Refund percentages, player withdrawal, late cancellation, administrative/provider charges, chargebacks, loss allocation and recovery are unresolved. No automatic refund eligibility or amount selection exists.
- Legal custodian ownership, segregated backing, authentic external settlement evidence and reconciliation/hold requirements remain unresolved. A generic posted debit or proposal digest proves none of them.
- Actual balanced accounting, persistent uniqueness, reservation concurrency and provider/cash reconciliation cannot be certified because no such schema/poster is authorised. SQLite serialises writers; a PostgreSQL locking/trigger port requires independent approval.
- Read-only diagnostics cover available Task 04A/B/C records and fail closed on integrity guard changes; they cannot prove external settlement or replace an independently reviewed complete financial reconciliation system. Database-owner privileges can defeat protections; least-privilege deployment and audit retention require review.
- Standings/bracket completeness beyond recorded matches, tie/disqualification policies and post-payout correction/recovery remain future approval items. No result completion or proposal triggers a payment.

## Financial activation restrictions

No active transfer, ledger posting, custody/pool credit, financial HTTP route, provider integration, refund/reversal, prize payout or token mint/deduction/reservation is introduced. Existing JWT/RBAC, maker/checker, trusted evidence and legacy rules remain intact. No original financial record is changed, labelled BWP or adopted. No commit, push or merge is performed.

## Files and recommended next phase

Preserved/updated: `.gitignore`, both custody Python drafts and all five requested architecture/policy/checklist documents. Added dedicated contract/diagnostic tests and this report. README links the safe foundation. The only existing test change is deterministic time and an added boundary assertion; no old assertion was removed. No model, route, financial posting service, historical migration, dependency lock or workflow was changed.

Next: review these non-operational contracts and diagnostics with security, accounting and business owners; settle the documented policy questions and design a separately approved additive journal/custody/settlement schema and reconciliation/adoption procedure. Approval to implement that schema or an active poster is **not** implied by completing Phase 1. No production financial activation is recommended.

## Final preservation evidence and Git status

Final checks completed after both full suites:

- Original SHA-256 before and after: `7de882a4d5bf8f194c5f31f4aabbaed1178879bc7798f58efb7b3ad8205b28fa` — identical. No migration, stamp, seed, replacement or financial operation affected the original database.
- All **75** Python implementation/test/migration/script files match the final pre-run source manifest, and the file inventory is unchanged.
- Historical migrations unchanged; head remains `j20261120tv1`; no new schema/model or migration.
- `git diff --check`: exit 0; actionlint: exit 0. No application server was left running; tests used scoped in-process clients and disposable database/ASGI lifespans.
- No commit, push or merge. Branch/HEAD remain `feature/tournament-financial-custody` / `2a9b3bd`.

Final source fingerprints:

```text
57c959c3d4d6b0087e0ebc2e0eb9cf5957d431383bb5be4575f38f78c6365acc  app/tournament_custody_contracts.py
9fbfde553201ca86801fb78fffb90774c3af09fc8639e1db66301202fc4ddc49  app/services/tournament_custody.py
335c025cdfa2766280520dde9841b39fce75bd63c1bb59276e9f80a7db7e8f19  tests/test_custody_contracts.py
319c2616746c14cb5f053431d2189659b0a561dc2e8f00a5b3f5e77fe70e9812  tests/test_custody_diagnostics.py
748173cd84390d62ffcae8457ef7189c552e0ff6bfed30d1d59bd3648b4f4a89  tests/test_authentication.py
```

Complete `git status --short` (13 paths, including preserved drafts):

```text
 M .gitignore
 M README.md
 M tests/test_authentication.py
?? app/services/tournament_custody.py
?? app/tournament_custody_contracts.py
?? docs/tournament-custody-architecture.md
?? docs/tournament-financial-activation-checklist.md
?? docs/tournament-refund-policy-questions.md
?? docs/tournament-settlement-contract.md
?? docs/tournament-token-policy-questions.md
?? results/task04d_phase1_report.md
?? tests/test_custody_contracts.py
?? tests/test_custody_diagnostics.py
```

Ready for review of the non-operational Phase 1 foundation. **Not ready or authorised for financial activation.** The remaining policy, custody/backing, provider verification, additive schema, reconciliation and security decisions require separate approval.

## Task 04D.1-CI-FIX — hosted CI corrective action (2026-11-30)

### Historical failure and confirmed root cause

Baseline: branch `feature/tournament-financial-custody`, commit `1fff5b1`, migration head `j20261120tv1`. The preceding Phase 1 results above are retained as actual local results, not rewritten as hosted success.

GitHub Actions run [46378359355](https://github.com/KopanoKaasNielsen/snooker-tournaments-hybrid/actions/runs/46378359355) failed as follows:

- Python 3.12.16: **1 failed, 347 passed in 68.69s**. `tests/test_custody_diagnostics.py::test_original_database_is_preserved_by_readonly_diagnostics` attempted `hashlib.sha256(source.read_bytes())` at line 311, where source was the ignored repository-root `snooker.db`. The exact failure was `FileNotFoundError: [Errno 2] No such file or directory: '/home/runner/work/snooker-tournaments-hybrid/snooker-tournaments-hybrid/snooker.db'`.
- Python 3.11.18: the job was **cancelled during pytest**, after a failure marker at the same collected test position. Cancellation prevented its traceback and final summary. This is consistent with matrix fail-fast after the Python 3.12 failure; it must not be reported as a completed independent failed suite.
- Frontend passed. Subsequent dedicated backend migration/ORM, Black and scanner steps were skipped. Earlier runtime dependency, disposable migrated-startup and API-contract checks did run and pass.

Complete job logs were retrieved using GitHub CLI (`gh api .../actions/jobs/141711198659/logs` and `.../141711198838/logs`). The 75 committed Python source/test/migration/script files exactly matched the prior locally verified manifest. All 56 installed distribution versions recorded by the hosted logs matched the local verified environments. Hosted Ubuntu 26.04 and Python patch versions differed from WSL Ubuntu 24.04.3 / Python 3.11.15 and 3.12.3; the filesystem precondition, not dependency drift or interpreter version, explains the failure.

The test I added incorrectly required untracked local data. `.gitignore` correctly excludes database files and was not changed. The prior local 348-test passes had the private database present, so they did not expose the portability defect. Investigation reproduced the unchanged test in an isolated committed-source export without `snooker.db`: Python 3.11.15 failed with the same FileNotFoundError in 3.94s, and Python 3.12.3 in 3.31s. The existing report-only working-tree modification merely removed a trailing blank line.

### Correction and preservation assertions

Only `tests/test_custody_diagnostics.py` and this report are changed. No production service, dependency/lockfile, workflow, ignore rule or migration was modified. No existing test was removed or skipped; total backend collection remains 348.

The preserved test ID now uses a `preservation_database` fixture built on the existing v1/ops fixtures. Setup creates synthetic active users/sessions, BWP wallets, a tournament policy/pool/registration/fee obligation, two test-only financial operations/ledger receipts, fee provenance, a partial-refund **review** and a sponsorship **review**. These are isolated virtual fixture records; no real payment, refund or custody credit is performed and no original application rows are copied.

All setup service transactions finish before evidence capture. Source pooled handles are disposed, then SQLite backup copies the prepared synthetic schema, committed rows and integrity triggers into another database under pytest tmp_path. Backup includes any committed WAL content; the isolated copy is normalised to DELETE journal mode with all setup handles closed before baseline evidence. Integrity and foreign-key checks must pass. Diagnostics connect to that exact copied database using SQLite URI `mode=ro`.

The test retains and strengthens the preservation objectives:

- Main-file SHA-256 before/after, plus presence/hash evidence for `-wal`, `-shm` and `-journal` sidecars. No sidecar may silently contain omitted changes.
- Complete application-table snapshots before/after, including operations, ledger entries, audit, wallets, pools, registrations and review records.
- SQL instrumentation permits only read statements and a deferred BEGIN: no DML, DDL, CTE writes, mutating PRAGMA, ATTACH or BEGIN IMMEDIATE. The connection is read-only independently of this instrumentation.
- Explicit non-spendable pool state and zero cleared/spendable balances before/after; operation/ledger counts and all row values remain unchanged.
- Real authenticated administrator diagnostics, representative observed debit/review amounts, no custody account ID and `financial_activation_enabled=false`.
- Diagnostic connections are closed/disposed before final snapshot/file comparisons, making journal lifecycle and byte-level assertions deterministic.

The original development `snooker.db` checksum is checked separately. It is never used as a unit-test fixture, exported, moved, renamed, replaced, migrated, stamped, seeded, uploaded or committed.

### Clean-source export and verification environment

A disposable canonical export and two independent backend source copies were created under `/tmp/snooker-04d-ci-fix-46378359355-4xljjsxa`. They contain the committed application/tests/configuration plus the approved corrected test. All 166 exported source/configuration files were fingerprinted. The exports contain no root `snooker.db`, SQLite application data, node_modules or manual environment. Historical tracked virtual-environment/secret/generated files (including `.env`, `venv`, coverage and old diagnostic outputs) were excluded rather than copied or inspected; repository versions were not modified.

Previously verified external Python environments were reused only after their interpreter versions, all 56 distribution versions and pip dependency consistency were re-established. Each full backend run uses a separate source directory and pre-created RUNNER_TEMP, matching hosted isolation, with `CI=true`, `GITHUB_ACTIONS=true`, external interpreter PATH and this exact pytest command:

```bash
python -m pytest -q -W error --basetemp "$RUNNER_TEMP/pytest"
```

No test-selection or warning suppression flag is used in the full runs. Code in the exports is frozen during regression verification. Targeted checks explicitly select the corrected test; their counts are not described as a full-suite result.

### Corrective verification results

| Check | Actual result |
|---|---|
| Corrected targeted preservation test, Python 3.11 clean export | **1 passed**, 6.47s; strict warnings |
| Corrected targeted preservation test, Python 3.12 clean export | **1 passed**, 6.05s; strict warnings |
| Full clean-export Python 3.11 strict suite | Exit 0; **348 passed**, 0 failed/errors/skips/warnings; **1848.53s (30m48s)** |
| Full clean-export Python 3.12 strict suite | Exit 0; **348 passed**, 0 failed/errors/skips/warnings; **1356.11s (22m36s)** |
| Runtime dependency verification | Both reused external environments: all 56 distributions match verified pins; pip check passed. Separate runtime-only Python 3.12 passed too. |
| API contract and migrated startup | Passed on Python 3.11, Python 3.12 and runtime-only Python 3.12 from the clean export; reviewed OpenAPI snapshot unchanged. |
| Fresh migrations, ORM and SQLite integrity triggers | Passed on both versions: one head j20261120tv1, fresh upgrade, ORM consistency, empty downgrade/re-upgrade and all trigger-family checks. |
| Black | Passed on both versions; 72 files unchanged. |
| Bandit / pip-audit | Bandit 1.9.4 exit 0, no findings; pip-audit 2.10.1 exit 0, no known vulnerabilities in the resolved dependency graph. |
| npm ci / frontend tests / typecheck / production build | All passed from clean export; 33 tests / 5 suites, 9.903s; 104-module build in 2.25s, dist/index.html and assets generated. |
| npm audit | Exit 1 for 2 moderate Router package entries; 0 high/critical. No unrelated major upgrade performed. |
| actionlint | actionlint 1.7.7 exit 0 on unchanged exported workflow. |
| Original database checksum / export absence / source fingerprints | Passed: original checksum unchanged; neither backend export created a root database; all 166 frozen source/configuration hashes match in each export; corrected test matches repository. |
| Git diff / final changed-file inventory | Passed: git diff --check exit 0; exactly the two authorised files modified; one final newline, no trailing blank line. |

Initial targeted export attempts failed before fixture setup because my harness omitted the parent RUNNER_TEMP directory expected to exist on GitHub-hosted runners. After creating that temporary directory, both unchanged corrected tests passed. This was a harness setup error, not a test assertion failure or a reason to change application code. Sandbox npm ci later failed esbuild execution, and sandbox vulnerability scans failed DNS; authorised outside-sandbox retries were used. Final command results and remaining advisories are recorded above only after completion. Both completed corrective full suites passed; no interrupted run or setup-error attempt was treated as a pass.

### Recommendation and activation restrictions

The corrective change removes the production-file dependency without weakening the preservation assertions. After successful clean-export regressions it is suitable for review and separately authorised commit/push, followed by a new hosted CI run. The old failed hosted run is not replaced by local success and no new hosted pass is claimed. All existing financial activation restrictions and unresolved token, custody/backing, settlement, refund and payout policies remain unchanged.

### Corrective final evidence, Git status and diff statistics

Final corrective verification completed on 2026-11-30. Both full strict clean-export suites passed all **348 tests**, and all **33 frontend tests** passed. No suite was skipped, shortened or run with warning suppression. No correction-specific full regression run was interrupted.

Original development database SHA-256 before and after:

```text
7de882a4d5bf8f194c5f31f4aabbaed1178879bc7798f58efb7b3ad8205b28fa
```

Each backend source export remains free of root `snooker.db` and local `.env`, and all **166** exported input file hashes remain unchanged. The corrected test is byte-identical in the repository and both tested exports. The exported app/services, migrations, dependencies, lockfile, CI workflow and ignore rules remain unchanged from the committed baseline. No original application data was exported.

Corrected test SHA-256: `14dda5a5d66d371ba0fe79ff645fa18bf500b64407c7ac533e786ed4ded100fb`.

Final branch/HEAD: `feature/tournament-financial-custody` / `1fff5b1`. Migration head remains `j20261120tv1`. Complete final Git status:

```text
 M results/task04d_phase1_report.md
 M tests/test_custody_diagnostics.py
```

Final diff statistics:

```text
 results/task04d_phase1_report.md  | 102 +++++++++++++++++++++++++++++++++++
 tests/test_custody_diagnostics.py | 110 +++++++++++++++++++++++++++++++++++---
 2 files changed, 206 insertions(+), 6 deletions(-)
```

The report ends with one newline and no trailing blank line. No commit, push or merge was performed; no new hosted CI pass is claimed. The fix is ready for review and separate approval to commit/push, after which hosted verification must be repeated. Financial activation remains unauthorised.
