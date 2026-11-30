"""Authenticated diagnostic snapshots on disposable databases only; no repair or posting."""

from pathlib import Path
from contextlib import closing
import hashlib
import sqlite3
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import event, text

from tests.test_financial_operations import ops, password_hash
from tests.test_tournament_v1 import (
    v1,
    create,
    register,
    fee_reference,
    finished,
    rows,
    key,
    EVIDENCE,
)
from app.services.tournament_custody import (
    TournamentCustodyDiagnostics,
    PrincipalReviewSnapshot,
    principal_diagnostics,
    FundingReferenceSnapshot,
    funding_reference_diagnostics,
)
from app.services.financial_wallets import FinancialError
from app.services.financial_operations import OperationDenied
from app.models import User, FinancialWallet, Player
from app.database import make_engine
from app.tournament_v1_schema import TRIGGERS as V1_TRIGGERS
from app.tournament_financial_schema import TRIGGERS as REVIEW_TRIGGERS
from app.financial_schema import TRIGGERS as WALLET_TRIGGERS
from app.operation_schema import OPERATION_TRIGGERS
from scripts.verify_migrations import snapshot


def inspect(f, p):
    return TournamentCustodyDiagnostics(f.engine).inspect(f.admin.token, p)


def codes(report):
    return {d.code for d in report.diagnostics}


def database_snapshot(f):
    with closing(
        sqlite3.connect(Path(f.engine.url.database).as_uri() + "?mode=ro", uri=True)
    ) as db:
        return snapshot(db)


def corrupt_fact(f, record_id, sql, parameters):
    # Simulate offline corruption only in this disposable fixture, then restore exact protection.
    name = "tournament_v1_records_update_blocked"
    with f.engine.begin() as db:
        db.exec_driver_sql("DROP TRIGGER " + name)
        db.execute(text(sql), parameters)
        db.exec_driver_sql(V1_TRIGGERS[name])


def test_empty_metadata_is_consistent_but_financial_readiness_is_false(v1):
    f = v1
    p = create(f)
    report = inspect(f, p)
    assert report.metadata_consistent and not report.financial_activation_enabled
    assert (
        report.custody_account_id is None and report.observed_posted_debits_minor == 0
    )
    assert {"BALANCED_CUSTODY_ACCOUNT_UNAVAILABLE", "TOKEN_POLICY_UNRESOLVED"} <= codes(
        report
    )


def test_fee_provenance_and_all_diagnostics_execute_zero_database_writes(v1):
    f = v1
    p = create(f)
    fee_reference(f, p)
    before = database_snapshot(f)
    seen = []

    def prohibit(connection, cursor, statement, parameters, context, many):
        sql = statement.strip().lower()
        seen.append(sql)
        assert not sql.startswith(
            (
                "insert",
                "update",
                "delete",
                "replace",
                "create",
                "drop",
                "alter",
                "begin immediate",
            )
        ), sql

    event.listen(f.engine, "before_cursor_execute", prohibit)
    try:
        report = inspect(f, p)
    finally:
        event.remove(f.engine, "before_cursor_execute", prohibit)
    assert database_snapshot(f) == before
    assert any(s == "begin" for s in seen) and seen
    assert report.metadata_consistent, codes(report)
    assert report.observed_posted_debits_minor == 100
    assert "MISSING_INDEPENDENT_SETTLEMENT_EVIDENCE" in codes(report)
    assert not report.financial_activation_enabled


def test_real_authentication_role_and_deactivation_are_required(v1):
    f = v1
    p = create(f)
    service = TournamentCustodyDiagnostics(f.engine)
    with pytest.raises(HTTPException) as error:
        service.inspect("invalid-token", p)
    assert error.value.status_code == 401
    with pytest.raises(HTTPException) as error:
        service.inspect(f.owner.token, p)
    assert error.value.status_code == 403
    with pytest.raises(OperationDenied):
        service.inspect(f.organiser.token, p)
    with pytest.raises(OperationDenied):
        service.inspect(f.admin.token, str(uuid4()))
    with f.sessions() as db:
        db.get(User, f.admin.id).is_active = False
        db.commit()
    with pytest.raises(HTTPException) as error:
        service.inspect(f.admin.token, p)
    assert error.value.status_code == 401


def test_current_player_link_and_wallet_ledger_drift_are_diagnosed_not_repaired(v1):
    f = v1
    p = create(f)
    fee_reference(f, p)
    with f.sessions() as db:
        db.get(User, f.owner.id).player_id = None
        db.get(Player, f.owner.pid).balance = 1.0
        db.get(FinancialWallet, f.owner.wallet.id).balance_minor += 1
        db.commit()
    before = database_snapshot(f)
    report = inspect(f, p)
    assert {
        "FUNDING_OWNER_LINK_STALE",
        "WALLET_LEDGER_BALANCE_INCONSISTENT",
        "LEGACY_ACTIVITY_REQUIRES_REVIEW",
    } <= codes(report)
    assert not report.metadata_consistent and database_snapshot(f) == before


def test_missing_original_obligation_and_consent_are_diagnosed(v1):
    f = v1
    p = create(f)
    reg, ref, _ = fee_reference(f, p)
    delete = "tournament_v1_requests_delete_blocked"
    with f.engine.begin() as db:
        db.exec_driver_sql("DROP TRIGGER " + delete)
        db.execute(
            text(
                "DELETE FROM tournament_v1_requests WHERE record_id=:id AND action='REGISTER'"
            ),
            {"id": reg},
        )
        db.exec_driver_sql(V1_TRIGGERS[delete])
    assert "OWNER_CONSENT_REFERENCE_MISSING" in codes(inspect(f, p))
    corrupt_fact(
        f,
        ref,
        "UPDATE tournament_v1_records SET parent_id=NULL WHERE id=:id",
        {"id": ref},
    )
    before = database_snapshot(f)
    assert "FUNDING_OBLIGATION_OR_REGISTRATION_MISSING" in codes(inspect(f, p))
    assert database_snapshot(f) == before


def test_source_scope_tampering_and_false_settlement_claim_are_diagnosed(v1):
    f = v1
    p = create(f)
    _, ref, _ = fee_reference(f, p)
    corrupt_fact(
        f,
        ref,
        "UPDATE tournament_v1_records SET pool_id=NULL,data_json='{}' WHERE id=:id",
        {"id": ref},
    )
    assert {"FUNDING_POOL_SCOPE_MISMATCH", "UNSUPPORTED_SETTLEMENT_ASSERTION"} <= codes(
        inspect(f, p)
    )


def test_missing_and_altered_integrity_triggers_fail_closed(v1):
    f = v1
    p = create(f)
    for statements in (
        WALLET_TRIGGERS,
        OPERATION_TRIGGERS,
        REVIEW_TRIGGERS,
        V1_TRIGGERS,
    ):
        name = next(iter(statements))
        with f.engine.begin() as db:
            db.exec_driver_sql("DROP TRIGGER " + name)
        with pytest.raises(FinancialError):
            inspect(f, p)
        with f.engine.begin() as db:
            db.exec_driver_sql(statements[name])
    name = "tournament_v1_records_update_blocked"
    with f.engine.begin() as db:
        db.exec_driver_sql("DROP TRIGGER " + name)
        db.exec_driver_sql(
            "CREATE TRIGGER "
            + name
            + " BEFORE UPDATE ON tournament_v1_records BEGIN SELECT 1; END"
        )
    with pytest.raises(FinancialError):
        inspect(f, p)


def test_stale_approvals_superseded_schedules_and_malformed_records(v1, monkeypatch):
    f = v1
    p, revision, matches = finished(f, monkeypatch, 2)
    f.v1.approve_results(f.admin.token, p, revision, idempotency_key=key())
    schedule = f.v1.payout_schedule_preview(
        f.organiser.token,
        p,
        revision,
        hypothetical_distributable_minor=101,
        idempotency_key=key(),
    )
    report = inspect(f, p)
    assert report.metadata_consistent and report.hypothetical_prize_minor == 101
    assert "HYPOTHETICAL_PRIZE_NOT_FUNDED" in codes(report)
    f.v1.lock_results(
        f.organiser.token,
        p,
        [f.owner.pid, f.other.pid],
        final_match_id=matches[-1],
        evidence_digest=EVIDENCE,
        idempotency_key=key(),
    )
    report = inspect(f, p)
    assert {"STALE_RESULTS_APPROVAL", "PAYOUT_SCHEDULE_SUPERSEDED"} <= codes(report)
    assert report.hypothetical_prize_minor == 0
    corrupt_fact(
        f,
        schedule,
        "UPDATE tournament_v1_records SET data_json='[]' WHERE id=:id",
        {"id": schedule},
    )
    assert "PRIZE_SNAPSHOT_INVALID" in codes(inspect(f, p))


def test_principal_overallocation_and_duplicate_funding_projection_diagnostics():
    for values, code in (
        ((100, 70, 20, 11), "REFUND_PRINCIPAL_OVERALLOCATION"),
        ((100, 101, 0, 0), "REFUND_PRINCIPAL_OVERALLOCATION"),
        ((True, 0, 0, 0), "INVALID_REFUND_PRINCIPAL"),
    ):
        assert (
            principal_diagnostics(PrincipalReviewSnapshot("test-only", *values))[0].code
            == code
        )
    assert not principal_diagnostics(
        PrincipalReviewSnapshot("test-only", 100, 20, 30, 50)
    )
    refs = (
        FundingReferenceSnapshot("a", "operation", "receipt"),
        FundingReferenceSnapshot("b", "operation", "other-receipt"),
    )
    assert {d.code for d in funding_reference_diagnostics(refs)} == {
        "DUPLICATE_FUNDING_REFERENCE"
    }
    assert (
        funding_reference_diagnostics((FundingReferenceSnapshot("a", None, None),))[
            0
        ].code
        == "FUNDING_IDENTITY_MISSING"
    )


def test_unexpected_operation_with_review_identity_is_reported(v1):
    f = v1
    p = create(f)
    _, ref, operation = fee_reference(f, p)
    # Corrupt a money key offline on a disposable database, restore its original trigger.
    with f.engine.begin() as db:
        names = [
            name
            for name, sql in OPERATION_TRIGGERS.items()
            if "BEFORE UPDATE ON financial_operations" in sql
        ]
        assert names
        for name in names:
            db.exec_driver_sql("DROP TRIGGER " + name)
        db.execute(
            text("UPDATE financial_operations SET idempotency_key=:key WHERE id=:id"),
            {"key": p, "id": operation.id},
        )
        for name in names:
            db.exec_driver_sql(OPERATION_TRIGGERS[name])
    assert "UNEXPECTED_FINANCIAL_OPERATION" in codes(inspect(f, p))


@pytest.fixture
def preservation_database(v1, tmp_path):
    """Fully prepared synthetic reference DB, never the ignored application database."""
    f = v1
    policy = create(f)
    _, reference, _ = fee_reference(f, policy)
    f.v1.request_refund_review(
        f.owner.token, policy, reference, amount_minor=30, idempotency_key=key()
    )
    f.v1.review_sponsorship(
        f.admin.token, policy, evidence_digest=EVIDENCE, idempotency_key=key()
    )
    # All service transactions committed. Close pooled handles before the backup.
    f.engine.dispose()
    source = Path(f.engine.url.database)
    database = tmp_path / "custody-preservation.sqlite3"
    assert source != database and database.is_relative_to(tmp_path)
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as source_db:
        with closing(sqlite3.connect(database)) as prepared:
            # SQLite backup includes committed WAL contents, schema and all triggers.
            source_db.backup(prepared)
            prepared.commit()
            # No live reader exists on the copy. Normalise/checkpoint it before evidence.
            assert prepared.execute("PRAGMA journal_mode=DELETE").fetchone() == (
                "delete",
            )
            assert prepared.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
            assert prepared.execute("PRAGMA foreign_key_check").fetchall() == []
    readonly_engine = make_engine(
        f"sqlite:///file:{database.as_posix()}?mode=ro&uri=true"
    )
    try:
        yield database, readonly_engine, f.admin.token, policy
    finally:
        readonly_engine.dispose()


def preservation_files(database):
    # Missing sidecars are evidence too; never ignore a WAL containing committed data.
    paths = (database,) + tuple(
        database.with_name(database.name + suffix)
        for suffix in ("-wal", "-shm", "-journal")
    )
    return {
        path.name: (
            hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None
        )
        for path in paths
    }


def test_original_database_is_preserved_by_readonly_diagnostics(preservation_database):
    database, readonly_engine, token, policy = preservation_database

    def read_snapshot():
        with closing(
            sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)
        ) as connection:
            assert connection.execute("PRAGMA journal_mode").fetchone() == ("delete",)
            assert connection.execute(
                "SELECT state, cleared_minor, spendable_minor "
                "FROM tournament_pool_accounts WHERE policy_id=?",
                (policy,),
            ).fetchall() == [("NON_SPENDABLE", 0, 0)]
            return snapshot(connection)

    before_rows = read_snapshot()
    assert len(before_rows["financial_operations"]) == 2
    assert len(before_rows["financial_ledger_entries"]) == 2
    assert before_rows["financial_operation_audit"]
    assert before_rows["tournament_v1_records"]
    before_files = preservation_files(database)
    assert before_files[database.name] is not None
    assert all(
        value is None for name, value in before_files.items() if name != database.name
    )
    statements = []

    def prohibit_writes(connection, cursor, statement, parameters, context, many):
        sql = statement.strip().lower()
        statements.append(sql)
        # No DML, DDL, CTE writes, write transaction, mutating PRAGMA or ATTACH.
        assert (
            sql == "begin"
            or sql.startswith("select ")
            or (sql.startswith("pragma ") and "=" not in sql)
        ), sql

    event.listen(readonly_engine, "before_cursor_execute", prohibit_writes)
    try:
        report = TournamentCustodyDiagnostics(readonly_engine).inspect(token, policy)
    finally:
        event.remove(readonly_engine, "before_cursor_execute", prohibit_writes)
        # Hashes/snapshots are compared only after the diagnostic connection closes.
        readonly_engine.dispose()
    assert statements and "begin" in statements
    assert any("tournament_v1_policies" in sql for sql in statements)
    assert report.metadata_consistent, codes(report)
    assert report.observed_posted_debits_minor == 100
    assert report.refund_review_minor == 30
    assert not report.financial_activation_enabled
    assert report.custody_account_id is None
    assert read_snapshot() == before_rows
    assert preservation_files(database) == before_files


def test_client_settlement_assertions_do_not_enable_financial_http_writes(v1):
    from fastapi.testclient import TestClient
    from app.main import app
    from app.database import get_db

    f = v1
    p = create(f)
    previous = app.dependency_overrides.get(get_db)

    def database():
        with f.sessions() as db:
            yield db

    app.dependency_overrides[get_db] = database
    before = database_snapshot(f)
    try:
        with TestClient(app) as client:
            for actor in (f.owner, f.organiser, f.admin):
                headers = {"Authorization": "Bearer " + actor.token}
                for operation in ("deposit", "withdraw"):
                    response = client.post(
                        f"/players/{actor.pid}/{operation}",
                        json={"amount": 1, "settled": True, "approved": True},
                        headers=headers,
                    )
                    assert response.status_code == 403
                    assert (
                        response.json()["detail"]["code"]
                        == "FINANCIAL_OPERATIONS_DISABLED"
                    )
            assert (
                client.post(
                    "/custody/transfers",
                    json={"policy_id": p, "settled": True},
                    headers={"Authorization": "Bearer " + f.admin.token},
                ).status_code
                == 404
            )
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous
    assert database_snapshot(f) == before


def test_null_financial_references_produce_diagnostics_without_warning_or_repair(v1):
    f = v1
    p = create(f)
    _, ref, _ = fee_reference(f, p)
    name = "tournament_v1_records_update_blocked"
    with f.engine.begin() as db:
        db.exec_driver_sql("PRAGMA ignore_check_constraints=ON")
        db.exec_driver_sql("DROP TRIGGER " + name)
        db.execute(
            text("UPDATE tournament_v1_records SET operation_id=NULL WHERE id=:id"),
            {"id": ref},
        )
        db.exec_driver_sql(V1_TRIGGERS[name])
        db.exec_driver_sql("PRAGMA ignore_check_constraints=OFF")
    before = database_snapshot(f)
    report = inspect(f, p)
    assert {"FUNDING_IDENTITY_MISSING", "FUNDING_OPERATION_MISSING"} <= codes(report)
    assert database_snapshot(f) == before
    with pytest.raises(OperationDenied):
        TournamentCustodyDiagnostics(f.engine).inspect(f.admin.token, None)
