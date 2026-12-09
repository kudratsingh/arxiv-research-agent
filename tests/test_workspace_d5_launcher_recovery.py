"""Drive the real approved launcher CLI against a pre-authorized disposable ledger."""

from __future__ import annotations

import os
import subprocess
import sys
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote

import pytest

from src.workspace.admission import AdmissionError, _digest
from src.workspace.d5_benchmark import read, write
from src.workspace.d5_continuation_authority import (
    BOUND_LEARN,
    LAUNCHER_PATH,
    UNUSED_PAIR_GRANT,
    revoke_external,
    validate_unused_pair,
)
from src.workspace.d5_continuation_packet import authorize_fixture, freeze, template
from src.workspace.d5_fixture import install
from tests.d5_campaign_gate import storage

ROOT = Path.home() / "Machine-Learning-Projects/arxiv-evidence"
UNUSED = ROOT / "campaign-live-d5-comparison-pair-20261209T105504Z"
BASELINE = ROOT / "d5-pair-launcher-recovery-20261209/LIVE-READONLY-BASELINE.json.gz"


def fixture_url(store):
    from psycopg.conninfo import conninfo_to_dict

    settings = conninfo_to_dict(store.pool.conninfo)
    options = quote(store.pool.kwargs["options"], safe="")
    user = quote(settings["user"], safe="")
    password = ":" + quote(settings["password"], safe="") if "password" in settings else ""
    return (
        f"postgresql://{user}{password}@{settings['host']}:{settings['port']}"
        f"/{settings['dbname']}?options={options}"
    )


@pytest.mark.integration
@pytest.mark.timeout(240)
def test_launch_recovery_cli_checks_exact_scope_then_runs_twenty_mock_pairs(monkeypatch, tmp_path):
    if not (BASELINE.exists() and os.environ.get("WORKSPACE_TEST_POSTGRES_URL")):
        pytest.skip("sealed read-only archive and disposable Postgres required")
    monkeypatch.setenv("WORKSPACE_D5_OFFLINE", "1")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "local-preview-disabled")
    monkeypatch.setenv("PGTZ", "UTC")
    snapshot = read(BASELINE)
    archived = read(UNUSED / "FROZEN-PACKET.json.gz")
    with storage() as store:
        install(store, snapshot, fixture=True)
        prospective = freeze(
            store, snapshot, launch_recovery=True,
            historical_probe_evidence=read(UNUSED / "HISTORICAL-PROBE-VERDICTS.json"),
        )
        exercise_launcher(store, prospective, archived, tmp_path)


def exercise_launcher(store, prospective, archived, tmp_path):
    auth = template(prospective)
    assert auth["capacity_amendment_approved"] is False
    assert auth["programme_limits"]["new_jobs"] == 70
    assert prospective["cases"] == archived["cases"]
    assert prospective["schedule"] == archived["schedule"]
    assert prospective["scoring"] == archived["scoring"]
    assert prospective["historical_probe_evidence"] == archived["historical_probe_evidence"]
    with pytest.raises(AdmissionError, match="continuation_prior_unused_pair_revocation_required"):
        authorize_fixture(store, prospective)
    closure = {
        "approved_by": "Synthetic closeout regression",
        "packet_digest": archived["packet_digest"],
        "scope_id": UNUSED_PAIR_GRANT["scope_id"],
    }
    revoke_external(store, archived, closure, unused_pair_only=True)
    authorize_fixture(store, prospective)
    assert prospective["development_reuse"] == BOUND_LEARN
    with store.pool.connection() as conn:
        closure_record = conn.execute(
            "SELECT record FROM workspace_d5_keyed_continuation_revocations WHERE record->>'scope_id'=%s",
            (UNUSED_PAIR_GRANT["scope_id"],),
        ).fetchone()[0]
    write(tmp_path / "SYNTHETIC-CLOSEOUT.json", closure_record)

    return verify_launcher_packets(store, prospective, tmp_path)


def verify_launcher_packets(store, prospective, tmp_path):
    """Exercise the shared launcher entry with the already registered mock grant."""
    auth = template(prospective)
    expected_jobs = len(prospective["schedule"])
    expected_pairs = expected_jobs * 4
    packet_file = tmp_path / "exact.json.gz"
    write(packet_file, prospective)
    mismatched = deepcopy(prospective)
    mismatched["created_at"] = (
        datetime.fromisoformat(prospective["created_at"]) + timedelta(seconds=1)
    ).isoformat()
    mismatched.pop("packet_digest")
    mismatched["packet_digest"] = _digest(mismatched)
    mismatched_file = tmp_path / "mismatched.json.gz"
    write(mismatched_file, mismatched)
    env = {
        **os.environ, "D5_POSTGRES_URL": fixture_url(store),
        "PYTHONPATH": os.pathsep.join((str(Path.cwd()), os.environ.get("PYTHONPATH", ""))),
    }

    def launch(path, target):
        return subprocess.run(
            [sys.executable, str(LAUNCHER_PATH), "run", "--offline-fixture",
             "--packet", str(path), "--out", str(target)],
            env=env, capture_output=True, text=True, timeout=180, check=False,
        )

    mismatch_out = tmp_path / "mismatched-results"
    refusal = launch(mismatched_file, mismatch_out)
    assert refusal.returncode == 1 and "d5_successor_active_unused_scope_required" in refusal.stderr
    assert not mismatch_out.exists()
    with store.pool.connection() as conn:
        assert not conn.execute(
            "SELECT 1 FROM workspace_generation_jobs WHERE owner=ANY(%s)",
            (auth["members"],),
        ).fetchone()
    out = tmp_path / "results"
    accepted = launch(packet_file, out)
    assert accepted.returncode == 0, accepted.stderr
    report = read(out / "results.json")
    assert list(report["case_census"]) == prospective["schedule"]
    assert report["stop"] is None and len(report["outcomes"]) == expected_jobs
    assert all(row["simulated"] for row in report["raw_results"].values())
    for row in report["raw_results"].values():
        counts, messages = row["contacts"][::2], row["contacts"][1::2]
        assert len(counts) == len(messages) == 4
        for count, message in zip(counts, messages, strict=True):
            assert count["endpoint"] == "messages/count_tokens"
            assert message["endpoint"] == "messages"
            assert count["request_digest"] == _digest(count["body"])
            assert count["generation_request_digest"] == message["request_digest"] == _digest(message["body"])
            assert count["body"] == {
                k: v for k, v in message["body"].items() if k not in {"max_tokens", "temperature"}
            }
    assert report["accounting"]["new_scope"]["messages"] == expected_pairs
    assert report["accounting"]["new_scope"]["counts"] == expected_pairs
    assert report["accounting"]["cumulative"]["funded_programme_jobs"] == 70
    historical = report["historical_development_evidence"]
    assert historical == prospective["development_reuse"]
    for evidence in (historical["learn"], historical["compare"]) if "learn" in historical else (historical,):
        assert evidence["quality_accepted"] is False
    assert report["denominators"]["probes_run_in_scope"] == 0
    with store.pool.connection() as conn:
        validate_unused_pair(conn, revocation_required=True)
    repeated = tmp_path / "repeat-results"
    duplicate = launch(packet_file, repeated)
    assert duplicate.returncode == 1 and "d5_successor_active_unused_scope_required" in duplicate.stderr
    assert not repeated.exists()

    receipt = {
        "packet_digest": prospective["packet_digest"],
        "application_commit": prospective["application_commit"],
        "authorized_cases": prospective["schedule"],
        "mismatched_packet_digest": mismatched["packet_digest"],
        "mismatched_packet_exit": refusal.returncode,
        "mismatched_packet_admission": "d5_successor_active_unused_scope_required",
        "mismatched_packet_funded_jobs": 0,
        "exact_packet_exit": accepted.returncode,
        "mock_messages": expected_pairs,
        "exact_paired_mock_counts": expected_pairs,
        "duplicate_packet_exit": duplicate.returncode,
        "recorded_programme_cap": 70,
        "historical_learn_quality_accepted": False,
        **({"historical_compare_quality_accepted": False} if "compare" in historical else {}),
        "provider_contacts": 0,
        "token_count_contacts": 0,
    }
    write(tmp_path / "CLI-VERIFICATION.json", receipt)
    return receipt
