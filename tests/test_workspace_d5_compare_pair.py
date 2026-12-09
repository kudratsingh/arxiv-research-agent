"""Paired Compare repair through the SDK schema and the protected continuation."""

import json
import os
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from src.workspace.admission import AdmissionError
from src.workspace.d5_adapter import initial_context
from src.workspace.d5_benchmark import read
from src.workspace.d5_comparison_transport import draft_payload
from src.workspace.d5_continuation_policy import ROUTES
from src.workspace.d5_operations import wire
from src.workspace.d5_repair_placement import PAIR_REVISION, configure, decode
from src.workspace.provider_schema_compat import guard
from tests.test_workspace_d5_repair_placement import COMPARE, PUBLIC, placed, sample, validate

EVIDENCE = Path.home() / "Machine-Learning-Projects/arxiv-evidence"
ARCHIVE = EVIDENCE / "campaign-live-d5-repair-placement-20261209T035008Z"
SNAPSHOT = EVIDENCE / "d5-compare-two-source-20261209/LIVE-READONLY-BASELINE.json.gz"


def pair_wire(sealed):
    sealed = {**sealed, "repair_placement_revision": PAIR_REVISION}
    context = {**initial_context(sealed), "phase": "repair"}
    configure(context, sealed)
    request = wire(context, ROUTES)
    guard(request)
    return request, json.loads(request["messages"][0]["content"])


def structured(payload, units, *, abstain=False, from_legacy=False):
    """Explicit synthetic conversion, separate from the live evidence."""
    revised = deepcopy(payload) if from_legacy else placed(payload)
    response = revised["response"]
    p1 = response["coverage"]["p1"]
    p1["finding"] = None
    if abstain:
        p1["status"] = "lacks_evidence"
        for claim in response["claims"]:
            for placement in claim["placements"]:
                if placement["part_id"] == "p1":
                    placement["role"] = "context"
    else:
        finding = response["claims"].pop()
        assert {r["part_id"] for r in finding.pop("placements")} >= {"p1"}
        a, b = sorted(finding.pop("handles"), key=lambda h: units[h]["work_id"])
        p1["finding"] = {**finding, "source_a_handle": a, "source_b_handle": b}
    return revised


@pytest.mark.unit
def test_sdk_forces_distinct_selected_works_and_derived_partial_answer():
    packet = read(PUBLIC)
    sealed = sample(packet, COMPARE)
    request, context = pair_wire(sealed)
    schema = Draft202012Validator(request["output_config"]["format"]["schema"])
    candidate = structured(draft_payload(initial_context(sealed)), sealed["units"])
    schema.validate(candidate)
    canonical = decode(candidate, context)
    coverage = canonical["response"]["coverage"]["p1"]
    assert coverage == {
        "status": "partial",
        "gap_reasons": ["methods", "protocol"],
        "answer_claim_ids": ["c3"],
        "context_claim_ids": ["c1", "c2"],
    }
    draft, claims = validate(canonical, packet, sealed)
    assert tuple(draft.comparison_claims) == ("c3",)
    assert len({r.work_id for r in claims[-1].evidence}) == 2

    for mutation in ("same work", "unselected", "ordinary answer", "no finding", "invalid abstention"):
        bad = deepcopy(candidate)
        row = bad["response"]["coverage"]["p1"]
        if mutation == "same work":
            row["finding"]["source_b_handle"] = row["finding"]["source_a_handle"]
        elif mutation == "unselected":
            row["finding"]["source_b_handle"] = "unknown"
        elif mutation == "ordinary answer":
            bad["response"]["claims"][0]["placements"][-1] = {"part_id": "p1", "role": "answer"}
        elif mutation == "no finding":
            del row["finding"]
        else:
            row["status"] = "lacks_evidence"
        schema_errors = list(schema.iter_errors(bad))
        assert schema_errors, mutation
        with pytest.raises(AdmissionError, match="repair_(pair|claim_placement)"):
            decode(bad, context)


@pytest.mark.integration
def test_archive_fails_unchanged_and_synthetic_abstention_preserves_every_gap():
    if not ARCHIVE.is_dir():
        pytest.skip("immutable owner-local repair unavailable")
    packet = read(ARCHIVE / "FROZEN-PACKET.json.gz")
    sealed = sample(packet, COMPARE)
    actual = read(ARCHIVE / "results/results.json")["raw_results"][COMPARE]["contacts"][5]
    original_file = ARCHIVE / "contacts" / COMPARE / "06-repair-messages.response.raw"
    original = original_file.read_bytes()
    assert sha256(original).hexdigest() == actual["http_body_receipt"]["received_sha256"]
    legacy = json.loads(json.loads(original)["content"][0]["text"])
    old_context = json.loads(actual["body"]["messages"][0]["content"])
    Draft202012Validator(actual["body"]["output_config"]["format"]["schema"]).validate(legacy)
    with pytest.raises(ValueError, match="comparison_finding_requires_separately_cited_source_bases"):
        validate(decode(legacy, old_context), packet, sealed)

    request, context = pair_wire(sealed)
    schema = Draft202012Validator(request["output_config"]["format"]["schema"])
    assert not schema.is_valid(legacy)
    abstention = structured(legacy, sealed["units"], abstain=True, from_legacy=True)
    schema.validate(abstention)
    canonical = decode(abstention, context)
    p1 = canonical["response"]["coverage"]["p1"]
    assert p1["status"] == "lacks_evidence"
    assert p1["gap_reasons"] == legacy["response"]["coverage"]["p1"]["gap_reasons"]
    assert p1["answer_claim_ids"] == []
    assert p1["context_claim_ids"] == ["c1", "c2", "c3", "c4", "c5"]
    draft, _ = validate(canonical, packet, sealed)
    assert not draft.comparison_claims
    assert draft.abstention == "comparison_evidence_required"
    assert original_file.read_bytes() == original


@pytest.mark.integration
async def test_scope_requires_learn_approval_and_current_compare_and_preserves_negative(monkeypatch):
    if not (SNAPSHOT.exists() and os.environ.get("WORKSPACE_TEST_POSTGRES_URL")):
        pytest.skip("sealed local snapshot and disposable Postgres required")
    from src.workspace.d5_campaign import run
    from src.workspace.d5_campaign_v19_policy import require_development_contracts
    from src.workspace.d5_comparison_transport import ComparisonCampaignTransport
    from src.workspace.d5_continuation_authority import BOUND_LEARN, bound_learn_contract
    from src.workspace.d5_continuation_packet import authorize_fixture, freeze, record, template
    from src.workspace.d5_fixture import install
    from tests.d5_campaign_gate import storage

    monkeypatch.setenv("WORKSPACE_D5_OFFLINE", "1")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "local-preview-disabled")
    monkeypatch.setenv("PGTZ", "UTC")
    with storage() as store:
        install(store, read(SNAPSHOT), fixture=True)
        packet = freeze(
            store, read(SNAPSHOT), pair_successor=True,
            historical_probe_evidence=read(ARCHIVE / "HISTORICAL-PROBE-VERDICTS.json"),
        )
        authorization = template(packet)
        scope = authorization["scope_id"]
        assert authorization["learn_recheck_reuse_approved"] is False
        with store.pool.connection() as conn, pytest.raises(
            AdmissionError, match="explicit_learn_recheck_approval_required"
        ):
            bound_learn_contract(conn, {**authorization, "approved": True})
        now = datetime.now(UTC)
        incomplete = {
            **authorization, "approved": True, "approved_at": now.isoformat(),
            "expires_at": (now + timedelta(hours=1)).isoformat(), "approved_by": "offline",
            "approval_source": "Synthetic test", "authorization_kind": "offline_fixture",
            "transport_mode": "mock", "capacity_amendment_approved": True,
            "historical_uncertainty_exception_approved": True,
        }
        with pytest.raises(AdmissionError, match="continuation_exact_external_authorization_required"):
            record(store, packet, incomplete)
        authorize_fixture(store, packet)
        with store.pool.connection() as conn:
            record = conn.execute(
                "SELECT data FROM workspace_d5_scopes WHERE scope_id=%s", (scope,)
            ).fetchone()[0]
            historical = bound_learn_contract(conn, record["authorization_record"])
            assert historical["quality_accepted"] is False
            assert historical["assessment_binding"]["status"] == "bound"
            with pytest.raises(AdmissionError, match="campaign_development_contract_incomplete"):
                require_development_contracts(conn, {**record, "id": scope})

        transport = ComparisonCampaignTransport(
            "campaign-dev-compare", repair_all=True, scenario="final_comparison_negative",
        )
        report = await run(
            store, packet, offline=True, transport_factory=lambda _: transport,
            checkpoint_after=1,
        )
        result = report["outcomes"][COMPARE]
        assert result["content_rejection"]["classification"] == "complete_negative_quality_verdict"
        assert not result["content_rejection"]["accepted"]
        assert report["stop"] is None and len(transport.contacts) == 8
        case = report["development_cases"][0]
        assess = case["whole_claim_support"]["assessments"]
        assert [(x["claim_id"], x["decision"]) for x in assess] == [
            ("c1", "supported"), ("c2", "supported"), ("c3", "unsupported"),
        ]
        assert "identical metrics" in case["claims"][-1]["text"]
        assert len({evidence["work_id"] for evidence in case["claims"][-1]["evidence"]}) == 2
        assert case["assessment_binding"]["checker_ordinal"] == 7
        assert case["assessment_binding"]["current_response_ordinal"] == 5
        assert report["historical_development_evidence"] == BOUND_LEARN
        with store.pool.connection() as conn:
            learn, compare = require_development_contracts(conn, {**record, "id": scope})
            assert learn == historical and compare["quality_accepted"] is False
