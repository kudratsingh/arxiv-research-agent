"""Exact launcher and double development receipt gate for the three unrun controls."""

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from src.workspace.admission import AdmissionError
from src.workspace.d5_benchmark import read
from src.workspace.d5_continuation_authority import BOUND_COMPARE, BOUND_LEARN
from src.workspace.d5_continuation_packet import authorize_fixture, freeze, record, template
from src.workspace.d5_fixture import install
from tests.d5_campaign_gate import storage
from tests.test_workspace_d5_launcher_recovery import ROOT, verify_launcher_packets

ARCHIVE = ROOT / "campaign-live-d5-launch-recovery-20261209T125221Z"
BASELINE = ROOT / "d5-three-research-controls-20261209/LIVE-READONLY-BASELINE.json.gz"


def prepare_research_packet(store):
    assert os.environ.get("WORKSPACE_D5_OFFLINE") == "1"
    assert os.environ.get("ANTHROPIC_API_KEY") == "local-preview-disabled"
    snapshot = read(BASELINE)
    install(store, snapshot, fixture=True)
    return freeze(
        store, snapshot, research_only=True,
        historical_probe_evidence=read(ARCHIVE / "HISTORICAL-PROBE-VERDICTS.json"),
    )


def exercise_research_launcher(store, packet, out):
    old = read(ARCHIVE / "FROZEN-PACKET.json.gz")
    assert packet["schedule"] == old["schedule"][2:]
    assert packet["cases"] == old["cases"][2:]
    assert packet["historical_probe_evidence"] == old["historical_probe_evidence"]
    assert packet["development_reuse"] == {
        "use": "development_contract_only", "learn": BOUND_LEARN, "compare": BOUND_COMPARE,
    }
    assert packet["scoring"] == {**old["scoring"], "evaluation_denominator": 3}
    assert packet["continuation_lineage"]["preceding_memory_result"] == "unresolved"
    auth = template(packet)
    assert auth["stages"] == ["C"] and auth["programme_limits"]["new_jobs"] == 70
    assert not auth["capacity_amendment_approved"]
    assert not auth["learn_recheck_reuse_approved"] and not auth["compare_recheck_reuse_approved"]
    now = datetime.now(UTC)
    candidate = {
        **auth, "approved": True, "approved_at": now.isoformat(),
        "expires_at": (now + timedelta(hours=1)).isoformat(), "approved_by": "Synthetic offline",
        "approval_source": "Disposable synthetic test", "authorization_kind": "offline_fixture",
        "transport_mode": "mock", "historical_uncertainty_exception_approved": True,
    }
    with pytest.raises(AdmissionError, match="continuation_exact_external_authorization_required"):
        record(store, packet, {**candidate, "compare_recheck_reuse_approved": True})
    with pytest.raises(AdmissionError, match="continuation_explicit_compare_recheck_approval_required"):
        record(store, packet, {**candidate, "learn_recheck_reuse_approved": True})
    authorize_fixture(store, packet)
    proof = verify_launcher_packets(store, packet, Path(out))
    assert proof["mock_messages"] == proof["exact_paired_mock_counts"] == 12
    assert proof["historical_learn_quality_accepted"] is False
    assert proof["historical_compare_quality_accepted"] is False
    return proof


@pytest.mark.integration
@pytest.mark.timeout(240)
def test_research_only_launcher_requires_both_bound_contracts(monkeypatch, tmp_path):
    if not (BASELINE.exists() and os.environ.get("WORKSPACE_TEST_POSTGRES_URL")):
        pytest.skip("sealed read-only archive and disposable test Postgres required")
    monkeypatch.setenv("WORKSPACE_D5_OFFLINE", "1")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "local-preview-disabled")
    monkeypatch.setenv("PGTZ", "UTC")
    with storage() as store:
        packet = prepare_research_packet(store)
        exercise_research_launcher(store, packet, tmp_path)
