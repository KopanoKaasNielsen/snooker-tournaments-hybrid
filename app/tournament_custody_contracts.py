"""Pure hypothetical contracts. No persistence, trust certification or posting consumer."""

from dataclasses import dataclass, field, asdict
from datetime import datetime, timedelta
from enum import Enum
from fractions import Fraction
import hashlib
import json
import re
from uuid import UUID, uuid4
from typing import Protocol

from app.time import utc_now
from app.money import require_currency
from app.payment_verification import VerificationUnavailable
from app.tournament_prize_preview import PreviewWinner, allocate_preview, minor, VERSION


class AccountKind(str, Enum):
    PLAYER_FUNDS = "PLAYER_FUNDS"
    TOURNAMENT_CUSTODY = "TOURNAMENT_CUSTODY"
    EXTERNAL_UNSETTLED = "EXTERNAL_UNSETTLED"
    CLEARED_CASH = "CLEARED_CASH"
    REFUND_LIABILITY = "REFUND_LIABILITY"
    PRIZE_LIABILITY = "PRIZE_LIABILITY"


class Side(str, Enum):
    DEBIT = "DEBIT"
    CREDIT = "CREDIT"


class SettlementState(str, Enum):
    REQUESTED = "REQUESTED"
    PENDING = "PENDING"
    CONFIRMED = "CONFIRMED"
    SETTLED = "SETTLED"
    REVERSED = "REVERSED"
    CHARGED_BACK = "CHARGED_BACK"


TRANSITIONS = {
    SettlementState.REQUESTED: {SettlementState.PENDING, SettlementState.CONFIRMED},
    SettlementState.PENDING: {SettlementState.CONFIRMED, SettlementState.REVERSED},
    SettlementState.CONFIRMED: {SettlementState.SETTLED, SettlementState.REVERSED},
    SettlementState.SETTLED: {SettlementState.REVERSED, SettlementState.CHARGED_BACK},
    SettlementState.REVERSED: set(),
    SettlementState.CHARGED_BACK: set(),
}


def identifier(value):
    try:
        parsed = UUID(value) if isinstance(value, str) else None
    except ValueError:
        parsed = None
    if parsed is None or parsed.version != 4 or str(parsed) != value:
        raise ValueError("Canonical UUID4 specification identity required")
    return value


def positive_id(value):
    if type(value) is not int or value <= 0:
        raise ValueError("Positive integer user identity required")


def sha(value):
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value):
        raise ValueError("SHA-256 evidence/digest reference required")
    return value


def json_value(value):
    if isinstance(value, Fraction):
        return {"numerator": value.numerator, "denominator": value.denominator}
    if isinstance(value, datetime):
        return value.isoformat()
    raise TypeError("Unsupported specification value")


def fingerprint(value):
    """Immutable specification content, including transaction ID; no credential fields."""
    return hashlib.sha256(
        json.dumps(
            asdict(value), sort_keys=True, separators=(",", ":"), default=json_value
        ).encode()
    ).hexdigest()


def proposal_fingerprint(spec):
    data = asdict(spec)
    data.pop("approval", None)
    return hashlib.sha256(
        json.dumps(
            data, sort_keys=True, separators=(",", ":"), default=json_value
        ).encode()
    ).hexdigest()


@dataclass(frozen=True)
class Review:
    structural_issues: tuple[str, ...] = ()
    postable: bool = field(default=False, init=False)
    activation_blockers: tuple[str, ...] = field(
        default=(
            "FINANCIAL_ACTIVATION_DISABLED",
            "PROPOSAL_IS_NOT_AUTHORIZATION",
            "TRUSTED_SETTLEMENT_AND_BACKING_NOT_VERIFIED",
            "BALANCED_POSTER_NOT_IMPLEMENTED",
            "TOKEN_POLICY_UNRESOLVED",
        ),
        init=False,
    )

    @property
    def structurally_consistent(self):
        return not self.structural_issues


@dataclass(frozen=True)
class AccountSpec:
    account_id: str
    kind: AccountKind
    currency: str
    owner_id: int | None = None
    policy_id: str | None = None
    pool_id: str | None = None

    def __post_init__(self):
        identifier(self.account_id)
        require_currency(self.currency)
        if not isinstance(self.kind, AccountKind):
            raise ValueError("Typed account kind required")
        if self.owner_id is not None:
            positive_id(self.owner_id)
        if self.policy_id is not None:
            identifier(self.policy_id)
        if self.pool_id is not None:
            identifier(self.pool_id)
        if self.kind == AccountKind.PLAYER_FUNDS and (
            self.owner_id is None
            or self.policy_id is not None
            or self.pool_id is not None
        ):
            raise ValueError(
                "Player liability requires owner and no tournament account scope"
            )
        if self.kind in (
            AccountKind.TOURNAMENT_CUSTODY,
            AccountKind.REFUND_LIABILITY,
            AccountKind.PRIZE_LIABILITY,
        ) and (self.policy_id is None or self.pool_id is None):
            raise ValueError(
                "Tournament account requires explicit policy and pool scope"
            )
        if (
            self.kind in (AccountKind.REFUND_LIABILITY, AccountKind.PRIZE_LIABILITY)
            and self.owner_id is None
        ):
            raise ValueError("Payable requires beneficiary owner")
        if self.pool_id is not None and self.account_id == self.pool_id:
            raise ValueError("Pool metadata identity is not a spendable account")
        if self.kind == AccountKind.TOURNAMENT_CUSTODY and self.owner_id is not None:
            raise ValueError(
                "Custody is scoped to tournament, not a participant wallet"
            )


@dataclass(frozen=True)
class BalanceSpec:
    account: AccountSpec
    posted_minor: int
    reserved_minor: int
    cleared_available_minor: int
    snapshot_digest: str

    def __post_init__(self):
        for value in (
            self.posted_minor,
            self.reserved_minor,
            self.cleared_available_minor,
        ):
            minor(value)
        sha(self.snapshot_digest)
        if not isinstance(self.account, AccountSpec):
            raise ValueError("Typed account snapshot required")
        if (
            self.reserved_minor > self.posted_minor
            or self.cleared_available_minor > self.available_minor
        ):
            raise ValueError(
                "Reserved/cleared proposal exceeds posted available balance"
            )
        if (
            self.account.kind == AccountKind.EXTERNAL_UNSETTLED
            and self.cleared_available_minor
        ):
            raise ValueError("Unsettled receivable cannot be cleared available cash")

    @property
    def available_minor(self):
        return self.posted_minor - self.reserved_minor


@dataclass(frozen=True)
class LineSpec:
    account: AccountSpec
    side: Side
    amount_minor: int
    line_id: str = field(default_factory=lambda: str(uuid4()))

    def __post_init__(self):
        identifier(self.line_id)
        if not isinstance(self.account, AccountSpec):
            raise ValueError("Typed account line required")
        minor(self.amount_minor, positive=True)
        if not isinstance(self.side, Side):
            raise ValueError("Typed debit/credit side required")


@dataclass(frozen=True)
class JournalSpec:
    transaction_id: str
    idempotency_key: str
    semantic_identity: str
    currency: str
    lines: tuple[LineSpec, ...]
    postable: bool = field(default=False, init=False)

    def __post_init__(self):
        identifier(self.transaction_id)
        identifier(self.idempotency_key)
        require_currency(self.currency)
        if (
            not isinstance(self.semantic_identity, str)
            or not 1 <= len(self.semantic_identity) <= 512
            or not isinstance(self.lines, tuple)
            or any(not isinstance(line, LineSpec) for line in self.lines)
        ):
            raise ValueError("Immutable lines and semantic identity required")


def inspect_journal(
    spec: JournalSpec, *, transfer=True, balances=(), known=()
) -> Review:
    """Gross accounting shape differs from an authorised transfer; neither is postable."""
    issues = []
    if len(spec.lines) < 2:
        issues.append("AT_LEAST_TWO_LINES_REQUIRED")
    if len({line.line_id for line in spec.lines}) != len(spec.lines):
        issues.append("DUPLICATE_LINE_IDENTITY")
    if any(line.account.currency != spec.currency for line in spec.lines):
        issues.append("CURRENCY_MISMATCH")
    debits = sum(l.amount_minor for l in spec.lines if l.side == Side.DEBIT)
    credits = sum(l.amount_minor for l in spec.lines if l.side == Side.CREDIT)
    if debits != credits:
        issues.append("UNBALANCED_JOURNAL")
    accounts = {}
    sides = {}
    scopes = set()
    for line in spec.lines:
        old = accounts.setdefault(line.account.account_id, line.account)
        if old != line.account:
            issues.append("ACCOUNT_ID_SCOPE_CONFLICT")
        sides.setdefault(line.account.account_id, set()).add(line.side)
        if line.account.policy_id is not None:
            scopes.add((line.account.policy_id, line.account.pool_id))
    if len(accounts) < 2:
        issues.append("DISTINCT_AUTHORIZED_ACCOUNTS_REQUIRED")
    if len(scopes) > 1:
        issues.append("TOURNAMENT_SCOPE_CONFLICT")
    if transfer:
        if any(len(value) > 1 for value in sides.values()):
            issues.append("CIRCULAR_OR_OFFSETTING_TRANSFER")
        allowed = {
            (AccountKind.PLAYER_FUNDS, AccountKind.TOURNAMENT_CUSTODY),
            (AccountKind.TOURNAMENT_CUSTODY, AccountKind.REFUND_LIABILITY),
            (AccountKind.TOURNAMENT_CUSTODY, AccountKind.PRIZE_LIABILITY),
            (AccountKind.REFUND_LIABILITY, AccountKind.PLAYER_FUNDS),
            (AccountKind.REFUND_LIABILITY, AccountKind.CLEARED_CASH),
            (AccountKind.PRIZE_LIABILITY, AccountKind.PLAYER_FUNDS),
            (AccountKind.PRIZE_LIABILITY, AccountKind.CLEARED_CASH),
        }
        if any(
            (d.account.kind, c.account.kind) not in allowed
            for d in spec.lines
            if d.side == Side.DEBIT
            for c in spec.lines
            if c.side == Side.CREDIT
        ):
            issues.append("INVALID_TRANSFER_ACCOUNT_CLASSIFICATION")
    for balance in balances:
        spent = sum(
            l.amount_minor
            for l in spec.lines
            if l.side
            == (
                Side.CREDIT
                if balance.account.kind
                in (AccountKind.CLEARED_CASH, AccountKind.EXTERNAL_UNSETTLED)
                else Side.DEBIT
            )
            and l.account == balance.account
        )
        if spent > balance.available_minor or spent > balance.cleared_available_minor:
            issues.append("INSUFFICIENT_CLEARED_AVAILABLE_FUNDS")
    for previous in known:
        if previous.transaction_id != spec.transaction_id and {
            l.line_id for l in previous.lines
        } & {l.line_id for l in spec.lines}:
            issues.append("REUSED_JOURNAL_LINE_IDENTITY")
        identical = fingerprint(spec) == fingerprint(previous)
        if previous.transaction_id == spec.transaction_id and not identical:
            issues.append("DUPLICATE_TRANSACTION_IDENTITY")
        if previous.idempotency_key == spec.idempotency_key and not identical:
            issues.append("IDEMPOTENCY_CONFLICT")
        if (
            previous.semantic_identity == spec.semantic_identity
            and previous.transaction_id != spec.transaction_id
        ):
            issues.append("DUPLICATE_SEMANTIC_IDENTITY")
    return Review(tuple(sorted(set(issues))))


def inspect_proposal_retry(spec, previous) -> Review:
    issues = list(
        inspect_journal(spec.journal, known=(previous.journal,)).structural_issues
    )
    if spec.journal.idempotency_key != previous.journal.idempotency_key:
        issues.append("DIFFERENT_REQUEST_KEY")
    elif fingerprint(spec) != fingerprint(previous):
        issues.append("IDEMPOTENCY_CONFLICT")
    return Review(tuple(sorted(set(issues))))


def inspect_retry(spec: JournalSpec, original: JournalSpec) -> Review:
    if spec.idempotency_key != original.idempotency_key:
        return Review(("DIFFERENT_REQUEST_KEY",))
    if fingerprint(spec) != fingerprint(original):
        return Review(("IDEMPOTENCY_CONFLICT",))
    return inspect_journal(spec)


@dataclass(frozen=True)
class ApprovalSpec:
    approval_id: str
    maker_id: int
    approver_id: int
    proposal_digest: str
    approved_digest: str

    def __post_init__(self):
        identifier(self.approval_id)
        positive_id(self.maker_id)
        positive_id(self.approver_id)
        sha(self.proposal_digest)
        sha(self.approved_digest)

    def issues(self, *, excluded=()):
        result = []
        if self.approver_id == self.maker_id or self.approver_id in excluded:
            result.append("INDEPENDENT_APPROVAL_REQUIRED")
        if self.proposal_digest != self.approved_digest:
            result.append("STALE_APPROVAL")
        return result


@dataclass(frozen=True)
class FeeSpec:
    journal: JournalSpec
    policy_id: str
    pool_id: str
    registration_id: str
    obligation_id: str
    eligibility_id: str
    owner_id: int
    consent_id: str
    consenting_owner_id: int
    price_minor: int
    requested_minor: int
    registration_state: str
    source: BalanceSpec
    approval: ApprovalSpec
    consent: "ConsentSpec | None" = None
    funding: "FundingEvidenceSpec | None" = None
    policy_version: str = VERSION
    currency: str = "BWP"
    postable: bool = field(default=False, init=False)

    def __post_init__(self):
        for value in (
            self.policy_id,
            self.pool_id,
            self.registration_id,
            self.obligation_id,
            self.eligibility_id,
            self.consent_id,
        ):
            identifier(value)
        positive_id(self.owner_id)
        positive_id(self.consenting_owner_id)
        minor(self.price_minor)
        minor(self.requested_minor, positive=True)
        require_currency(self.currency)


def inspect_fee(spec: FeeSpec) -> Review:
    issues = list(inspect_journal(spec.journal).structural_issues)
    if (
        spec.policy_version != VERSION
        or spec.registration_state != "PENDING_PAID"
        or spec.price_minor == 0
    ):
        issues.append("PAID_V1_REGISTRATION_REQUIRED")
    if spec.owner_id != spec.consenting_owner_id:
        issues.append("OWNER_CONSENT_REQUIRED")
    if spec.requested_minor != spec.price_minor:
        issues.append("FULL_FEE_REQUIRED")
    source = spec.source.account
    if source.kind != AccountKind.PLAYER_FUNDS or source.owner_id != spec.owner_id:
        issues.append("WALLET_OWNERSHIP_MISMATCH")
    if spec.source.cleared_available_minor < spec.requested_minor:
        issues.append("INSUFFICIENT_CLEARED_AVAILABLE_FUNDS")
    issues += spec.approval.issues(excluded=(spec.owner_id,))
    if spec.consent is None:
        issues.append("CONSENT_BINDING_MISSING")
    elif (
        spec.consent.consent_id,
        spec.consent.owner_id,
        spec.consent.policy_id,
        spec.consent.pool_id,
        spec.consent.registration_id,
        spec.consent.obligation_id,
        spec.consent.eligibility_id,
        spec.consent.price_minor,
        spec.consent.currency,
    ) != (
        spec.consent_id,
        spec.owner_id,
        spec.policy_id,
        spec.pool_id,
        spec.registration_id,
        spec.obligation_id,
        spec.eligibility_id,
        spec.price_minor,
        spec.currency,
    ):
        issues.append("CONSENT_BINDING_MISMATCH")
    issues += funding_issues(
        spec.funding, spec.source, spec.requested_minor, spec.policy_id, spec.pool_id
    )

    expected = (
        f"fee:{VERSION}:{spec.policy_id}:{spec.registration_id}:{spec.obligation_id}"
    )
    if spec.journal.semantic_identity != expected:
        issues.append("FEE_SEMANTIC_IDENTITY_MISMATCH")
    debit = [l for l in spec.journal.lines if l.side == Side.DEBIT]
    credit = [l for l in spec.journal.lines if l.side == Side.CREDIT]
    if (
        len(debit) != 1
        or debit[0].account != source
        or debit[0].amount_minor != spec.requested_minor
    ):
        issues.append("FEE_SOURCE_MISMATCH")
    if (
        len(credit) != 1
        or credit[0].account.kind != AccountKind.TOURNAMENT_CUSTODY
        or (
            credit[0].account.policy_id,
            credit[0].account.pool_id,
            credit[0].amount_minor,
        )
        != (spec.policy_id, spec.pool_id, spec.requested_minor)
    ):
        issues.append("FEE_CUSTODY_MISMATCH")
    if spec.approval.proposal_digest != proposal_fingerprint(spec):
        issues.append("PROPOSAL_DIGEST_MISMATCH")
    return Review(tuple(sorted(set(issues))))


@dataclass(frozen=True)
class SettlementBinding:
    payment_id: str
    operation_id: str
    policy_id: str
    pool_id: str
    beneficiary_account_digest: str
    amount_minor: int
    currency: str
    custodian_identity_digest: str

    def __post_init__(self):
        sha(self.custodian_identity_digest)
        for value in (self.payment_id, self.operation_id, self.policy_id, self.pool_id):
            identifier(value)
        sha(self.beneficiary_account_digest)
        minor(self.amount_minor, positive=True)
        require_currency(self.currency)


@dataclass(frozen=True)
class SettlementObservationSpec:
    binding: SettlementBinding
    provider: str
    state: SettlementState
    sequence: int
    event_digest: str
    payload_digest: str
    previous_event_digest: str | None
    event_at: datetime
    checked_at: datetime
    postable: bool = field(default=False, init=False)

    def __post_init__(self):
        if (
            not isinstance(self.state, SettlementState)
            or type(self.sequence) is not int
            or self.sequence < 1
        ):
            raise ValueError("Typed state and positive observation sequence required")
        if not isinstance(self.provider, str) or not re.fullmatch(
            "[a-z0-9][a-z0-9_-]{0,31}", self.provider
        ):
            raise ValueError("Provider identifier required")
        for value in (self.event_digest, self.payload_digest):
            sha(value)
        if self.previous_event_digest is not None:
            sha(self.previous_event_digest)
        if any(
            not isinstance(v, datetime) or v.tzinfo is not None
            for v in (self.event_at, self.checked_at)
        ):
            raise ValueError("Naive UTC evidence times required")


class SettlementVerifier(Protocol):
    def verify(
        self, binding: SettlementBinding, reference: str
    ) -> SettlementObservationSpec:
        """Future independent provider/custodian verification; no client settlement flag."""
        ...


class UnavailableSettlementVerifier:
    def verify(
        self, binding: SettlementBinding, reference: str
    ) -> SettlementObservationSpec:
        raise VerificationUnavailable(
            "No approved independent settlement verifier is configured"
        )


def inspect_observation(
    expected: SettlementBinding,
    observation: SettlementObservationSpec,
    *,
    now: datetime,
    previous: SettlementObservationSpec | None = None,
    seen: tuple[SettlementObservationSpec, ...] = (),
) -> Review:
    if not isinstance(now, datetime) or now.tzinfo is not None:
        raise ValueError("Naive UTC review clock required")
    issues = []
    if observation.binding != expected:
        issues.append("SETTLEMENT_BINDING_MISMATCH")
    if not observation.event_at <= observation.checked_at <= now + timedelta(
        seconds=5
    ) or now - observation.checked_at > timedelta(minutes=5):
        issues.append("SETTLEMENT_TIME_INVALID_OR_STALE")
    for prior in seen:
        if observation.event_digest == prior.event_digest:
            if observation != prior:
                issues.append("SETTLEMENT_EVENT_REUSE_CONFLICT")
            elif previous is not None and observation != previous:
                issues.append("SUPERSEDED_SETTLEMENT_REPLAY")
    if previous is None:
        if (
            observation.sequence != 1
            or observation.previous_event_digest is not None
            or observation.state != SettlementState.REQUESTED
        ):
            issues.append("MISSING_INITIAL_OBSERVATION")
    elif observation == previous:
        if previous.binding != expected:
            issues.append("SETTLEMENT_BINDING_MISMATCH")
    else:
        if observation.event_digest == previous.event_digest:
            issues.append("SETTLEMENT_EVENT_REUSE_CONFLICT")
        if (
            observation.provider != previous.provider
            or observation.binding != previous.binding
        ):
            issues.append("SETTLEMENT_SOURCE_CHANGED")
        if (
            observation.sequence != previous.sequence + 1
            or observation.previous_event_digest != previous.event_digest
            or observation.event_at < previous.event_at
            or observation.checked_at < previous.checked_at
        ):
            issues.append("SETTLEMENT_SEQUENCE_INVALID")
        if observation.state not in TRANSITIONS[previous.state]:
            issues.append("SETTLEMENT_TRANSITION_INVALID")
    return Review(tuple(sorted(set(issues))))


@dataclass(frozen=True)
class TokenPolicySpecification:
    policy_version: str = field(default=VERSION, init=False)
    state: str = field(default="UNRESOLVED", init=False)
    direction: str = field(default="DEDUCT_BEFORE_PRIZES", init=False)
    deduction_basis: Fraction = field(default=Fraction(1, 10), init=False)
    unresolved_decisions: tuple[str, ...] = field(
        default=(
            "unit",
            "value",
            "ownership",
            "recipients",
            "custody",
            "accounting",
            "rounding",
            "funding_basis",
        ),
        init=False,
    )
    postable: bool = field(default=False, init=False)


@dataclass(frozen=True)
class RefundSpec:
    journal: JournalSpec
    original_fee_receipt_id: str
    policy_id: str
    pool_id: str
    registration_id: str
    owner_id: int
    reason_code: str
    principal_minor: int
    posted_refunds_minor: int
    reserved_refunds_minor: int
    requested_minor: int
    source: BalanceSpec
    approval: ApprovalSpec
    applicant_id: int | None = None
    original_fee: "OriginalFeeSpec | None" = None
    funding: "FundingEvidenceSpec | None" = None
    postable: bool = field(default=False, init=False)

    def __post_init__(self):
        for value in (
            self.original_fee_receipt_id,
            self.policy_id,
            self.pool_id,
            self.registration_id,
        ):
            identifier(value)
        positive_id(self.owner_id)
        for value in (
            self.principal_minor,
            self.posted_refunds_minor,
            self.reserved_refunds_minor,
        ):
            minor(value)
        minor(self.requested_minor, positive=True)
        if not isinstance(self.reason_code, str) or not re.fullmatch(
            "[A-Z][A-Z0-9_]{0,47}", self.reason_code
        ):
            raise ValueError("Explicit controlled refund reason required")

    @property
    def remaining_principal_minor(self):
        return (
            self.principal_minor
            - self.posted_refunds_minor
            - self.reserved_refunds_minor
        )


def inspect_refund(spec: RefundSpec) -> Review:
    issues = list(
        inspect_journal(spec.journal).structural_issues
    ) + spec.approval.issues(excluded=(spec.owner_id,))
    if spec.applicant_id != spec.owner_id:
        issues.append("REFUND_APPLICANT_OWNERSHIP_MISMATCH")
    original = spec.original_fee
    if original is None:
        issues.append("ORIGINAL_BALANCED_FEE_MISSING")
    elif (
        original.receipt_id,
        original.policy_id,
        original.pool_id,
        original.registration_id,
        original.owner_id,
        original.principal_minor,
    ) != (
        spec.original_fee_receipt_id,
        spec.policy_id,
        spec.pool_id,
        spec.registration_id,
        spec.owner_id,
        spec.principal_minor,
    ):
        issues.append("ORIGINAL_FEE_BINDING_MISMATCH")
    issues += funding_issues(
        spec.funding, spec.source, spec.requested_minor, spec.policy_id, spec.pool_id
    )
    if spec.remaining_principal_minor < spec.requested_minor:
        issues.append("REFUND_PRINCIPAL_EXCEEDED")
    if spec.source.cleared_available_minor < spec.requested_minor:
        issues.append("REFUND_FUNDING_SHORTFALL")
    source = spec.source.account
    if (source.kind, source.policy_id, source.pool_id) != (
        AccountKind.TOURNAMENT_CUSTODY,
        spec.policy_id,
        spec.pool_id,
    ):
        issues.append("REFUND_SOURCE_SCOPE_MISMATCH")
    debits = [l for l in spec.journal.lines if l.side == Side.DEBIT]
    credits = [l for l in spec.journal.lines if l.side == Side.CREDIT]
    if (
        len(debits) != 1
        or debits[0].account != source
        or debits[0].amount_minor != spec.requested_minor
    ):
        issues.append("REFUND_DEBIT_MISMATCH")
    if len(credits) != 1 or (
        credits[0].account.kind,
        credits[0].account.owner_id,
        credits[0].account.policy_id,
        credits[0].account.pool_id,
        credits[0].amount_minor,
    ) != (
        AccountKind.REFUND_LIABILITY,
        spec.owner_id,
        spec.policy_id,
        spec.pool_id,
        spec.requested_minor,
    ):
        issues.append("REFUND_PAYABLE_MISMATCH")
    if (
        spec.journal.semantic_identity
        != f"refund:{spec.original_fee_receipt_id}:{spec.journal.transaction_id}"
    ):
        issues.append("REFUND_SEMANTIC_IDENTITY_MISMATCH")
    if spec.approval.proposal_digest != proposal_fingerprint(spec):
        issues.append("PROPOSAL_DIGEST_MISMATCH")
    return Review(tuple(sorted(set(issues))))


@dataclass(frozen=True)
class ConsentSpec:
    consent_id: str
    owner_id: int
    policy_id: str
    pool_id: str
    registration_id: str
    obligation_id: str
    eligibility_id: str
    price_minor: int
    currency: str

    def __post_init__(self):
        for value in (
            self.consent_id,
            self.policy_id,
            self.pool_id,
            self.registration_id,
            self.obligation_id,
            self.eligibility_id,
        ):
            identifier(value)
        positive_id(self.owner_id)
        minor(self.price_minor)
        require_currency(self.currency)


@dataclass(frozen=True)
class FundingEvidenceSpec:
    source_account_id: str
    snapshot_digest: str
    eligible_minor: int
    settlement: SettlementObservationSpec

    def __post_init__(self):
        if not isinstance(self.settlement, SettlementObservationSpec):
            raise ValueError("Typed settlement proposal required")
        identifier(self.source_account_id)
        sha(self.snapshot_digest)
        minor(self.eligible_minor, positive=True)


def funding_issues(evidence, source, amount, policy_id, pool_id):
    if evidence is None:
        return ["FUNDING_EVIDENCE_MISSING"]
    issues = []
    if (evidence.source_account_id, evidence.snapshot_digest) != (
        source.account.account_id,
        source.snapshot_digest,
    ):
        issues.append("FUNDING_SNAPSHOT_MISMATCH")
    if (
        evidence.eligible_minor < amount
        or evidence.eligible_minor > source.cleared_available_minor
    ):
        issues.append("FUNDING_AMOUNT_MISMATCH")
    observation = evidence.settlement
    now = utc_now()
    if not observation.event_at <= observation.checked_at <= now + timedelta(
        seconds=5
    ) or now - observation.checked_at > timedelta(minutes=5):
        issues.append("SETTLEMENT_TIME_INVALID_OR_STALE")
    if observation.state != SettlementState.SETTLED:
        issues.append("SETTLEMENT_NOT_SETTLED")
    if (
        observation.binding.policy_id,
        observation.binding.pool_id,
        observation.binding.currency,
    ) != (policy_id, pool_id, source.account.currency):
        issues.append("FUNDING_SETTLEMENT_SCOPE_MISMATCH")
    if observation.binding.amount_minor < evidence.eligible_minor:
        issues.append("SETTLEMENT_BACKING_SHORTFALL")
    # An observation object cannot prove signature, custody, lot availability or freshness.
    return issues


@dataclass(frozen=True)
class OriginalFeeSpec:
    journal_id: str
    receipt_id: str
    policy_id: str
    pool_id: str
    registration_id: str
    obligation_id: str
    owner_id: int
    player_id: int
    wallet_account_id: str
    principal_minor: int
    funding_evidence_digest: str
    currency: str = "BWP"
    postable: bool = field(default=False, init=False)

    def __post_init__(self):
        for value in (
            self.journal_id,
            self.receipt_id,
            self.policy_id,
            self.pool_id,
            self.registration_id,
            self.obligation_id,
            self.wallet_account_id,
        ):
            identifier(value)
        positive_id(self.owner_id)
        positive_id(self.player_id)
        minor(self.principal_minor, positive=True)
        sha(self.funding_evidence_digest)
        require_currency(self.currency)


@dataclass(frozen=True)
class EligibleBeneficiarySpec:
    player_id: int
    owner_id: int
    wallet_account_id: str

    def __post_init__(self):
        positive_id(self.player_id)
        positive_id(self.owner_id)
        identifier(self.wallet_account_id)


@dataclass(frozen=True)
class PrizeAllocationSpec:
    tournament_id: int
    policy_id: str
    pool_id: str
    revision_id: str
    position: int
    player_id: int
    owner_id: int
    destination: AccountSpec
    liability_account: AccountSpec
    payout_id: str
    amount_minor: int

    def __post_init__(self):
        for value in (self.policy_id, self.pool_id, self.revision_id, self.payout_id):
            identifier(value)
        for value in (self.tournament_id, self.position, self.player_id, self.owner_id):
            positive_id(value)
        minor(self.amount_minor)


@dataclass(frozen=True)
class PrizeSpec:
    journal: JournalSpec
    tournament_id: int
    schedule_id: str
    revision_id: str
    latest_revision_id: str
    revision_digest: str
    approved_revision_digest: str
    policy_id: str
    pool_id: str
    winners: tuple[PreviewWinner, ...]
    proposer_ids: tuple[int, ...]
    eligible_beneficiaries: tuple[EligibleBeneficiarySpec, ...]
    allocations: tuple[PrizeAllocationSpec, ...]
    hypothetical_distributable_minor: int
    source: BalanceSpec
    approval: ApprovalSpec
    funding: FundingEvidenceSpec | None = None
    token_policy: TokenPolicySpecification = field(
        default_factory=TokenPolicySpecification
    )
    postable: bool = field(default=False, init=False)

    def __post_init__(self):
        positive_id(self.tournament_id)
        for value in (
            self.schedule_id,
            self.revision_id,
            self.latest_revision_id,
            self.policy_id,
            self.pool_id,
        ):
            identifier(value)
        sha(self.revision_digest)
        sha(self.approved_revision_digest)
        for value in self.proposer_ids:
            positive_id(value)
        if any(
            not isinstance(v, tuple)
            for v in (
                self.winners,
                self.proposer_ids,
                self.eligible_beneficiaries,
                self.allocations,
            )
        ):
            raise ValueError(
                "Immutable explicit authority/allocation bindings required"
            )
        minor(self.hypothetical_distributable_minor, positive=True)
        if type(self.token_policy) is not TokenPolicySpecification:
            raise ValueError("Only unresolved non-postable token specification exists")


def inspect_prize(spec: PrizeSpec) -> Review:
    excluded = spec.proposer_ids + tuple(a.owner_id for a in spec.allocations)
    issues = list(
        inspect_journal(spec.journal).structural_issues
    ) + spec.approval.issues(excluded=excluded)
    issues += funding_issues(
        spec.funding,
        spec.source,
        spec.hypothetical_distributable_minor,
        spec.policy_id,
        spec.pool_id,
    )
    if (
        spec.revision_id != spec.latest_revision_id
        or spec.revision_digest != spec.approved_revision_digest
    ):
        issues.append("STALE_RESULTS_APPROVAL")
    preview = allocate_preview(
        spec.hypothetical_distributable_minor,
        spec.winners,
        currency=spec.journal.currency,
    )
    beneficiaries = {b.player_id: b for b in spec.eligible_beneficiaries}
    if len({b.owner_id for b in spec.eligible_beneficiaries}) != len(
        spec.eligible_beneficiaries
    ) or len({b.wallet_account_id for b in spec.eligible_beneficiaries}) != len(
        spec.eligible_beneficiaries
    ):
        issues.append("DUPLICATE_BENEFICIARY_OWNERSHIP")
    if len(beneficiaries) != len(spec.eligible_beneficiaries):
        issues.append("DUPLICATE_ELIGIBLE_PLAYER")
    allocations = spec.allocations
    if len(allocations) != len(preview.shares) or any(
        len({getattr(a, k) for a in allocations}) != len(allocations)
        for k in ("position", "player_id", "payout_id")
    ):
        issues.append("DUPLICATE_OR_MISSING_PRIZE_IDENTITY")
    expected = {share.position: share for share in preview.shares}
    for a in allocations:
        winner = expected.get(a.position)
        beneficiary = beneficiaries.get(a.player_id)
        if (a.tournament_id, a.policy_id, a.pool_id, a.revision_id) != (
            spec.tournament_id,
            spec.policy_id,
            spec.pool_id,
            spec.revision_id,
        ):
            issues.append("PRIZE_ALLOCATION_SCOPE_MISMATCH")
        if winner is None or (a.player_id, a.amount_minor) != (
            winner.player_id,
            winner.amount_minor,
        ):
            issues.append("EXACT_PRIZE_ALLOCATION_REQUIRED")
        if beneficiary is None or (a.owner_id, a.destination.account_id) != (
            beneficiary.owner_id,
            beneficiary.wallet_account_id,
        ):
            issues.append("PRIZE_BENEFICIARY_MISMATCH")
        if (a.destination.kind, a.destination.owner_id) != (
            AccountKind.PLAYER_FUNDS,
            a.owner_id,
        ):
            issues.append("INVALID_PRIZE_DESTINATION")
        if (
            a.liability_account.kind,
            a.liability_account.owner_id,
            a.liability_account.policy_id,
            a.liability_account.pool_id,
        ) != (AccountKind.PRIZE_LIABILITY, a.owner_id, spec.policy_id, spec.pool_id):
            issues.append("INVALID_PRIZE_LIABILITY")
    source = spec.source.account
    if (source.kind, source.policy_id, source.pool_id) != (
        AccountKind.TOURNAMENT_CUSTODY,
        spec.policy_id,
        spec.pool_id,
    ):
        issues.append("PRIZE_CUSTODY_SCOPE_MISMATCH")
    if spec.source.cleared_available_minor < spec.hypothetical_distributable_minor:
        issues.append("UNFUNDED_PRIZE_SPECIFICATION")
    debit = [l for l in spec.journal.lines if l.side == Side.DEBIT]
    credit = [l for l in spec.journal.lines if l.side == Side.CREDIT]
    if (
        len(debit) != 1
        or debit[0].account != source
        or debit[0].amount_minor != spec.hypothetical_distributable_minor
    ):
        issues.append("PRIZE_DEBIT_MISMATCH")
    expected_lines = sorted(
        ((a.liability_account, a.amount_minor) for a in allocations if a.amount_minor),
        key=lambda pair: pair[0].account_id,
    )
    if (
        sorted(
            ((l.account, l.amount_minor) for l in credit),
            key=lambda pair: pair[0].account_id,
        )
        != expected_lines
    ):
        issues.append("PRIZE_CREDIT_BINDING_MISMATCH")
    if spec.journal.semantic_identity != f"prize:{spec.schedule_id}:{spec.revision_id}":
        issues.append("PRIZE_SEMANTIC_IDENTITY_MISMATCH")
    if spec.approval.proposal_digest != proposal_fingerprint(spec):
        issues.append("PROPOSAL_DIGEST_MISMATCH")
    return Review(tuple(sorted(set(issues))))
