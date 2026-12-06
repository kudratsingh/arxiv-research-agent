"""Regression tests for the sealed 401 successor and isolated key selection."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from src.workspace import d5_continuation_authority as authority
from src.workspace.admission import AdmissionError, _digest
from src.workspace.d5_qualification_secret import qualification_environment


@pytest.mark.unit
def test_new_scope_inherits_the_original_window_without_renewing_it():
    start = datetime(2026, 12, 12, 20, tzinfo=UTC)
    end = datetime.fromisoformat(authority.AUTHENTICATION_PROGRAMME_EXPIRY)
    fields = authority.window_fields(authority.AUTHENTICATION_EXTENSION_ID)
    assert fields["stopped_authentication"] == authority.STOPPED_AUTHENTICATION
    assert fields["expiry_policy"]["programme_renewal"] is False
    receipt = {
        "approved_at": start.isoformat(),
        "expires_at": end.isoformat(),
        "programme_expires_at": end.isoformat(),
    }
    assert authority.valid_window(receipt, False, start, fixed_end=fields["programme_expiry"])
    for changed in (
        {"programme_window_approved": True},
        {"expires_at": (end + timedelta(seconds=1)).isoformat()},
        {"programme_expires_at": (end + timedelta(days=1)).isoformat()},
    ):
        assert not authority.valid_window(
            {**receipt, **changed}, False, start, fixed_end=fields["programme_expiry"]
        )
    assert not authority.valid_window(receipt, False, end, fixed_end=fields["programme_expiry"])


@pytest.mark.unit
def test_authentication_parent_contract_binds_all_five_rows(monkeypatch):
    keys = ("authority_row", "scope_row", "job_row", "case_row", "reservation_row")
    rows = tuple({"name": key} for key in keys)
    for key, row in zip(keys, rows, strict=True):
        monkeypatch.setitem(authority.STOPPED_AUTHENTICATION, key, _digest(row))

    def conn(value):
        def execute(sql, args):
            assert "s.state='stopped'" in sql and "NOT EXISTS" in sql
            assert args[0] == authority.WINDOW_EXTENSION_ID
            return SimpleNamespace(fetchall=lambda: value)

        return SimpleNamespace(execute=execute)

    authority.validate_authentication_stop(conn([rows]))
    for idx in range(len(rows)):
        altered = (*rows[:idx], {"changed": True}, *rows[idx + 1 :])
        with pytest.raises(AdmissionError, match="stopped_authentication_receipt_drift"):
            authority.validate_authentication_stop(conn([altered]))
    for result in ([], [rows, rows]):
        with pytest.raises(AdmissionError, match="stopped_authentication_receipt_drift"):
            authority.validate_authentication_stop(conn(result))


@pytest.mark.unit
def test_child_uses_only_the_selected_env_file_and_does_not_log(tmp_path, monkeypatch, capsys):
    path = tmp_path / ".env"
    path.write_text(
        "# designated isolated credential\nANTHROPIC_API_KEY='fixture-replacement-value'\n"
    )
    path.chmod(0o600)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "stale-ambient-value")
    monkeypatch.setenv("WORKSPACE_D5_OFFLINE", "1")
    env = qualification_environment(path)
    assert env["ANTHROPIC_API_KEY"] == "fixture-replacement-value"
    assert "WORKSPACE_D5_OFFLINE" not in env
    assert qualification_environment(path)["ANTHROPIC_API_KEY"] == "fixture-replacement-value"
    assert capsys.readouterr() == ("", "")
    path.chmod(0o644)
    with pytest.raises(AdmissionError, match="private_credential_file_required"):
        qualification_environment(path)


@pytest.mark.unit
@pytest.mark.parametrize(
    ("contents", "error"),
    [
        ("", "single_credential_assignment"),
        ("ANTHROPIC_API_KEY=local-preview-disabled\n", "invalid_credential_assignment"),
        ("ANTHROPIC_API_KEY=one\nANTHROPIC_API_KEY=two\n", "single_credential_assignment"),
        ("ANTHROPIC_API_KEY=$(unexpected)\n", "invalid_credential_assignment"),
    ],
)
def test_bad_secret_input_is_refused_without_disclosure(tmp_path, contents, error):
    path = tmp_path / ".env"
    path.write_text(contents)
    path.chmod(0o600)
    with pytest.raises(AdmissionError, match=error):
        qualification_environment(path)


@pytest.mark.integration
def test_successor_count_rejection_stops_without_opening_the_original_scope(monkeypatch):
    import asyncio
    from pathlib import Path

    import httpx

    from src.workspace.d5_benchmark import read
    from src.workspace.d5_campaign import run
    from src.workspace.d5_continuation_packet import authorize_fixture, freeze, template
    from src.workspace.d5_fixture import install
    from tests.d5_campaign_gate import storage

    archive = (
        Path.home() / "Machine-Learning-Projects/arxiv-evidence/d5-v20-auth-successor-20261206"
    )
    snapshot_path = archive / "LIVE-READONLY-BASELINE.json.gz"
    if not snapshot_path.exists():
        pytest.skip("sealed owner-local post-401 snapshot not available")
    snapshot = read(snapshot_path)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "local-preview-disabled")
    monkeypatch.setenv("WORKSPACE_D5_OFFLINE", "1")
    monkeypatch.setenv("PGTZ", "UTC")
    import datetime as datetime_module

    from src.workspace import (
        admission,
        d5_adapter,
        d5_authorization,
        d5_continuation_packet,
        d5_deadlines,
        d5_scope,
        measurement,
        provider_adapter,
        qualification_accounting,
    )

    class FixtureClock(datetime):
        @classmethod
        def now(cls, tz=None):
            instant = datetime(2026, 12, 6, 8, tzinfo=UTC)
            return instant.astimezone(tz) if tz else instant.replace(tzinfo=None)

    for module in (
        datetime_module,
        admission,
        authority,
        d5_adapter,
        d5_authorization,
        d5_continuation_packet,
        d5_deadlines,
        d5_scope,
        measurement,
        provider_adapter,
        qualification_accounting,
    ):
        monkeypatch.setattr(module, "datetime", FixtureClock)

    contacts = []

    def reject_count(request):
        contacts.append(str(request.url))
        assert request.url.path == "/v1/messages/count_tokens"
        return httpx.Response(
            401,
            json={
                "type": "error",
                "error": {"type": "authentication_error", "message": "fixture only"},
                "request_id": "synthetic-401",
            },
        )

    with storage() as store:
        install(store, snapshot, fixture=True)
        packet = freeze(store, snapshot, authentication_successor=True)
        proposed = template(packet)
        assert proposed["approved"] is False
        assert proposed["programme_expires_at"] == authority.AUTHENTICATION_PROGRAMME_EXPIRY
        with store.pool.connection() as conn, conn.transaction(force_rollback=True):
            conn.execute(
                "UPDATE workspace_d5_scopes SET state='revoked' WHERE scope_id=%s",
                (authority.STOPPED_AUTHENTICATION["scope_id"],),
            )
            with pytest.raises(AdmissionError, match="stopped_authentication_receipt_drift"):
                authority.validate_proposal(conn, packet["campaign_extension"], fresh=True)
        receipt = authorize_fixture(store, packet)
        assert receipt["activation"]["duplicate"] is False
        with store.pool.connection() as conn:
            current, core = authority.active(conn, authority.PROGRAM_ID)
            assert core["extension_id"] == authority.AUTHENTICATION_EXTENSION_ID
            assert current["scope_id"] == proposed["scope_id"]
            parent = next(
                row
                for row in snapshot["recorded_keyed_continuations"]
                if row["scope_id"] == authority.STOPPED_AUTHENTICATION["scope_id"]
            )
            assert authority.active(conn, authority.PROGRAM_ID, parent["proposal_digest"]) is None

        report = asyncio.run(
            run(store, packet, offline=True, transport_factory=lambda _: reject_count)
        )
        assert len(contacts) == 1 and report["scope_state"] == "stopped"
        assert report["stop"]["reason_code"] == "http_401"
        assert len(report["stop"]["remaining_cases"]) == 9
        ledger = report["accounting"]
        assert ledger["new_scope"]["counts"] == 1 and ledger["new_scope"]["messages"] == 0
        assert ledger["new_scope"]["unknown_usd"] == ledger["new_scope"]["known_usd"] == "0"
        assert ledger["retained_hold_usd"] == "2.275066"
        with pytest.raises(AdmissionError, match="active_external_authorization_required"):
            asyncio.run(run(store, packet, offline=True, transport_factory=lambda _: reject_count))
        assert len(contacts) == 1
        with store.pool.connection() as conn:
            authority.validate_authentication_stop(conn)
