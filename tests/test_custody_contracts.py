"""Task 04D pure proposals; none can authorise or execute a financial operation."""

from dataclasses import replace, FrozenInstanceError
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from app import tournament_custody_contracts as c
from app.time import utc_now
from app.money import InvalidMoney
from app.payment_verification import VerificationUnavailable
from app.tournament_prize_preview import PreviewWinner, allocate_preview


def uid():
    return str(uuid4())


D = "a" * 64


def account(kind, owner=None, policy=None, pool=None):
    return c.AccountSpec(uid(), kind, "BWP", owner, policy, pool)


def approval():
    return c.ApprovalSpec(uid(), 7, 8, D, D)


def signed(spec):
    digest = c.proposal_fingerprint(spec)
    return replace(
        spec,
        approval=replace(spec.approval, proposal_digest=digest, approved_digest=digest),
    )


def evidence(source, policy, pool):
    now = utc_now()
    binding = c.SettlementBinding(
        uid(), uid(), policy, pool, D, source.cleared_available_minor, "BWP", D
    )
    observation = c.SettlementObservationSpec(
        binding,
        "hypothetical-provider",
        c.SettlementState.SETTLED,
        4,
        D,
        "b" * 64,
        "c" * 64,
        now,
        now,
    )
    return c.FundingEvidenceSpec(
        source.account.account_id,
        source.snapshot_digest,
        source.cleared_available_minor,
        observation,
    )


def fee():
    policy, pool, reg, obligation, eligibility, consent = (uid() for _ in range(6))
    src = account(c.AccountKind.PLAYER_FUNDS, 1)
    dst = account(c.AccountKind.TOURNAMENT_CUSTODY, policy=policy, pool=pool)
    balance = c.BalanceSpec(src, 200, 50, 150, D)
    journal = c.JournalSpec(
        uid(),
        uid(),
        f"fee:{c.VERSION}:{policy}:{reg}:{obligation}",
        "BWP",
        (c.LineSpec(src, c.Side.DEBIT, 100), c.LineSpec(dst, c.Side.CREDIT, 100)),
    )
    consent_binding = c.ConsentSpec(
        consent, 1, policy, pool, reg, obligation, eligibility, 100, "BWP"
    )
    return signed(
        c.FeeSpec(
            journal,
            policy,
            pool,
            reg,
            obligation,
            eligibility,
            1,
            consent,
            1,
            100,
            100,
            "PENDING_PAID",
            balance,
            approval(),
            consent_binding,
            evidence(balance, policy, pool),
        )
    )


def refund():
    f = fee()
    src = f.journal.lines[1].account
    dst = account(c.AccountKind.REFUND_LIABILITY, 1, f.policy_id, f.pool_id)
    balance = c.BalanceSpec(src, 100, 0, 100, D)
    transaction = uid()
    receipt = uid()
    journal = c.JournalSpec(
        transaction,
        uid(),
        f"refund:{receipt}:{transaction}",
        "BWP",
        (c.LineSpec(src, c.Side.DEBIT, 40), c.LineSpec(dst, c.Side.CREDIT, 40)),
    )
    original = c.OriginalFeeSpec(
        f.journal.transaction_id,
        receipt,
        f.policy_id,
        f.pool_id,
        f.registration_id,
        f.obligation_id,
        1,
        10,
        f.source.account.account_id,
        100,
        D,
    )
    return signed(
        c.RefundSpec(
            journal,
            receipt,
            f.policy_id,
            f.pool_id,
            f.registration_id,
            1,
            "ORGANISER_CANCELLED_BEFORE_START",
            100,
            20,
            30,
            40,
            balance,
            approval(),
            1,
            original,
            evidence(balance, f.policy_id, f.pool_id),
        )
    )


def prize(n=3, amount=101):
    policy, pool, revision, schedule = (uid() for _ in range(4))
    src = account(c.AccountKind.TOURNAMENT_CUSTODY, policy=policy, pool=pool)
    balance = c.BalanceSpec(src, 200, 0, 200, D)
    winners = tuple(PreviewWinner(i, i) for i in range(1, n + 1))
    shares = allocate_preview(amount, winners, currency="BWP").shares
    bindings = []
    eligible = []
    for share in shares:
        owner = 100 + share.player_id
        dest = account(c.AccountKind.PLAYER_FUNDS, owner)
        payable = account(c.AccountKind.PRIZE_LIABILITY, owner, policy, pool)
        eligible.append(
            c.EligibleBeneficiarySpec(share.player_id, owner, dest.account_id)
        )
        bindings.append(
            c.PrizeAllocationSpec(
                1,
                policy,
                pool,
                revision,
                share.position,
                share.player_id,
                owner,
                dest,
                payable,
                uid(),
                share.amount_minor,
            )
        )
    lines = (c.LineSpec(src, c.Side.DEBIT, amount),) + tuple(
        c.LineSpec(b.liability_account, c.Side.CREDIT, b.amount_minor)
        for b in bindings
        if b.amount_minor
    )
    journal = c.JournalSpec(uid(), uid(), f"prize:{schedule}:{revision}", "BWP", lines)
    return signed(
        c.PrizeSpec(
            journal,
            1,
            schedule,
            revision,
            revision,
            D,
            D,
            policy,
            pool,
            winners,
            (7,),
            tuple(eligible),
            tuple(bindings),
            amount,
            balance,
            approval(),
            evidence(balance, policy, pool),
        )
    )


def test_valid_specs_are_frozen_nonpostable_and_never_financially_ready():
    for spec, inspect in (
        (fee(), c.inspect_fee),
        (refund(), c.inspect_refund),
        (prize(), c.inspect_prize),
    ):
        review = inspect(spec)
        assert review.structurally_consistent, review.structural_issues
        assert not spec.postable and not spec.journal.postable and not review.postable
        assert "PROPOSAL_IS_NOT_AUTHORIZATION" in review.activation_blockers
        with pytest.raises(FrozenInstanceError):
            spec.postable = True
        with pytest.raises(TypeError):
            c.Review(postable=True)


def test_balanced_accounting_is_distinct_from_invalid_offset_transfer():
    f = fee()
    a, b = [l.account for l in f.journal.lines]
    offset = replace(
        f.journal,
        lines=tuple(
            c.LineSpec(x, side, 10)
            for x in (a, b)
            for side in (c.Side.DEBIT, c.Side.CREDIT)
        ),
    )
    assert c.inspect_journal(offset, transfer=False).structurally_consistent
    result = c.inspect_journal(offset)
    assert (
        "CIRCULAR_OR_OFFSETTING_TRANSFER" in result.structural_issues
        and not result.postable
    )
    single = replace(
        f.journal,
        lines=(c.LineSpec(a, c.Side.DEBIT, 100), c.LineSpec(a, c.Side.CREDIT, 100)),
    )
    assert (
        "DISTINCT_AUTHORIZED_ACCOUNTS_REQUIRED"
        in c.inspect_journal(single).structural_issues
    )


def test_journal_balance_line_ids_classification_scope_and_availability():
    f = fee()
    j = f.journal
    bad = replace(j, lines=(j.lines[0], replace(j.lines[1], amount_minor=99)))
    assert "UNBALANCED_JOURNAL" in c.inspect_journal(bad).structural_issues
    bad = replace(
        j, lines=(j.lines[0], replace(j.lines[1], line_id=j.lines[0].line_id))
    )
    assert "DUPLICATE_LINE_IDENTITY" in c.inspect_journal(bad).structural_issues
    asset = account(c.AccountKind.CLEARED_CASH)
    bad = replace(j, lines=(replace(j.lines[0], account=asset), j.lines[1]))
    assert (
        "INVALID_TRANSFER_ACCOUNT_CLASSIFICATION"
        in c.inspect_journal(bad).structural_issues
    )
    assert c.inspect_journal(bad, transfer=False).structurally_consistent
    other = account(c.AccountKind.REFUND_LIABILITY, 1, uid(), uid())
    bad = replace(
        j,
        lines=(
            replace(j.lines[0], account=j.lines[1].account),
            replace(j.lines[1], account=other),
        ),
    )
    assert "TOURNAMENT_SCOPE_CONFLICT" in c.inspect_journal(bad).structural_issues
    assert (
        "INSUFFICIENT_CLEARED_AVAILABLE_FUNDS"
        in c.inspect_journal(
            j, balances=(replace(f.source, cleared_available_minor=99),)
        ).structural_issues
    )

    asset = account(c.AccountKind.CLEARED_CASH)
    payable = account(c.AccountKind.REFUND_LIABILITY, 1, f.policy_id, f.pool_id)
    cash_out = replace(
        j,
        lines=(
            c.LineSpec(payable, c.Side.DEBIT, 100),
            c.LineSpec(asset, c.Side.CREDIT, 100),
        ),
    )
    available = c.BalanceSpec(asset, 100, 0, 50, D)
    assert (
        "INSUFFICIENT_CLEARED_AVAILABLE_FUNDS"
        in c.inspect_journal(cash_out, balances=(available,)).structural_issues
    )
    cash_in = replace(
        j,
        lines=(
            c.LineSpec(asset, c.Side.DEBIT, 100),
            c.LineSpec(f.source.account, c.Side.CREDIT, 100),
        ),
    )
    assert c.inspect_journal(
        cash_in, transfer=False, balances=(c.BalanceSpec(asset, 0, 0, 0, D),)
    ).structurally_consistent


def test_exact_money_currency_uuid_and_scope_validation():
    f = fee()
    for bad in (True, -1, 0, 1.5, Decimal("1.00"), 9_000_000_000_000_001):
        with pytest.raises(InvalidMoney):
            c.LineSpec(f.source.account, c.Side.DEBIT, bad)
    with pytest.raises(InvalidMoney):
        replace(f.source.account, currency="USD")
    with pytest.raises(ValueError):
        replace(f.source.account, account_id="not-a-uuid")
    with pytest.raises(ValueError):
        replace(f.source, reserved_minor=201)
    with pytest.raises(ValueError):
        replace(f.journal.lines[1].account, account_id=f.pool_id)
    unsettled = account(c.AccountKind.EXTERNAL_UNSETTLED)
    with pytest.raises(ValueError):
        c.BalanceSpec(unsettled, 100, 0, 1, D)


def test_duplicate_transaction_semantics_and_conflicting_keys():
    j = fee().journal
    assert c.inspect_journal(j, known=(j,)).structurally_consistent
    changed = replace(j, idempotency_key=uid())
    assert (
        "DUPLICATE_TRANSACTION_IDENTITY"
        in c.inspect_journal(changed, known=(j,)).structural_issues
    )
    changed = replace(j, transaction_id=uid())
    issues = c.inspect_journal(changed, known=(j,)).structural_issues
    assert "IDEMPOTENCY_CONFLICT" in issues and "DUPLICATE_SEMANTIC_IDENTITY" in issues
    assert (
        "REUSED_JOURNAL_LINE_IDENTITY"
        in c.inspect_journal(
            replace(
                j,
                transaction_id=uid(),
                idempotency_key=uid(),
                semantic_identity="different",
            ),
            known=(j,),
        ).structural_issues
    )
    assert c.inspect_retry(j, j).structurally_consistent
    assert "IDEMPOTENCY_CONFLICT" in c.inspect_retry(changed, j).structural_issues


def test_fee_full_amount_owner_consent_eligibility_and_waiver_binding():
    f = fee()
    for field, value, code in (
        ("requested_minor", 99, "FULL_FEE_REQUIRED"),
        ("consenting_owner_id", 2, "OWNER_CONSENT_REQUIRED"),
        ("owner_id", 2, "WALLET_OWNERSHIP_MISMATCH"),
        ("registration_state", "WAIVED", "PAID_V1_REGISTRATION_REQUIRED"),
        ("registration_state", "FREE", "PAID_V1_REGISTRATION_REQUIRED"),
        ("consent", None, "CONSENT_BINDING_MISSING"),
        ("eligibility_id", uid(), "CONSENT_BINDING_MISMATCH"),
        ("registration_id", uid(), "CONSENT_BINDING_MISMATCH"),
    ):
        assert (
            code
            in c.inspect_fee(signed(replace(f, **{field: value}))).structural_issues
        )
    assert (
        "INDEPENDENT_APPROVAL_REQUIRED"
        in c.inspect_fee(
            signed(replace(f, approval=replace(f.approval, approver_id=1)))
        ).structural_issues
    )
    assert (
        "PROPOSAL_DIGEST_MISMATCH"
        in c.inspect_fee(replace(f, requested_minor=99)).structural_issues
    )


def test_missing_changed_unsettled_and_stale_funding_cannot_pass_shape_review():
    f = fee()
    e = f.funding
    variants = (
        (None, "FUNDING_EVIDENCE_MISSING"),
        (replace(e, source_account_id=uid()), "FUNDING_SNAPSHOT_MISMATCH"),
        (replace(e, eligible_minor=99), "FUNDING_AMOUNT_MISMATCH"),
        (
            replace(
                e, settlement=replace(e.settlement, state=c.SettlementState.CONFIRMED)
            ),
            "SETTLEMENT_NOT_SETTLED",
        ),
        (
            replace(
                e,
                settlement=replace(
                    e.settlement, binding=replace(e.settlement.binding, pool_id=uid())
                ),
            ),
            "FUNDING_SETTLEMENT_SCOPE_MISMATCH",
        ),
        (
            replace(
                e,
                settlement=replace(
                    e.settlement, checked_at=utc_now() - timedelta(hours=1)
                ),
            ),
            "SETTLEMENT_TIME_INVALID_OR_STALE",
        ),
    )
    for value, code in variants:
        assert (
            code in c.inspect_fee(signed(replace(f, funding=value))).structural_issues
        )


def test_settlement_sequence_transitions_replay_reversal_and_chargeback():
    binding = fee().funding.settlement.binding
    now = utc_now()
    previous = None
    seen = []
    for number, state in enumerate(
        (
            c.SettlementState.REQUESTED,
            c.SettlementState.PENDING,
            c.SettlementState.CONFIRMED,
            c.SettlementState.SETTLED,
            c.SettlementState.CHARGED_BACK,
        ),
        1,
    ):
        observation = c.SettlementObservationSpec(
            binding,
            "proposal",
            state,
            number,
            f"{number:064x}",
            D,
            previous.event_digest if previous else None,
            now,
            now,
        )
        review = c.inspect_observation(
            binding, observation, now=now, previous=previous, seen=tuple(seen)
        )
        assert review.structurally_consistent and not review.postable
        seen.append(observation)
        previous = observation
    assert c.inspect_observation(
        binding, previous, now=now, previous=previous, seen=tuple(seen)
    ).structurally_consistent
    assert (
        "SUPERSEDED_SETTLEMENT_REPLAY"
        in c.inspect_observation(
            binding, seen[1], now=now, previous=previous, seen=tuple(seen)
        ).structural_issues
    )
    assert (
        "SETTLEMENT_TRANSITION_INVALID"
        in c.inspect_observation(
            binding,
            replace(
                previous,
                state=c.SettlementState.SETTLED,
                sequence=6,
                event_digest="f" * 64,
                previous_event_digest=previous.event_digest,
            ),
            now=now,
            previous=previous,
        ).structural_issues
    )
    reversal = replace(
        seen[3],
        state=c.SettlementState.REVERSED,
        sequence=5,
        event_digest="e" * 64,
        previous_event_digest=seen[3].event_digest,
    )
    assert c.inspect_observation(
        binding, reversal, now=now, previous=seen[3]
    ).structurally_consistent


def test_settlement_rejects_event_conflicts_wrong_binding_staleness_and_ownership():
    base = fee().funding.settlement
    binding = base.binding
    now = utc_now()
    for field, value in (
        ("operation_id", uid()),
        ("payment_id", uid()),
        ("amount_minor", 1),
        ("beneficiary_account_digest", "e" * 64),
        ("custodian_identity_digest", "e" * 64),
    ):
        changed = replace(base, binding=replace(binding, **{field: value}))
        assert (
            "SETTLEMENT_BINDING_MISMATCH"
            in c.inspect_observation(
                binding, changed, now=now, previous=base
            ).structural_issues
        )
    assert (
        "SETTLEMENT_EVENT_REUSE_CONFLICT"
        in c.inspect_observation(
            binding,
            replace(base, payload_digest="e" * 64),
            now=now,
            previous=base,
            seen=(base,),
        ).structural_issues
    )
    assert (
        "SETTLEMENT_TIME_INVALID_OR_STALE"
        in c.inspect_observation(
            binding, base, now=now + timedelta(hours=1), previous=base
        ).structural_issues
    )
    assert (
        "MISSING_INITIAL_OBSERVATION"
        in c.inspect_observation(binding, base, now=now).structural_issues
    )
    with pytest.raises(InvalidMoney):
        replace(binding, currency="ZAR")
    with pytest.raises(VerificationUnavailable):
        c.UnavailableSettlementVerifier().verify(binding, "client-says-settled")


def test_refund_explicit_principal_caps_owner_reason_and_independent_approval():
    r = refund()
    assert r.remaining_principal_minor == 50
    for fields, code in (
        ({"requested_minor": 51}, "REFUND_PRINCIPAL_EXCEEDED"),
        ({"posted_refunds_minor": 101}, "REFUND_PRINCIPAL_EXCEEDED"),
        ({"applicant_id": 2}, "REFUND_APPLICANT_OWNERSHIP_MISMATCH"),
        ({"original_fee": None}, "ORIGINAL_BALANCED_FEE_MISSING"),
        ({"original_fee_receipt_id": uid()}, "ORIGINAL_FEE_BINDING_MISMATCH"),
        ({"funding": None}, "FUNDING_EVIDENCE_MISSING"),
        (
            {"approval": replace(r.approval, approver_id=r.approval.maker_id)},
            "INDEPENDENT_APPROVAL_REQUIRED",
        ),
    ):
        assert code in c.inspect_refund(signed(replace(r, **fields))).structural_issues
    with pytest.raises(ValueError):
        replace(r, reason_code="")
    for changed in (
        replace(r, reason_code="PLAYER_WITHDRAWAL_UNRESOLVED"),
        replace(r, requested_minor=30),
    ):
        assert (
            "IDEMPOTENCY_CONFLICT"
            in c.inspect_proposal_retry(changed, r).structural_issues
        )
    assert c.inspect_proposal_retry(r, r).structurally_consistent


def test_prize_bindings_are_order_independent_exact_and_nonpostable():
    for n in (1, 2, 3):
        for amount in (1, 5, 101):
            p = prize(n, amount)
            result = c.inspect_prize(p)
            assert result.structurally_consistent, result.structural_issues
            reversed_spec = signed(
                replace(
                    p,
                    allocations=tuple(reversed(p.allocations)),
                    winners=tuple(reversed(p.winners)),
                )
            )
            assert c.inspect_prize(reversed_spec).structurally_consistent
            assert sum(a.amount_minor for a in p.allocations) == amount
            assert (
                not result.postable
                and "TOKEN_POLICY_UNRESOLVED" in result.activation_blockers
            )


def test_prize_mismatched_beneficiaries_scope_and_duplicate_identities():
    p = prize()
    first = p.allocations[0]
    variants = (
        (replace(first, owner_id=999), "PRIZE_BENEFICIARY_MISMATCH"),
        (replace(first, player_id=999), "EXACT_PRIZE_ALLOCATION_REQUIRED"),
        (replace(first, position=2), "DUPLICATE_OR_MISSING_PRIZE_IDENTITY"),
        (replace(first, revision_id=uid()), "PRIZE_ALLOCATION_SCOPE_MISMATCH"),
        (replace(first, amount_minor=60), "EXACT_PRIZE_ALLOCATION_REQUIRED"),
        (
            replace(first, payout_id=p.allocations[1].payout_id),
            "DUPLICATE_OR_MISSING_PRIZE_IDENTITY",
        ),
        (
            replace(first, destination=p.allocations[1].destination),
            "INVALID_PRIZE_DESTINATION",
        ),
    )
    for binding, code in variants:
        assert (
            code
            in c.inspect_prize(
                signed(replace(p, allocations=(binding,) + p.allocations[1:]))
            ).structural_issues
        )
    assert (
        "STALE_RESULTS_APPROVAL"
        in c.inspect_prize(
            signed(replace(p, latest_revision_id=uid()))
        ).structural_issues
    )
    assert (
        "INDEPENDENT_APPROVAL_REQUIRED"
        in c.inspect_prize(
            signed(replace(p, approval=replace(p.approval, approver_id=first.owner_id)))
        ).structural_issues
    )
    credits = p.journal.lines
    wrong = replace(credits[1], account=replace(credits[1].account, owner_id=999))
    mismatch = signed(
        replace(p, journal=replace(p.journal, lines=(credits[0], wrong) + credits[2:]))
    )
    assert (
        "PRIZE_CREDIT_BINDING_MISMATCH" in c.inspect_prize(mismatch).structural_issues
    )
    with pytest.raises(TypeError):
        c.TokenPolicySpecification(state="APPROVED")
