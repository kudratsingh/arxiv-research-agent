"""Two-control sealed continuation and context-versus-answer regressions."""

import os
from copy import deepcopy
from datetime import UTC, datetime, timedelta

import pytest
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from src.workspace.admission import AdmissionError
from src.workspace.assistance_comparison_contract import normalize
from src.workspace.d5_adapter import initial_context
from src.workspace.d5_benchmark import read
from src.workspace.d5_comparison_transport import draft_payload
from src.workspace.d5_continuation_packet import (
    _upgrade,
    authorize_fixture,
    freeze,
    metadata,
    predecessor,
    record,
    template,
)
from src.workspace.d5_continuation_policy import (
    RESEARCH_REMAINDER_EXTENSION_ID,
    selected_limits,
    selected_stages,
)
from src.workspace.d5_fixture import install
from src.workspace.d5_repair_placement import configure, decode
from src.workspace.d5_report_binding import message_output
from src.workspace.d5_scope import valid_limits
from tests.d5_campaign_gate import storage
from tests.test_workspace_d5_launcher_recovery import ROOT, verify_launcher_packets

ARCHIVE = ROOT / "campaign-live-d5-three-research-relaunch-20261211T095152Z"
BASELINE = ARCHIVE / "READONLY-POST-RUN.json.gz"


def prospective_sealed(suffix):
    case = next(row for row in predecessor()["cases"] if row["id"].endswith(f"research-{suffix}"))
    return _upgrade(case, probe=False, extension_id=RESEARCH_REMAINDER_EXTENSION_ID)


def normalize_sealed(sealed, payload):
    return normalize(payload, list(sealed["units"]), sealed["response_purpose"], sealed["task_policy"])[1]


@pytest.mark.unit
def test_remainder_preserves_three_case_predecessor_and_failed_retrieval():
    lineage = metadata(RESEARCH_REMAINDER_EXTENSION_ID)["continuation_lineage"]
    limits = selected_limits(RESEARCH_REMAINDER_EXTENSION_ID)
    assert valid_limits(limits) and selected_stages(RESEARCH_REMAINDER_EXTENSION_ID) == ["C"]
    assert (limits["jobs"], limits["messages"], limits["counts"], limits["new_usd"]) == (2, 8, 8, "2.40")
    assert lineage["preceding_research_denominator"] == 3
    assert lineage["preceding_memory_result"] == "unresolved"
    assert lineage["preceding_retrieval_result"] == "failed"
    assert lineage["new_evaluation_denominator"] == 2
    assert lineage["preserved_original_evaluation_denominator"] == 8
    assert lineage["unrun_research_references"] == [
        "campaign-eval-research-verification", "campaign-eval-research-insufficient",
    ]


@pytest.mark.unit
def test_verification_context_only_and_partial_require_different_placements():
    sealed = prospective_sealed("verification")
    context = initial_context(sealed)
    payload = draft_payload(context, long=False)
    row = payload["response"]["coverage"]["p1"]
    row["context_claim_ids"] = row["answer_claim_ids"]
    row["answer_claim_ids"] = []
    draft_schema = sealed["candidate_initial_wire"]["output_config"]["format"]["schema"]
    Draft202012Validator(draft_schema).validate(payload)
    with pytest.raises(ValidationError, match="partial_requires_answer_and_real_remaining_gaps"):
        normalize_sealed(sealed, payload)

    row["status"] = "lacks_evidence"
    Draft202012Validator(draft_schema).validate(payload)
    assert normalize_sealed(sealed, payload)["p1"]["answer_claim_ids"] == []
    assert normalize_sealed(sealed, payload)["p1"]["context_claim_ids"] == row["context_claim_ids"]
    repair_context = {**context, "phase":"repair", "repair_placement_revision":sealed["repair_placement_revision"]}
    repair = deepcopy(payload)
    response = repair["response"]
    for i, claim in enumerate(response["claims"], 1):
        claim["placements"] = [
            {"part_id": part, "role": role}
            for part, coverage in response["coverage"].items()
            for role in ("answer", "context") if f"c{i}" in coverage[f"{role}_claim_ids"]
        ]
    for coverage in response["coverage"].values():
        del coverage["answer_claim_ids"], coverage["context_claim_ids"]
    configure(repair_context, sealed)
    Draft202012Validator(repair_context["output_schema"]).validate(repair)
    assert normalize_sealed(sealed, decode(repair, repair_context)) == normalize_sealed(sealed, payload)
    response["coverage"]["p1"]["status"] = "partial"
    with pytest.raises(ValidationError, match="partial_requires_answer_and_real_remaining_gaps"):
        normalize_sealed(sealed, decode(repair, repair_context))

    honest_partial = deepcopy(payload)
    row = honest_partial["response"]["coverage"]["p1"]
    row.update(status="partial", answer_claim_ids=[row["context_claim_ids"].pop(0)])
    assert normalize_sealed(sealed, honest_partial)["p1"]["status"] == "partial"
    row["gap_reasons"] = ["none"]
    with pytest.raises(ValidationError, match="partial_requires_answer_and_real_remaining_gaps"):
        normalize_sealed(sealed, honest_partial)


@pytest.mark.unit
def test_insufficient_is_full_abstention_and_forbids_context_claim_references():
    sealed = prospective_sealed("insufficient")
    payload = draft_payload(initial_context(sealed))
    schema = Draft202012Validator(sealed["candidate_initial_wire"]["output_config"]["format"]["schema"])
    schema.validate(payload)
    assert payload["response"]["reason"] == "application_context_required"
    assert set(payload["response"]["context_requests"]) == set(sealed["task_policy"]["missing_context"])
    assert all(not part["answer_claim_ids"] and not part["context_claim_ids"] for part in normalize_sealed(sealed, payload).values())
    payload["response"]["coverage"]["p1"]["context_claim_ids"] = ["c1"]
    assert not schema.is_valid(payload)
    with pytest.raises(ValidationError):
        normalize_sealed(sealed, payload)


@pytest.mark.unit
def test_archived_retrieval_repair_remains_rejected():
    if not ARCHIVE.exists():
        pytest.skip("requires the permanent immutable live archive")
    results = read(ARCHIVE / "results/results.json")
    key = "continuation-v20-research-retrieval"
    assert results["case_census"][key]["state"] == "failed"
    sealed = read(ARCHIVE / "FROZEN-PACKET.json.gz")["cases"][0]["sealed"]
    contact = results["raw_results"][key]["contacts"][-1]
    assert contact["stage"] == "repair"
    canonical = message_output(contact)
    assert canonical["response"]["coverage"]["p3"]["answer_claim_ids"] == []
    with pytest.raises(ValidationError, match="partial_requires_answer_and_real_remaining_gaps"):
        normalize_sealed(sealed, canonical)


def rehearse_remainder(store, output):
    snapshot = read(BASELINE)
    install(store, snapshot, fixture=True)
    packet = freeze(store, snapshot, research_remainder=True,
                    historical_probe_evidence=read(ARCHIVE / "HISTORICAL-PROBE-VERDICTS.json"))
    prior = read(ARCHIVE / "FROZEN-PACKET.json.gz")
    assert packet["cases"] == prior["cases"][1:]
    assert packet["schedule"] == prior["schedule"][1:]
    assert packet["development_reuse"] == prior["development_reuse"]
    auth = template(packet)
    assert auth["stages"] == ["C"] and auth["programme_limits"]["new_jobs"] == 70
    assert auth["limits"]["new_usd"] == "2.40" and not auth["capacity_amendment_approved"]
    now = datetime.now(UTC)
    candidate = {**auth, "approved": True, "approved_at": now.isoformat(),
                 "expires_at": min(now+timedelta(hours=1), datetime.fromisoformat(auth["programme_expires_at"])).isoformat(),
                 "approved_by":"Synthetic offline", "approval_source":"Disposable fixture",
                 "authorization_kind":"offline_fixture", "transport_mode":"mock",
                 "historical_uncertainty_exception_approved":True}
    with pytest.raises(AdmissionError, match="continuation_exact_external_authorization_required"):
        record(store, packet, {**candidate, "compare_recheck_reuse_approved": True})
    with pytest.raises(AdmissionError, match="continuation_explicit_compare_recheck_approval_required"):
        record(store, packet, {**candidate, "learn_recheck_reuse_approved": True})
    authorize_fixture(store, packet)
    receipt = verify_launcher_packets(store, packet, output)
    assert receipt["mock_messages"] == receipt["exact_paired_mock_counts"] == 8
    child = read(output / "results/CHILD-IMPORT-PREFLIGHT.json")
    assert child["network_blocked"] and child["pins"]["jsonschema"] == "4.26.0"
    return packet


@pytest.mark.integration
@pytest.mark.timeout(240)
def test_exact_remainder_launcher(monkeypatch, tmp_path):
    if not (BASELINE.exists() and os.environ.get("WORKSPACE_TEST_POSTGRES_URL")):
        pytest.skip("requires the sealed live archive and disposable test Postgres")
    monkeypatch.setenv("WORKSPACE_D5_OFFLINE", "1")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "local-preview-disabled")
    monkeypatch.setenv("PGTZ", "UTC")
    with storage() as store:
        rehearse_remainder(store, tmp_path)
