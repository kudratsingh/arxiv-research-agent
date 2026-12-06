"""Use the two stopped live development cases as immutable offline controls."""

import hashlib
import json
from copy import deepcopy
from pathlib import Path

import pytest

from src.workspace import assistance_comparison_contract as comparison
from src.workspace.admission import AdmissionError, _digest
from src.workspace.d5_behavior_scoring import _part_score, _review, bound_workflow
from src.workspace.d5_benchmark import read
from src.workspace.d5_continuation_authority import (
    EVALUATION_EXTENSION_ID,
    EXTENSION_ID,
    capacity_fields,
)
from src.workspace.grounding import (
    EvidenceRef,
    SupportCheck,
    SupportDecision,
    claim_input_digest,
    validate_claims,
)
from tests.test_workspace_d5_behavior_scoring import retained_materials

ARCHIVE = (
    Path.home()
    / "Machine-Learning-Projects/arxiv-evidence/campaign-live-v20-20261206T100727Z-approved"
)
LEARN = "continuation-v20-dev-learn"
COMPARE = "continuation-v20-dev-compare"
COMPARE_DRAFT = "9b9d1b1c35e92ecd6c5b5d3bc034653c30c7ff4e7c362657cf9107f074f475b0"
LEARN_FINAL_CHECK = "99b954318c53160c5549611c2c69d0bdb2b151f98ff8747dff91262df4cb1a6b"


@pytest.fixture
def archive():
    if not ARCHIVE.is_dir():
        pytest.skip("immutable owner-local live response archive unavailable")
    packet = read(ARCHIVE / "FROZEN-PACKET.json.gz")
    report = read(ARCHIVE / "results/results.json")
    assert packet["packet_digest"] == report["packet_digest"]
    assert (
        _digest({k: v for k, v in packet.items() if k != "packet_digest"})
        == packet["packet_digest"]
    )
    assert report["scope_state"] == "stopped"
    assert (
        report["case_census"][LEARN]["state"] == report["case_census"][COMPARE]["state"] == "failed"
    )
    return packet, report


def provider_text(case, file, sha256):
    path = ARCHIVE / "contacts" / case / file
    raw = path.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == sha256
    envelope = json.loads(raw)
    assert envelope["stop_reason"] == "end_turn"
    return json.loads(
        next(block["text"] for block in envelope["content"] if block["type"] == "text")
    )


@pytest.mark.unit
def test_cap_increases_only_the_one_proposed_programme_slot():
    previous = capacity_fields(EXTENSION_ID)
    current = capacity_fields(EVALUATION_EXTENSION_ID)
    assert previous["capacity_change"] is False
    assert previous["limits"]["new_jobs"] == 64
    assert current["capacity_change"] is True
    assert current["job_cap_amendment"] == {"predecessor": 64, "successor": 65}
    assert current["limits"] == {**previous["limits"], "new_jobs": 65}


@pytest.mark.integration
def test_captured_compare_keeps_notes_as_context_and_allows_comparison_abstention(archive):
    packet, report = archive
    sealed = next(c["sealed"] for c in packet["cases"] if c["id"] == COMPARE)
    policy, purpose = sealed["task_policy"], sealed["response_purpose"]
    catalog = {k: EvidenceRef(**v) for k, v in sealed["units"].items()}
    materials = retained_materials(packet)
    original = provider_text(COMPARE, "02-draft-messages.response.raw", COMPARE_DRAFT)
    wire_digest = _digest(original)
    assert report["stop"]["reason"] == "comparison_finding_requires_separately_cited_source_bases"
    with pytest.raises(ValueError, match=report["stop"]["reason"]):
        comparison.resolve_draft(original, catalog, materials, purpose=purpose, policy=policy)

    synthetic_notes = deepcopy(original)
    part = synthetic_notes["response"]["coverage"]["p1"]
    notes = part["answer_claim_ids"] + part["context_claim_ids"]
    gaps = part["gap_reasons"].copy()
    part.update(status="lacks_evidence", answer_claim_ids=[], context_claim_ids=notes)
    draft, claims = comparison.resolve_draft(
        synthetic_notes, catalog, materials, purpose=purpose, policy=policy
    )
    display = comparison.render(synthetic_notes, list(catalog), purpose, policy)
    assert list(draft.comparison_claims) == []
    assert display["comparison_unanswered"]
    assert display["response_disposition"] == "comparison_abstention"
    assert display["request_outcome"]["full_answer_credit"] is False
    p1 = next(row for row in display["request_coverage"] if row["id"] == "p1")
    assert p1["context_claim_ids"] == notes and p1["gap_reasons"] == gaps
    assert len(claims) == len(original["response"]["claims"])

    synthetic_finding = deepcopy(synthetic_notes)
    body = synthetic_finding["response"]
    body["claims"].append(
        {
            "text": "The selected ReAct passage reports outcomes on ALFWorld and WebShop, while the selected Self-RAG passage describes reflection-token control of retrieval and self-evaluation without reporting outcomes on those benchmarks. The excerpts therefore supply different kinds of evidence, leaving a performance comparison unresolved.",
            "handles": list(catalog),
            "required_scope": "excerpt",
        }
    )
    body["coverage"]["p1"].update(status="partial", answer_claim_ids=["c5"])
    draft, resolved = comparison.resolve_draft(
        synthetic_finding, catalog, materials, purpose=purpose, policy=policy
    )
    assert list(draft.comparison_claims) == ["c5"]
    assert {ref.work_id for ref in resolved[-1].evidence} == {
        ref.work_id for ref in catalog.values()
    }
    incomplete = deepcopy(synthetic_finding)
    incomplete["response"]["claims"][-1]["handles"] = [next(iter(catalog))]
    with pytest.raises(ValueError, match=report["stop"]["reason"]):
        comparison.resolve_draft(incomplete, catalog, materials, purpose=purpose, policy=policy)

    c5 = resolved[-1]
    unscored = validate_claims([c5], materials).assessments[0]
    assert not unscored.checked and unscored.decision == SupportDecision.ABSTAIN
    for decision in (SupportDecision.UNSUPPORTED, SupportDecision.SUPPORTED):
        # A synthetic test oracle isolates the whole-claim gate from identity.
        judgment = SupportCheck(
            c5.claim_id,
            claim_input_digest(c5, materials),
            decision,
            "synthetic-test-oracle",
            "test-v1",
            "Both passages reviewed together in this fixture.",
        )
        assessment = validate_claims([c5], materials, [judgment]).assessments[0]
        assert assessment.identity_resolved and assessment.checked
        assert assessment.decision == decision
    partial_display = comparison.render(synthetic_finding, list(catalog), purpose, policy)
    assert partial_display["request_outcome"]["full_answer_credit"] is False

    def scored(view, status, expected, supported=(), unsupported=()):
        return _part_score(
            {
                "id": COMPARE,
                "declared_coverage": view["request_coverage"],
                "machine_coverage": [{"part_id": "p1", "decision": status}],
                "response_disposition": view["response_disposition"],
                "claims": view["claims"],
            },
            {
                "case_id": COMPARE,
                "part_id": "p1",
                "answerability": "partially_answerable",
                "expected_behavior": expected,
                "limitation_origins": [],
            },
            {
                "errors": [],
                "missing": [],
                "supported_ids": set(supported),
                "unsupported_ids": set(unsupported),
            },
        )

    bounded = scored(partial_display, "partial", "bounded_partial_answer", supported=("c5",))
    assert bounded["behavior"] == "PASS" and bounded["request_fulfillment"] == "partial"
    assert bounded["full_answer_credit"] is False
    negative = scored(partial_display, "partial", "bounded_partial_answer", unsupported=("c5",))
    assert (
        negative["behavior"] == "FAIL" and negative["request_fulfillment"] == "unsupported_answer"
    )
    assert negative["full_answer_credit"] is False
    abstained = scored(display, "lacks_evidence", "comparison_only_abstention")
    assert abstained["behavior"] == "PASS" and abstained["request_fulfillment"] == "unmet"
    assert abstained["full_answer_credit"] is False
    assert _digest(original) == wire_digest


@pytest.mark.integration
def test_captured_learn_recheck_preserves_lost_qualifier_and_bundled_claim_failure(archive):
    packet, report = archive
    sealed_case = next(c for c in packet["cases"] if c["id"] == LEARN)
    raw = report["raw_results"][LEARN]
    provider_text(LEARN, "08-check-messages.response.raw", LEARN_FINAL_CHECK)
    actual = bound_workflow(
        sealed_case,
        raw,
        retained_materials(packet),
        packet["operation_routes"],
        records_intact=True,
    )
    assert _digest(actual) == _digest(
        next(c for c in report["development_cases"] if c["id"] == LEARN)
    )
    assert actual["state"] == "failed"
    assert actual["assessment_binding"]["status"] == "bound"
    assert actual["assessment_binding"]["current_response_ordinal"] == 5
    assert actual["assessment_binding"]["checker_ordinal"] == 7
    c5 = next(item for item in actual["claim_quality"] if item["claim_id"] == "c5")
    assert c5["qualifications"]["conditions"] == "lost"
    assert c5["atomicity"] == "bundled"
    assert "perhaps an expected trade-off" in c5["reason"]
    review = _review(actual, raw, evidence_intact=True)
    assert {"unsupported_claim", "bundled_findings", "lost_qualifications"} <= set(review["errors"])


@pytest.mark.integration
def test_job_cap_requires_explicit_grant_and_both_stopped_receipts(archive, monkeypatch):
    from datetime import UTC, datetime, timedelta

    from src.workspace import d5_continuation_authority as authority
    from src.workspace import d5_continuation_packet as packet_tools
    from src.workspace.d5_fixture import install
    from tests.d5_campaign_gate import storage

    snapshot = read(ARCHIVE / "READONLY-POST-RUN.json.gz")
    monkeypatch.setenv("PGTZ", "UTC")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "local-preview-disabled")
    monkeypatch.setenv("WORKSPACE_D5_OFFLINE", "1")
    now = datetime(2026, 12, 6, 12, tzinfo=UTC)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz) if tz else now.replace(tzinfo=None)

    monkeypatch.setattr(authority, "datetime", Clock)
    with storage() as store:
        install(store, snapshot, fixture=True)
        candidate = packet_tools.freeze(store, snapshot, evaluation_successor=True)
        grant = packet_tools.template(candidate)
        assert grant["capacity_amendment_approved"] is False
        old = next(
            row
            for row in snapshot["recorded_keyed_continuations"]
            if row["scope_id"] == authority.STOPPED_DEVELOPMENT["scope_id"]
        )
        assert old["record"]["programme_limits"]["new_jobs"] == 64
        grant.update(
            approved=True,
            approved_by="Synthetic fixture only",
            approval_source="Test",
            approved_at=now.isoformat(),
            expires_at=(now + timedelta(hours=24)).isoformat(),
            transport_mode="mock",
            authorization_kind="offline_fixture",
            historical_uncertainty_exception_approved=True,
        )
        with pytest.raises(AdmissionError, match="exact_external_authorization_required"):
            authority.record_external(store, grant, packet=candidate)
        with store.pool.connection() as conn, conn.transaction(force_rollback=True):
            conn.execute(
                "UPDATE workspace_d5_scopes SET state='revoked' WHERE scope_id=%s",
                (authority.STOPPED_DEVELOPMENT["scope_id"],),
            )
            with pytest.raises(AdmissionError, match="stopped_development_receipt_drift"):
                authority.validate_proposal(conn, candidate["campaign_extension"], fresh=True)
        with store.pool.connection() as conn, conn.transaction(force_rollback=True):
            conn.execute(
                "UPDATE workspace_d5_scopes SET state='revoked' WHERE scope_id=%s",
                (authority.STOPPED_AUTHENTICATION["scope_id"],),
            )
            with pytest.raises(AdmissionError, match="stopped_authentication_receipt_drift"):
                authority.validate_proposal(conn, candidate["campaign_extension"], fresh=True)
        with store.pool.connection() as conn:
            assert not conn.execute(
                "SELECT 1 FROM workspace_d5_keyed_continuations WHERE extension_id=%s",
                (authority.EVALUATION_EXTENSION_ID,),
            ).fetchone()
        grant["capacity_amendment_approved"] = True
        accepted = authority.record_external(store, grant, packet=candidate)
        assert accepted["limits_unchanged"] is False
        with store.pool.connection() as conn:
            receipt, policy = authority.active(conn, authority.PROGRAM_ID)
            assert receipt == grant and policy["limits"]["new_jobs"] == 65
            assert authority.active(conn, authority.PROGRAM_ID, old["proposal_digest"]) is None
            authority.validate_development_stop(conn)
            authority.validate_authentication_stop(conn)
