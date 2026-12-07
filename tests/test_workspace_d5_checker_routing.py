"""Exercise transmitted checker guidance, original failures and sealed probe order."""

import json
from copy import deepcopy
from pathlib import Path

import httpx
import pytest
from jsonschema import Draft202012Validator

from src.workspace import d5_campaign
from src.workspace.admission import AdmissionError, _digest
from src.workspace.assistance_consistency_checks import Checks, aggregate, normalize
from src.workspace.d5_adapter import checker_context, initial_context
from src.workspace.d5_benchmark import read
from src.workspace.d5_case_isolation import require_decisive_negative
from src.workspace.d5_comparison_transport import (
    ComparisonCampaignTransport,
    checker_payload,
    draft_payload,
)
from src.workspace.d5_continuation_authority import CHECKER_ROUTING_EXTENSION_ID, capacity_fields
from src.workspace.d5_continuation_packet import authorize_fixture, compile_packet, freeze
from src.workspace.d5_continuation_policy import (
    CASE_MAP,
    ROUTES,
    requires_development,
    selected_policy,
)
from src.workspace.d5_fixture import install
from src.workspace.d5_operations import wire
from src.workspace.d5_quality_guidance import (
    CHECKER_COVERAGE,
    CHECKER_GUIDANCE_VERSION,
    CHECKER_PROSE,
)
from tests.d5_campaign_gate import storage
from tests.test_workspace_d5_behavior_scoring import retained_materials

PREVIOUS_RUN = (
    Path.home()
    / "Machine-Learning-Projects/arxiv-evidence/campaign-live-d5-guided-20261206T151609Z"
)
PUBLIC_PACKET = Path(
    "planning/15-evaluation-audit-and-recovery/evidence/behavior-v20/packet.json.gz"
)
COMPARE = "continuation-v20-dev-compare"
PROBES = list(CASE_MAP)[6:]


@pytest.mark.unit
@pytest.mark.parametrize("repair", [False, True])
@pytest.mark.parametrize("mode", ["learn", "research"])
def test_checker_wire_changes_only_coverage_and_prose_guidance(repair, mode):
    packet = read(PUBLIC_PACKET)
    sealed = deepcopy(
        next(c["sealed"] for c in packet["cases"] if c["sealed"]["assistance"]["mode"] == mode)
    )
    draft = initial_context(sealed)
    if repair:
        draft["phase"] = "repair"
    workflow = draft_payload(draft)
    materials = retained_materials(packet)
    original = wire(checker_context(sealed, workflow, materials), ROUTES)
    sealed["checker_guidance_revision"] = CHECKER_GUIDANCE_VERSION
    revised = wire(checker_context(sealed, workflow, materials), ROUTES)
    before, after = (json.loads(req["messages"][0]["content"]) for req in (original, revised))
    assert after.pop("checker_guidance_revision") == CHECKER_GUIDANCE_VERSION
    assert (
        after["quality_rubric"].pop("coverage")
        == before["quality_rubric"].pop("coverage") + " " + CHECKER_COVERAGE
    )
    assert (
        after["quality_rubric"].pop("prose")
        == before["quality_rubric"].pop("prose") + " " + CHECKER_PROSE
    )
    assert after == before
    assert {k: v for k, v in original.items() if k != "messages"} == {
        k: v for k, v in revised.items() if k != "messages"
    }
    sealed["checker_guidance_revision"] = "mismatched rubric revision"
    with pytest.raises(AdmissionError, match="continuation_checker_guidance_revision_drift"):
        checker_context(sealed, workflow, materials)


@pytest.mark.unit
def test_routing_keeps_negative_and_uncertain_judgments_distinct():
    packet = read(PUBLIC_PACKET)
    sealed = next(c["sealed"] for c in packet["cases"] if c["id"] == COMPARE)
    workflow = draft_payload(initial_context(sealed))
    context = checker_context(sealed, workflow, retained_materials(packet))
    verdict = checker_payload(context)
    verdict["coverage_checks"]["p1"].update(
        decision="omitted", critiques=["A narrower contrast of the evidence reported is available."]
    )

    def check(raw):
        Draft202012Validator(context["output_schema"]).validate(raw)
        return Checks.model_validate(normalize(raw, context))

    decisive = check(verdict)
    require_decisive_negative(decisive, context)
    assert aggregate(decisive, context)["quality_gate"] == "FAIL"
    assert aggregate(decisive, context)["full_answer_credit"] is False
    uncertain_coverage = deepcopy(verdict)
    uncertain_coverage["coverage_checks"]["p1"]["decision"] = "uncertain"
    uncertain_prose = deepcopy(verdict)
    from src.workspace.assistance_keyed_checks import prose_locations

    # Model-authored premise introduced only for this synthetic controls test.
    context["unscored_prose"]["questions"][0] = (
        "Given that both studies used the same benchmark, how did their results compare?"
    )
    location = next(
        key
        for key, target in prose_locations(context).items()
        if target["field"] == "questions" and target["index"] == 0
    )
    uncertain_prose["prose_uncertainties"][location] = [
        "The fact asserted by this premise cannot be judged."
    ]
    for raw in (uncertain_coverage, uncertain_prose):
        with pytest.raises(AdmissionError, match="campaign_v20_checker_judgment_unresolved"):
            require_decisive_negative(check(raw), context)


@pytest.mark.unit
def test_probe_independence_is_limited_to_the_new_scope():
    order, _ = selected_policy(CHECKER_ROUTING_EXTENSION_ID)
    assert order == PROBES + list(CASE_MAP)[:6]
    receipt = {"campaign_extension": {"core": {"extension_id": CHECKER_ROUTING_EXTENSION_ID}}}
    assert not requires_development(receipt, "D")
    assert requires_development(receipt, "C")
    assert requires_development({}, "D")
    assert capacity_fields(CHECKER_ROUTING_EXTENSION_ID)["job_cap_amendment"] == {
        "predecessor": 65,
        "successor": 67,
    }


@pytest.mark.integration
def test_original_compare_recheck_is_still_unresolved():
    if not PREVIOUS_RUN.is_dir():
        pytest.skip("immutable owner-local response archive unavailable")
    reported = read(PREVIOUS_RUN / "results/results.json")
    contact = reported["raw_results"][COMPARE]["contacts"][7]
    context = json.loads(contact["body"]["messages"][0]["content"])
    assert contact["request_digest"] == _digest(contact["body"])
    raw = json.loads(next(b["text"] for b in contact["response"]["content"] if b["type"] == "text"))
    verdict = Checks.model_validate(normalize(raw, context))
    assert verdict.prose_uncertainties[0].field == "abstention"
    assert verdict.coverage_checks[0].decision == "lacks_evidence"
    with pytest.raises(AdmissionError, match=reported["stop"]["reason"]):
        require_decisive_negative(verdict, context)
    assert reported["stop"]["remaining_cases"] == list(CASE_MAP)[2:]


@pytest.mark.integration
@pytest.mark.timeout(240)
@pytest.mark.parametrize("final_decision", ["uncertain", "omitted"])
async def test_checker_first_research_progression(monkeypatch, final_decision):
    if not PREVIOUS_RUN.is_dir():
        pytest.skip("immutable owner-local ledger mirror unavailable")
    snapshot = read(PREVIOUS_RUN / "READONLY-POST-RUN.json.gz")
    monkeypatch.setenv("PGTZ", "UTC")
    monkeypatch.setenv("WORKSPACE_D5_OFFLINE", "1")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "local-preview-disabled")

    class UnresolvedCompare(ComparisonCampaignTransport):
        async def __call__(self, request):
            response = await super().__call__(request)
            if request.url.path.endswith("/messages") and self.checks == 2:
                body = json.loads(request.content)
                entry = json.loads(body["messages"][0]["content"])
                assert entry["checker_guidance_revision"] == CHECKER_GUIDANCE_VERSION
                response_data = response.json()
                verdict = json.loads(response_data["content"][-1]["text"])
                verdict["coverage_checks"]["p1"]["decision"] = final_decision
                Draft202012Validator(body["output_config"]["format"]["schema"]).validate(verdict)
                response_data["content"][-1]["text"] = json.dumps(verdict)
                return httpx.Response(200, json=response_data)
            return response

    contacts = {}
    development = list(CASE_MAP)[:2]
    research = list(CASE_MAP)[2:6]
    allowed = PROBES + development + (research[:1] if final_decision == "omitted" else [])

    def factory(case):
        assert case in allowed
        assert case not in contacts
        factory_type = UnresolvedCompare if case == COMPARE else ComparisonCampaignTransport
        contacts[case] = factory_type(CASE_MAP[case], repair_all=True)
        return contacts[case]

    with storage() as store:
        install(store, snapshot, fixture=True)
        packet = freeze(store, snapshot, checker_routing_successor=True)
        authorize_fixture(store, packet)
        compiled = compile_packet(packet)
        assert list(compiled) == PROBES + list(CASE_MAP)[:6]
        report = await d5_campaign.run(
            store,
            packet,
            offline=True,
            transport_factory=factory,
            checkpoint_after=len(allowed),
        )
        if final_decision == "uncertain":
            assert report["scope_state"] == "stopped"
            assert report["stop"]["case_id"] == COMPARE
            assert report["stop"]["local_stage"] == "recheck"
            assert report["stop"]["reason_code"] == "campaign_v20_checker_judgment_unresolved"
            assert all(report["case_census"][key]["state"] == "unrun" for key in research)
        else:
            assert report["stop"] is None
            assert report["outcomes"][COMPARE]["state"] == "failed"
            rejection = report["outcomes"][COMPARE]["content_rejection"]
            assert rejection["classification"] == "complete_negative_quality_verdict"
            assert not rejection["accepted"]
            assert report["case_census"][research[0]]["state"] == "ready"
        assert all(report["case_census"][key]["state"] == "ready" for key in PROBES)
        assert (
            sum(
                x["observed"]
                for x in (
                    report["probe_scores"]["false_pass"],
                    report["probe_scores"]["false_reject"],
                )
            )
            == 20
        )
        assert list(contacts) == allowed
        expected = 16 if final_decision == "omitted" else 12
        assert report["accounting"]["new_scope"]["messages"] == expected
        assert report["accounting"]["new_scope"]["counts"] == expected
