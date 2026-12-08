"""Regression coverage for a comparison repair's single claim placement mapping."""

import json
from copy import deepcopy
from hashlib import sha256
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from src.workspace.admission import AdmissionError
from src.workspace.assistance_comparison_contract import resolve_draft
from src.workspace.d5_adapter import initial_context
from src.workspace.d5_benchmark import read
from src.workspace.d5_comparison_transport import draft_payload
from src.workspace.d5_continuation_policy import ROUTES
from src.workspace.d5_operations import wire
from src.workspace.d5_repair_placement import RULE, configure, decode
from src.workspace.d5_report_binding import workflow_output
from src.workspace.grounding import EvidenceRef
from tests.test_workspace_d5_behavior_scoring import retained_materials

ARCHIVE = (
    Path.home()
    / "Machine-Learning-Projects/arxiv-evidence/campaign-live-d5-checker-first-20261208T113439Z"
)
PUBLIC = Path("planning/15-evaluation-audit-and-recovery/evidence/behavior-v20/packet.json.gz")
COMPARE = "continuation-v20-dev-compare"


def sample(packet, case_id):
    return next(c["sealed"] for c in packet["cases"] if c["id"] == case_id)


def repair_wire(sealed):
    context = initial_context(sealed)
    context["phase"] = "repair"
    configure(context, sealed)
    request = wire(context, ROUTES)
    transmitted = json.loads(request["messages"][0]["content"])
    assert transmitted["coverage_wire_rule"] == RULE
    assert "inside that claim" in request["system"]
    return request, transmitted


def placed(payload):
    value = deepcopy(payload)
    response = value["response"]
    if response["disposition"] == "full_abstention":
        return value
    for claim in response["claims"]:
        claim["placements"] = []
    for part, row in response["coverage"].items():
        for role in ("answer", "context"):
            for key in row.pop(f"{role}_claim_ids"):
                response["claims"][int(key[1:]) - 1]["placements"].append(
                    {"part_id": part, "role": role}
                )
    return value


def validate(payload, packet, sealed):
    return resolve_draft(
        payload,
        {k: EvidenceRef(**u) for k, u in sealed["units"].items()},
        retained_materials(packet),
        purpose=sealed["response_purpose"],
        policy=sealed["task_policy"],
    )


@pytest.mark.unit
def test_sdk_requires_one_mapping_and_decoder_does_not_invent_placements():
    packet = read(PUBLIC)
    sealed = sample(packet, COMPARE)
    draft = draft_payload(initial_context(sealed))
    request, context = repair_wire(sealed)
    schema = Draft202012Validator(request["output_config"]["format"]["schema"])
    revised = placed(draft)
    schema.validate(revised)
    assert not schema.is_valid(draft)
    assert decode(revised, context) == draft
    validate(decode(revised, context), packet, sealed)

    for mutation in ("missing", "empty", "duplicate", "unknown part", "wrong role", "dual mapping"):
        invalid = deepcopy(revised)
        claim = invalid["response"]["claims"][-1]
        if mutation == "missing":
            del claim["placements"]
            assert not schema.is_valid(invalid)
        elif mutation == "empty":
            claim["placements"] = []
        elif mutation == "duplicate":
            claim["placements"].append(claim["placements"][0])
        elif mutation == "unknown part":
            claim["placements"][0]["part_id"] = "p999"
            assert not schema.is_valid(invalid)
        elif mutation == "wrong role":
            claim["placements"][0]["role"] = "unrecognized"
            assert not schema.is_valid(invalid)
        else:
            invalid["response"]["coverage"]["p1"]["answer_claim_ids"] = ["c1"]
            assert not schema.is_valid(invalid)
        with pytest.raises(
            AdmissionError, match="repair_(claim_placement|placement_parallel_mapping)"
        ):
            decode(invalid, context)


@pytest.mark.unit
def test_full_abstention_stays_claim_free_under_placement_repair():
    packet = read(PUBLIC)
    sealed = sample(packet, COMPARE)
    draft = {
        "response": {
            "disposition": "full_abstention",
            "reason": "insufficient_selected_evidence",
            "next_action": "request_context",
            "coverage": {
                part["id"]: {"status": "lacks_evidence", "gap_reasons": ["source_scope"]}
                for part in sealed["task_policy"]["requested_parts"]
            },
        }
    }
    request, context = repair_wire(sealed)
    assert draft["response"]["disposition"] == "full_abstention"
    Draft202012Validator(request["output_config"]["format"]["schema"]).validate(draft)
    assert decode(draft, context) == draft


@pytest.mark.integration
def test_archived_orphan_repair_stays_rejected_and_c7_can_be_explicitly_partial():
    if not ARCHIVE.is_dir():
        pytest.skip("immutable owner-local original unavailable")
    packet = read(ARCHIVE / "FROZEN-PACKET.json.gz")
    sealed = sample(packet, COMPARE)
    raw_path = ARCHIVE / "contacts" / COMPARE / "06-repair-messages.response.raw"
    raw = raw_path.read_bytes()
    recorded = read(ARCHIVE / "REJECTED-REPAIR-VERIFICATION.json")
    assert sha256(raw).hexdigest() == recorded["response_sha256"]
    response = json.loads(raw)
    archived = json.loads(response["content"][0]["text"])
    assert recorded["unassigned_claim_ids"] == ["c7"]
    with pytest.raises(ValueError, match="orphaned_claim_outside_request"):
        validate(archived, packet, sealed)

    request, context = repair_wire(sealed)
    schema = Draft202012Validator(request["output_config"]["format"]["schema"])
    synthetic = placed(archived)
    with pytest.raises(AdmissionError, match="repair_claim_placement_required"):
        decode(synthetic, context)
    synthetic["response"]["claims"][6]["placements"] = [{"part_id": "p1", "role": "answer"}]
    schema.validate(synthetic)
    # Exercise the same parser used to bind the stored repair during recheck.
    synthetic_response = {**response, "content": [{"type": "text", "text": json.dumps(synthetic)}]}
    document = workflow_output(synthetic, synthetic_response, request)
    before = archived["response"]["coverage"]["p1"]
    after = document["response"]["coverage"]["p1"]
    assert after["status"] == before["status"] == "partial"
    assert after["gap_reasons"] == before["gap_reasons"]
    assert "c7" in after["answer_claim_ids"]
    # The orphan originally masked the existing source-basis failure. Linking
    # c7 alone must not turn single-source contextual notes into comparisons.
    with pytest.raises(
        ValueError, match="comparison_finding_requires_separately_cited_source_bases"
    ):
        validate(document, packet, sealed)
    misplaced = []
    for i, claim in enumerate(synthetic["response"]["claims"][:6], 1):
        if len({sealed["units"][h]["work_id"] for h in claim["handles"]}) == 1:
            for placement in claim["placements"]:
                if placement == {"part_id": "p1", "role": "answer"}:
                    placement["role"] = "context"
                    misplaced.append(f"c{i}")
    assert misplaced
    schema.validate(synthetic)
    corrected = decode(synthetic, context)
    p1 = corrected["response"]["coverage"]["p1"]
    assert p1["status"] == "partial" and p1["gap_reasons"] == before["gap_reasons"]
    assert set(misplaced) <= set(p1["context_claim_ids"])
    draft, claims = validate(corrected, packet, sealed)
    assert "c7" in draft.comparison_claims
    assert len({ref.work_id for ref in claims[6].evidence}) == 2
    assert raw_path.read_bytes() == raw


@pytest.mark.unit
def test_placement_scope_requires_exact_six_case_limits():
    from src.workspace.d5_continuation_policy import (
        PLACEMENT_EXTENSION_ID,
        PLACEMENT_LIMITS,
        PROFILE,
        REVISION,
        selected_stages,
    )
    from src.workspace.d5_scope import limits_for, valid_limits

    settings = {"d5_scope_profile": PROFILE, "d5_campaign_revision": REVISION}
    assert limits_for(settings)["jobs"] == 10
    assert (
        limits_for({**settings, "d5_continuation_variant": PLACEMENT_EXTENSION_ID})
        == PLACEMENT_LIMITS
    )
    assert valid_limits(PLACEMENT_LIMITS)
    assert not valid_limits({**PLACEMENT_LIMITS, "jobs": 7})
    assert selected_stages(PLACEMENT_EXTENSION_ID) == ["B", "C"]
