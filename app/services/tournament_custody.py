"""Authenticated, read-only custody diagnostics. No accounts, operations or repairs."""

from dataclasses import dataclass, field
import json

from sqlalchemy import select, or_

from app.models import (
    TournamentPoolAccount,
    TournamentV1Record,
    TournamentV1Request,
    FinancialWallet,
    FinancialLedgerEntry,
    FinancialOperation,
    FinancialOperationAudit,
    User,
    TournamentRegistration,
)
from app.services.tournament_v1 import TournamentV1Service, digest as v1_digest
from app.services.financial_operations import OperationConflict, OperationDenied
from app.services.financial_wallets import CREDITS, DEBITS, legacy_is_pristine
from app.tournament_prize_preview import allocate_preview, PreviewWinner
from app.money import MAX_MINOR


@dataclass(frozen=True)
class Diagnostic:
    code: str
    subject_id: str
    category: str  # INTEGRITY or ACTIVATION_BLOCKER; neither means successful payment.


@dataclass(frozen=True)
class CustodyReport:
    policy_id: str
    pool_id: str | None
    observed_posted_debits_minor: int
    hypothetical_prize_minor: int
    refund_review_minor: int
    diagnostics: tuple[Diagnostic, ...]
    custody_account_id: None = field(default=None, init=False)
    financial_activation_enabled: bool = field(default=False, init=False)

    @property
    def metadata_consistent(self):
        return not any(d.category == "INTEGRITY" for d in self.diagnostics)


@dataclass(frozen=True)
class PrincipalReviewSnapshot:
    reference_id: str
    original_minor: int
    posted_refunds_minor: int
    reserved_refunds_minor: int
    review_requested_minor: int


def principal_diagnostics(snapshot: PrincipalReviewSnapshot) -> tuple[Diagnostic, ...]:
    """Pure hypothetical diagnostics, not trusted principal/settlement verification."""
    values = (
        snapshot.original_minor,
        snapshot.posted_refunds_minor,
        snapshot.reserved_refunds_minor,
        snapshot.review_requested_minor,
    )
    if any(type(v) is not int or not 0 <= v <= MAX_MINOR for v in values):
        return (
            Diagnostic("INVALID_REFUND_PRINCIPAL", snapshot.reference_id, "INTEGRITY"),
        )
    if (
        snapshot.posted_refunds_minor + snapshot.reserved_refunds_minor
        > snapshot.original_minor
        or snapshot.review_requested_minor
        > snapshot.original_minor
        - snapshot.posted_refunds_minor
        - snapshot.reserved_refunds_minor
    ):
        return (
            Diagnostic(
                "REFUND_PRINCIPAL_OVERALLOCATION", snapshot.reference_id, "INTEGRITY"
            ),
        )
    return ()


@dataclass(frozen=True)
class FundingReferenceSnapshot:
    reference_id: str
    operation_id: str | None
    receipt_id: str | None


def funding_reference_diagnostics(references):
    result = []
    for ref in references:
        if not ref.operation_id or not ref.receipt_id:
            result.append(
                Diagnostic("FUNDING_IDENTITY_MISSING", ref.reference_id, "INTEGRITY")
            )
        elif (
            sum(r.operation_id == ref.operation_id for r in references) != 1
            or sum(r.receipt_id == ref.receipt_id for r in references) != 1
            or sum(r.reference_id == ref.reference_id for r in references) != 1
        ):
            result.append(
                Diagnostic("DUPLICATE_FUNDING_REFERENCE", ref.reference_id, "INTEGRITY")
            )
    return tuple(result)


class TournamentCustodyDiagnostics:
    def __init__(self, engine):
        self.v1 = TournamentV1Service(engine)

    def inspect(self, token, policy_id) -> CustodyReport:
        diagnostics = []

        def issue(code, subject=policy_id, category="INTEGRITY"):
            value = Diagnostic(code, str(subject), category)
            if value not in diagnostics:
                diagnostics.append(value)

        # Real current authentication, admin permission and all four trigger families.
        with self.v1._transaction(write=False) as db:
            if not isinstance(policy_id, str) or not policy_id:
                self.v1.operations._actor(db, token)
                raise OperationDenied("Policy unavailable")
            _, p = self.v1._context(db, token, policy_id, admin=True)
            pool = db.scalar(
                select(TournamentPoolAccount).where(
                    TournamentPoolAccount.policy_id == p.id
                )
            )
            if pool is None or (
                pool.currency,
                pool.state,
                pool.cleared_minor,
                pool.spendable_minor,
            ) != ("BWP", "NON_SPENDABLE", 0, 0):
                issue("CUSTODY_POOL_IDENTITY_OR_BALANCE_INVALID")
            if p.activation_state != "INACTIVE":
                issue("UNEXPECTED_FINANCIAL_ACTIVATION")
            if (
                p.version,
                p.currency,
                p.token_state,
                p.token_direction,
                p.token_numerator,
                p.token_denominator,
                p.first_weight,
                p.second_weight,
                p.third_weight,
            ) != (
                "BWP_TOURNAMENT_V1",
                "BWP",
                "UNRESOLVED",
                "DEDUCT_BEFORE_PRIZES",
                1,
                10,
                60,
                30,
                10,
            ):
                issue("INVALID_OR_UNAPPROVED_TOKEN_POLICY")
            issue("BALANCED_CUSTODY_ACCOUNT_UNAVAILABLE", category="ACTIVATION_BLOCKER")
            issue("TOKEN_POLICY_UNRESOLVED", category="ACTIVATION_BLOCKER")
            facts = db.scalars(
                select(TournamentV1Record).where(TournamentV1Record.policy_id == p.id)
            ).all()
            all_fees = db.scalars(
                select(TournamentV1Record).where(
                    TournamentV1Record.kind == "FEE_REFERENCE"
                )
            ).all()
            refs = [r for r in facts if r.kind == "FEE_REFERENCE"]
            current_ref_ids = {r.id for r in refs}
            for d in funding_reference_diagnostics(
                tuple(
                    FundingReferenceSnapshot(r.id, r.operation_id, r.receipt_id)
                    for r in all_fees
                )
            ):
                if d.subject_id in current_ref_ids:
                    issue(d.code, d.subject_id)
            wallet_ids = set()
            observed = 0
            refunds = 0
            hypothetical = 0
            for ref in refs:
                obligation = (
                    db.get(TournamentV1Record, ref.parent_id) if ref.parent_id else None
                )
                registration = (
                    db.get(TournamentV1Record, obligation.parent_id)
                    if obligation and obligation.parent_id
                    else None
                )
                owner = db.get(User, ref.owner_id) if ref.owner_id else None
                if obligation is None or registration is None:
                    issue("FUNDING_OBLIGATION_OR_REGISTRATION_MISSING", ref.id)
                else:
                    eligibility = (
                        db.get(TournamentV1Record, registration.parent_id)
                        if registration.parent_id
                        else None
                    )
                    legacy = (
                        db.get(TournamentRegistration, registration.registration_id)
                        if registration.registration_id
                        else None
                    )
                    if (
                        (
                            obligation.kind,
                            obligation.policy_id,
                            obligation.owner_id,
                            obligation.player_id,
                            obligation.registration_id,
                            obligation.amount_minor,
                        )
                        != (
                            "FEE_OBLIGATION",
                            p.id,
                            ref.owner_id,
                            ref.player_id,
                            registration.registration_id,
                            p.price_minor,
                        )
                        or (
                            registration.kind,
                            registration.policy_id,
                            registration.owner_id,
                            registration.player_id,
                            registration.created_by_id,
                        )
                        != (
                            "REGISTRATION",
                            p.id,
                            ref.owner_id,
                            ref.player_id,
                            ref.owner_id,
                        )
                        or ref.amount_minor != p.price_minor
                    ):
                        issue("FUNDING_REGISTRATION_OR_PRICE_BINDING_INVALID", ref.id)
                    if eligibility is None or (
                        eligibility.kind,
                        eligibility.policy_id,
                        eligibility.owner_id,
                        eligibility.player_id,
                    ) != ("ELIGIBILITY", p.id, ref.owner_id, ref.player_id):
                        issue("FUNDING_ELIGIBILITY_REFERENCE_INVALID", ref.id)
                    if legacy is None or (
                        legacy.tournament_id,
                        legacy.player_id,
                        legacy.paid,
                        legacy.waived,
                        legacy.contribution,
                    ) != (p.tournament_id, ref.player_id, False, False, 0):
                        issue("FUNDING_LEGACY_REGISTRATION_DRIFT", ref.id)
                    consent = db.scalar(
                        select(TournamentV1Request).where(
                            TournamentV1Request.policy_id == p.id,
                            TournamentV1Request.record_id == registration.id,
                            TournamentV1Request.actor_id == ref.owner_id,
                            TournamentV1Request.action == "REGISTER",
                        )
                    )
                    if consent is None:
                        issue("OWNER_CONSENT_REFERENCE_MISSING", ref.id)
                    elif consent.payload_digest != v1_digest({"policy": p.id}):
                        issue("OWNER_CONSENT_DIGEST_MISMATCH", ref.id)
                    if any(
                        f.kind in ("CONFIRMATION", "WAIVER")
                        and f.parent_id == registration.id
                        for f in facts
                    ):
                        issue("FREE_OR_WAIVED_REGISTRATION_CANNOT_FUND", ref.id)
                if (
                    owner is None
                    or not owner.is_active
                    or owner.player_id != ref.player_id
                ):
                    issue("FUNDING_OWNER_LINK_STALE", ref.id)
                try:
                    reference_data = json.loads(ref.data_json)
                    if (
                        not isinstance(reference_data, dict)
                        or reference_data.get("cleared") is not False
                    ):
                        issue("UNSUPPORTED_SETTLEMENT_ASSERTION", ref.id)
                except (ValueError, TypeError):
                    issue("FUNDING_METADATA_MALFORMED", ref.id)
                if type(ref.amount_minor) is not int or ref.amount_minor <= 0:
                    issue("INVALID_FEE_AMOUNT", ref.id)
                else:
                    observed += ref.amount_minor
                if pool is None or ref.pool_id != pool.id:
                    issue("FUNDING_POOL_SCOPE_MISMATCH", ref.id)
                if (
                    sum(r.operation_id == ref.operation_id for r in all_fees) != 1
                    or sum(r.receipt_id == ref.receipt_id for r in all_fees) != 1
                ):
                    issue("DUPLICATE_FUNDING_REFERENCE", ref.id)
                operation = (
                    db.get(FinancialOperation, ref.operation_id)
                    if ref.operation_id
                    else None
                )
                if operation is None:
                    issue("FUNDING_OPERATION_MISSING", ref.id)
                else:
                    wallet_ids.add(operation.wallet_id)
                    wallet = db.get(FinancialWallet, operation.wallet_id)
                    if wallet is None or (wallet.player_id, wallet.currency) != (
                        ref.player_id,
                        "BWP",
                    ):
                        issue("FUNDING_WALLET_OWNERSHIP_MISMATCH", ref.id)
                    if registration is not None and (
                        operation.created_at < registration.created_at
                        or operation.posted_at is None
                        or operation.posted_at < registration.created_at
                    ):
                        issue("FUNDING_CONSENT_TIME_INVALID", ref.id)
                    if ref.created_by_id in (
                        operation.owner_id,
                        operation.requested_by_id,
                    ):
                        issue("FUNDING_REVIEW_NOT_INDEPENDENT", ref.id)

                    try:
                        entry = self.v1.operations._matching_entry(db, operation)
                    except OperationConflict:
                        issue("FUNDING_LEDGER_RECEIPT_MISMATCH", ref.id)
                    else:
                        if entry.id != ref.receipt_id:
                            issue("FUNDING_LEDGER_RECEIPT_MISMATCH", ref.id)
                    if (
                        operation.status,
                        operation.kind,
                        operation.currency,
                        operation.owner_id,
                        operation.amount_minor,
                    ) != ("POSTED", "fee", "BWP", ref.owner_id, ref.amount_minor):
                        issue("FUNDING_OPERATION_BINDING_INVALID", ref.id)
                    if operation.posted_by_id in (
                        None,
                        operation.owner_id,
                        operation.requested_by_id,
                    ) or operation.verified_by_id in (
                        None,
                        operation.owner_id,
                        operation.requested_by_id,
                    ):
                        issue("FUNDING_MAKER_CHECKER_INVALID", ref.id)
                    audit = db.scalars(
                        select(FinancialOperationAudit).where(
                            FinancialOperationAudit.operation_id == operation.id
                        )
                    ).all()
                    if any(
                        a.actor_role != "administrator"
                        or a.actor_id
                        != (
                            operation.verified_by_id
                            if a.event == "verified"
                            else operation.posted_by_id
                        )
                        for a in audit
                        if a.event in ("verified", "posted")
                    ):
                        issue("FUNDING_AUDIT_ACTOR_MISMATCH", ref.id)
                    if {a.event for a in audit} != {"created", "verified", "posted"}:
                        issue("FUNDING_AUDIT_INCOMPLETE", ref.id)
                # Task 04B verification does not contain independently cleared custody evidence.
                issue(
                    "MISSING_INDEPENDENT_SETTLEMENT_EVIDENCE",
                    ref.id,
                    "ACTIVATION_BLOCKER",
                )
                amounts = [
                    r.amount_minor
                    for r in facts
                    if r.kind == "REFUND_REVIEW" and r.parent_id == ref.id
                ]
                if any(type(value) is not int or value <= 0 for value in amounts):
                    issue("REFUND_AMOUNT_INVALID", ref.id)
                review_amount = sum(
                    value for value in amounts if type(value) is int and value > 0
                )
                refunds += review_amount
                diagnostics.extend(
                    d
                    for d in principal_diagnostics(
                        PrincipalReviewSnapshot(
                            ref.id, ref.amount_minor, 0, 0, review_amount
                        )
                    )
                    if d not in diagnostics
                )
            for wallet_id in wallet_ids:
                wallet = db.get(FinancialWallet, wallet_id)
                entries = db.scalars(
                    select(FinancialLedgerEntry)
                    .where(FinancialLedgerEntry.wallet_id == wallet_id)
                    .order_by(FinancialLedgerEntry.sequence)
                ).all()
                if wallet is None:
                    issue("SCOPED_WALLET_MISSING", wallet_id)
                    continue
                if not legacy_is_pristine(db, wallet.player_id):
                    issue("LEGACY_ACTIVITY_REQUIRES_REVIEW", wallet_id)
                previous = 0
                for sequence, entry in enumerate(entries, 1):
                    if (
                        entry.kind not in CREDITS | DEBITS
                        or entry.currency != "BWP"
                        or type(entry.amount_minor) is not int
                        or entry.amount_minor <= 0
                    ):
                        issue("WALLET_LEDGER_VALUE_INVALID", wallet_id)
                        continue
                    signed = (
                        entry.amount_minor
                        if entry.kind in CREDITS
                        else -entry.amount_minor
                    )
                    if (entry.sequence, entry.balance_before_minor) != (
                        sequence,
                        previous,
                    ) or entry.balance_after_minor != previous + signed:
                        issue("WALLET_LEDGER_CHAIN_INCONSISTENT", wallet_id)
                    previous = entry.balance_after_minor
                if (
                    wallet.currency != "BWP"
                    or wallet.balance_minor != previous
                    or wallet.sequence != len(entries)
                ):
                    issue("WALLET_LEDGER_BALANCE_INCONSISTENT", wallet_id)
            for fact in facts:
                if fact.financially_effective != 0:
                    issue("UNEXPECTED_FINANCIAL_OBLIGATION", fact.id)
                if fact.kind == "REFUND_REVIEW" and not any(
                    r.id == fact.parent_id for r in refs
                ):
                    issue("REFUND_ORIGINAL_FEE_MISSING", fact.id)
                if fact.kind == "SPONSOR_REVIEW":
                    issue(
                        "SPONSOR_SETTLEMENT_UNSUPPORTED", fact.id, "ACTIVATION_BLOCKER"
                    )
                if fact.kind == "RESULTS_REVISION":
                    try:
                        self.v1._current_revision(db, p, fact)
                    except (
                        OperationConflict,
                        OperationDenied,
                        ValueError,
                        KeyError,
                        IndexError,
                        TypeError,
                        AttributeError,
                    ):
                        issue("STALE_OR_INVALID_RESULTS_REVISION", fact.id)
                if fact.kind == "RESULTS_APPROVAL":
                    revision = (
                        db.get(TournamentV1Record, fact.parent_id)
                        if fact.parent_id
                        else None
                    )
                    approver = db.get(User, fact.created_by_id)
                    if (
                        revision is None
                        or revision.kind != "RESULTS_REVISION"
                        or approver is None
                        or not approver.is_active
                        or approver.role != "administrator"
                    ):
                        issue("STALE_RESULTS_APPROVAL", fact.id)
                    else:
                        try:
                            data = self.v1._current_revision(db, p, revision)
                            if fact.created_by_id in (
                                revision.created_by_id,
                                *data["proposers"],
                            ) or approver.player_id in [
                                w["player_id"] for w in data["winners"]
                            ]:
                                issue("RESULTS_APPROVAL_NOT_INDEPENDENT", fact.id)
                        except (
                            OperationConflict,
                            OperationDenied,
                            ValueError,
                            KeyError,
                            IndexError,
                            TypeError,
                            AttributeError,
                        ):
                            issue("STALE_RESULTS_APPROVAL", fact.id)
                if fact.kind == "PAYOUT_SCHEDULE":
                    try:
                        data = json.loads(fact.data_json)
                        amount = data["hypothetical_distributable_minor"]
                        shares = data["shares"]
                        if (
                            type(amount) is not int
                            or not 0 <= amount <= MAX_MINOR
                            or data["postable"] is not False
                            or fact.amount_minor is not None
                            or fact.operation_id is not None
                            or fact.receipt_id is not None
                            or not isinstance(shares, list)
                            or any(
                                type(x["amount_minor"]) is not int
                                or x["amount_minor"] < 0
                                for x in shares
                            )
                            or sum(x["amount_minor"] for x in shares) != amount
                        ):
                            issue("UNEXPECTED_OR_INVALID_PRIZE_OBLIGATION", fact.id)
                        revision = (
                            db.get(TournamentV1Record, fact.parent_id)
                            if fact.parent_id
                            else None
                        )
                        if (
                            revision is None
                            or revision.kind != "RESULTS_REVISION"
                            or revision.policy_id != p.id
                        ):
                            issue("PRIZE_RESULTS_REVISION_MISSING", fact.id)
                        else:
                            revisions = self.v1._records(db, p, "RESULTS_REVISION")
                            if not revisions or revisions[-1].id != revision.id:
                                issue(
                                    "PAYOUT_SCHEDULE_SUPERSEDED",
                                    fact.id,
                                    "ACTIVATION_BLOCKER",
                                )
                            else:
                                try:
                                    locked = self.v1._current_revision(db, p, revision)
                                    expected = allocate_preview(
                                        amount,
                                        tuple(
                                            PreviewWinner(**w)
                                            for w in locked["winners"]
                                        ),
                                        currency=p.currency,
                                    )
                                    wanted = [
                                        dict(
                                            player_id=x.player_id,
                                            position=x.position,
                                            amount_minor=x.amount_minor,
                                        )
                                        for x in expected.shares
                                    ]
                                    if shares != wanted:
                                        issue(
                                            "PRIZE_EXACT_ALLOCATION_MISMATCH", fact.id
                                        )
                                    if type(amount) is int and amount >= 0:
                                        hypothetical += amount
                                except (
                                    ValueError,
                                    KeyError,
                                    TypeError,
                                    IndexError,
                                    AttributeError,
                                    OperationConflict,
                                    OperationDenied,
                                ):
                                    issue("STALE_PAYOUT_SCHEDULE", fact.id)
                        if type(amount) is int and amount > 0:
                            issue(
                                "HYPOTHETICAL_PRIZE_NOT_FUNDED",
                                fact.id,
                                "ACTIVATION_BLOCKER",
                            )
                        if not any(
                            a.kind == "RESULTS_APPROVAL"
                            and a.parent_id == fact.parent_id
                            for a in facts
                        ):
                            issue("PRIZE_RESULTS_APPROVAL_MISSING", fact.id)
                    except (ValueError, KeyError, TypeError, AttributeError):
                        issue("PRIZE_SNAPSHOT_INVALID", fact.id)
            requests = db.scalars(
                select(TournamentV1Request).where(TournamentV1Request.policy_id == p.id)
            ).all()
            keys = {
                p.id,
                *[f.id for f in facts],
                *[r.idempotency_key for r in requests],
            }
            if pool:
                keys.add(pool.id)
            if keys:
                for op in db.scalars(
                    select(FinancialOperation).where(
                        or_(
                            FinancialOperation.id.in_(keys),
                            FinancialOperation.idempotency_key.in_(keys),
                        )
                    )
                ):
                    issue("UNEXPECTED_FINANCIAL_OPERATION", op.id)
                for entry in db.scalars(
                    select(FinancialLedgerEntry).where(
                        FinancialLedgerEntry.idempotency_key.in_(keys)
                    )
                ):
                    issue("UNEXPECTED_FINANCIAL_LEDGER_POSTING", entry.id)
            return CustodyReport(
                p.id,
                pool.id if pool else None,
                observed,
                hypothetical,
                refunds,
                tuple(
                    sorted(
                        diagnostics, key=lambda d: (d.category, d.code, d.subject_id)
                    )
                ),
            )
