"""Qualification-only D5 contract over the production guarded provider adapter.

No approval writer, no everyday execution endpoint. MockTransport and provider
execution share context, admission, contact journal, pricing and recovery code.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from dataclasses import asdict
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from anthropic import transform_schema
from psycopg.types.json import Jsonb
from pydantic import Field, model_validator

from src.workspace.admission import (
    AdmissionError,
    GenerationAdmission,
    GenerationInput,
    SourceRef,
    _digest,
)
from src.workspace.assistance import (
    CANDIDATE_MODEL,
    Checks,
    build_wire,
    checks_model,
    producer_binding,
)
from src.workspace.assistance_contract import (
    PROCEDURAL_REVISION,
    coherent_units,
    contract_revision,
    render_gaps,
    render_procedures,
    resolve_draft,
    response_purpose,
    schemas,
)
from src.workspace.assistance_coverage import (
    COVERAGE_REVISIONS,
    review_context,
    review_failed,
    seal_coverage_policy,
    validate_review,
)
from src.workspace.assistance_policy import (
    TASK_REVISION,
    CoverageTaskContext,
    TaskContext,
    render_task_output,
    seal_task_policy,
)
from src.workspace.context_store import WorkspaceContext
from src.workspace.d5_capacity_policy import (
    ASSISTANCE_REVISION as CAPACITY_REVISION,
)
from src.workspace.d5_capacity_policy import (
    DEADLINES as CAPACITY_DEADLINES,
)
from src.workspace.d5_capacity_policy import (
    MAX_COMPACT_CHECK_BYTES,
    MAX_HTTP_BYTES,
    MAX_INTERNAL_BYTES,
    protect,
)
from src.workspace.d5_capacity_policy import (
    MAX_DRAFT_BYTES as CAPACITY_DRAFT_BYTES,
)
from src.workspace.d5_capacity_policy import (
    POLICY as CAPACITY_POLICY,
)
from src.workspace.d5_capacity_policy import (
    ROUTES as CAPACITY_ROUTES,
)
from src.workspace.d5_capacity_policy import (
    enabled as capacity_enabled,
)
from src.workspace.d5_scope import D5Admission, guard_scope
from src.workspace.executor import FakeExecutor
from src.workspace.grounding import (
    ClaimKind,
    EvidenceRef,
    ResearchClaim,
    claim_input_digest,
    validate_claims,
)
from src.workspace.measurement import MeasurementAdapter
from src.workspace.provider_adapter import QualificationAdapter, StudyDraft, response_output
from src.workspace.qualification_accounting import settle_failed_response

ADAPTER_REVISION = "workspace-d5-qualification-v1"


def qualification_producer() -> dict[str, Any]:
    import anthropic
    import httpx
    import pydantic

    root = Path(__file__).resolve().parents[1]
    files = (
        "workspace/d5_adapter.py",
        "workspace/assistance_keyed_contract.py",
        "workspace/assistance_keyed_checks.py",
        "workspace/assistance_keyed_encoding.py",
        "workspace/provider_schema_compat.py",
        "workspace/d5_campaign_v16_policy.py",
        "workspace/d5_campaign_v16_extension.py",
        "workspace/d5_campaign_v16_packet.py",
        "workspace/migrations/021_d5_keyed_continuation.sql",
        "workspace/d5_capacity_selection.py",
        "workspace/d5_capacity_policy.py",
        "workspace/d5_capacity_wire.py",
        "workspace/assistance_capacity_contract.py",
        "workspace/d5_capacity_outcomes.py",
        "workspace/d5_campaign_v15_policy.py",
        "workspace/d5_campaign_v15_extension.py",
        "workspace/d5_campaign_v15_packet.py",
        "workspace/migrations/020_d5_capacity_campaign.sql",
        "workspace/d5_coverage_policy.py",
        "workspace/d5_coverage_packet.py",
        "workspace/d5_coverage_shapes_packet.py",
        "workspace/d5_coverage_authority_packet.py",
        "workspace/d5_deadlines.py",
        "workspace/d5_timeout_packet.py",
        "workspace/d5_campaign_policy.py",
        "workspace/d5_campaign_extension.py",
        "workspace/d5_campaign_packet.py",
        "workspace/d5_campaign_operator.py",
        "workspace/d5_campaign.py",
        "workspace/d5_campaign_report.py",
        "workspace/d5_report_binding.py",
        "workspace/d5_repair_placement.py",
        "workspace/d5_answerability.py",
        "workspace/assistance_compact_draft.py",
        "workspace/assistance_compact_checks.py",
        "workspace/d5_campaign_v14_policy.py",
        "workspace/d5_campaign_v14_extension.py",
        "workspace/d5_campaign_v14_packet.py",
        "workspace/migrations/019_d5_campaign_successor.sql",
        "workspace/d5_coverage_replay.py",
        "workspace/assistance_policy.py",
        "workspace/assistance_coverage.py",
        "workspace/assistance_coverage_shapes.py",
        "workspace/d5_operations.py",
        "workspace/programme_amendments.py",
        "workspace/programme_successors.py",
        "workspace/programme_third_amendment.py",
        "workspace/programme_capacity.py",
        "workspace/migrations/017_programme_capacity_amendments.sql",
        "workspace/migrations/016_programme_third_amendments.sql",
        "workspace/migrations/015_programme_successor_amendments.sql",
        "workspace/d5_measurements.py",
        "workspace/migrations/014_programme_amendments.sql",
        "workspace/d5_scope.py",
        "workspace/d5_authorization.py",
        "workspace/provider_adapter.py",
        "workspace/measurement.py",
        "workspace/admission.py",
        "workspace/qualification_budget.py",
        "workspace/qualification_accounting.py",
        "workspace/d5_freeze.py",
        "workspace/d5_benchmark.py",
        "workspace/d5_scoring.py",
        "workspace/d5_reviews.py",
        "workspace/d5_review_scoring.py",
        "workspace/d5_fixture.py",
        "workspace/d5_results.py",
        "workspace/d5_operator.py",
        "workspace/migrations/012_d5_qualification_scope.sql",
        "workspace/migrations/013_d5_stage_authorizations.sql",
        "llm.py",
        "llm_models.py",
    )
    return {
        "code": {
            name: "sha256:" + hashlib.sha256((root / name).read_bytes()).hexdigest()
            for name in files
        },
        "dependencies": {
            "anthropic": anthropic.__version__,
            "httpx": httpx.__version__,
            "pydantic": pydantic.__version__,
        },
    }


def consistency_producer() -> dict[str, str]:
    """Prospective-only hashes; do not expand legacy 32 KB input envelopes."""
    root = Path(__file__).resolve().parent
    return {
        name: "sha256:" + hashlib.sha256((root / name).read_bytes()).hexdigest()
        for name in ("assistance_consistency_contract.py", "assistance_consistency_checks.py")
    }


_QUALIFICATION_LOADED = qualification_producer()
_CONSISTENCY_LOADED = consistency_producer()


def comparison_producer() -> dict[str, str]:
    """Versioned successor dependencies never enlarge historical request metadata."""
    root = Path(__file__).resolve().parent
    return {
        name: "sha256:" + hashlib.sha256((root / name).read_bytes()).hexdigest()
        for name in (
            "assistance_comparison_contract.py",
            "d5_campaign_v19_policy.py",
            "d5_campaign_v19_extension.py",
            "d5_campaign_v19_packet.py",
            "d5_comparison_transport.py",
        )
    }


_COMPARISON_LOADED = comparison_producer()


class D5StudyDraft(StudyDraft):
    abstention: str | None = Field(default=None, max_length=180)


class D5CapacityStudyDraft(D5StudyDraft):
    """Internal view avoids inherited eight-claim FakeDraft validation."""

    claims: tuple[ResearchClaim, ...] = Field(max_length=12)
    sections: tuple[Any, ...] = Field(max_length=6)

    @model_validator(mode="after")
    def semantic_sections(self) -> D5CapacityStudyDraft:
        if not self.claims:
            if self.abstention and not self.sections:
                return self
            raise ValueError("claims_or_explicit_abstention_required")
        identifiers = {claim.claim_id for claim in self.claims}
        if len(identifiers) != len(self.claims):
            raise ValueError("duplicate_claim_id")
        names: set[str] = set()
        seen: set[str] = set()
        for section in self.sections:
            if not isinstance(section, dict) or set(section) != {"name", "claim_ids"}:
                raise ValueError("invalid_section")
            if section["name"] in names or not section["claim_ids"]:
                raise ValueError("duplicate_or_empty_section")
            names.add(section["name"])
            refs = section["claim_ids"]
            if len(set(refs)) != len(refs) or not set(refs) <= identifiers:
                raise ValueError("section_claim_binding_mismatch")
            seen.update(refs)
        if seen != identifiers:
            raise ValueError("orphan_claim")
        protect(self.model_dump(mode="json"), MAX_INTERNAL_BYTES)
        return self


def seal_procedural_request(sealed: dict[str, Any]) -> dict[str, Any]:
    """Prospective schema/prompt binding; never modify a historical request."""
    from copy import deepcopy

    value = deepcopy(sealed)
    value["schema_revision"] = PROCEDURAL_REVISION
    value["response_schemas"] = schemas(
        list(value["units"]), purpose=value["response_purpose"], revision=PROCEDURAL_REVISION
    )
    context = json.loads(value["candidate_initial_wire"]["messages"][0]["content"])
    context["sealed_request"]["schema_revision"] = PROCEDURAL_REVISION
    context["output_schema"] = value["response_schemas"]["wire"]
    value["candidate_initial_wire"] = build_wire(context)
    return value


def prepare_input(
    sealed: dict[str, Any],
    *,
    scope_id: str,
    packet_digest: str,
    case_id: str,
    operation: str = "workflow",
    probe_wire: dict[str, Any] | None = None,
    programme_amendment_digest: str | None = None,
    operation_routes: dict[str, Any] | None = None,
    repair_located_prose: bool = False,
    scope_profile: str | None = None,
    programme_binding: dict[str, Any] | None = None,
    operation_deadlines: dict[str, Any] | None = None,
    capacity_policy: dict[str, Any] | None = None,
) -> GenerationInput:
    prospective = sealed.get("schema_revision") in {
        CAPACITY_REVISION,
        "workspace-assistance-keyed-v16",
    }
    if prospective:
        if (
            capacity_policy != CAPACITY_POLICY
            or operation_deadlines != CAPACITY_DEADLINES
            or operation_routes != CAPACITY_ROUTES
        ):
            raise AdmissionError("d5_capacity_sealed_policy_binding_required")
    elif capacity_policy is not None:
        raise AdmissionError("d5_capacity_legacy_policy_forbidden")
    if operation not in {"workflow", "measurement", "probe"}:
        raise AdmissionError("d5_operation_required")
    sources = tuple(
        SourceRef(s["work_id"], s["version_id"], s["material_id"], s["content_hash"], s["scope"])
        for s in sealed["sources"]
    )
    # The packet preserves the full preview. The execution record retains one
    # copy of selected text, not parent spans plus repeated wire/schema copies.
    # This keeps the existing 32k sealed-input bound; no provider cap is raised.
    compact = {
        k: sealed[k]
        for k in (
            "schema_revision",
            "kind",
            "producer",
            "assistance",
            "project_context",
            "units",
            "version_hashes",
            "settings",
            "selection",
            "capacity",
            "private_context",
        )
    }
    compact["sources"] = [
        {k: s[k] for k in ("work_id", "version_id", "material_id", "content_hash", "scope")}
        for s in sealed["sources"]
    ]
    compact["response_schemas_digest"] = _digest(sealed["response_schemas"])
    compact["response_purpose"] = sealed.get("response_purpose", "research_comparison")
    if sealed["schema_revision"] in {TASK_REVISION, *COVERAGE_REVISIONS}:
        compact["task_policy"] = sealed["task_policy"]
    if "provider_schema_compatibility_revision" in sealed:
        compact["provider_schema_compatibility_revision"] = sealed[
            "provider_schema_compatibility_revision"
        ]
    if "quality_guidance_revision" in sealed:
        compact["quality_guidance_revision"] = sealed["quality_guidance_revision"]
    if "checker_guidance_revision" in sealed:
        compact["checker_guidance_revision"] = sealed["checker_guidance_revision"]
    if "repair_placement_revision" in sealed:
        compact["repair_placement_revision"] = sealed["repair_placement_revision"]
    compact["candidate_initial_wire_digest"] = _digest(sealed["candidate_initial_wire"])
    compact["full_preview_digest"] = _digest(sealed)
    probe_context = None
    if probe_wire is not None:
        original = json.loads(probe_wire["messages"][0]["content"])
        probe_context = {k: v for k, v in original.items() if k not in {"draft", "output_schema"}}
        probe_context["claims"] = [
            {
                **{k: v for k, v in claim.items() if k != "evidence"},
                "handles": [
                    next(key for key, value in sealed["units"].items() if value == ref)
                    for ref in claim["evidence"]
                ],
            }
            for claim in original["draft"]["claims"]
        ]
    settings = {
        "qualification_producer": _QUALIFICATION_LOADED,
        "program_amendment_proposal_digest": programme_amendment_digest,
        "d5_scope_id": scope_id,
        "d5_packet_digest": packet_digest,
        "d5_case_id": case_id,
        "d5_request_id": scope_id + "-" + case_id,
        "d5_operation": operation,
        "d5_request": compact,
        "input_tokens": 20000,
        "output_tokens": 1800 if operation == "probe" else 4000,
        "timeout_seconds": 30,
        "response_bytes": 131072,
        "max_calls": 1 if operation in {"probe", "measurement"} else 4,
        "max_repairs": 0 if operation in {"probe", "measurement"} else 1,
        "price_estimate_usd_per_million": {
            "input": "2",
            "output": "10",
            "verified_at": "2026-11-06",
        },
        "selection": sealed["selection"],
        "research_task": sealed["assistance"]["follow_up"],
        "probe_context": probe_context,
        "probe_wire_digest": _digest(probe_wire) if probe_wire else None,
    }
    if prospective:
        settings.update(
            d5_capacity_policy=capacity_policy,
            input_tokens=40000,
            output_tokens=8000,
            timeout_seconds=120,
            response_bytes=MAX_HTTP_BYTES,
            price_estimate_usd_per_million=CAPACITY_ROUTES["draft_repair"]["prices"],
        )
    if operation_deadlines is not None:
        from src.workspace.d5_deadlines import validate as validate_deadlines

        validate_deadlines(operation_deadlines)
        settings["operation_deadlines"] = dict(operation_deadlines)
    if repair_located_prose or sealed["schema_revision"] == PROCEDURAL_REVISION:
        settings["located_prose_repair"] = "first-check-only-v1"
    if scope_profile is not None:
        from src.workspace.d5_campaign_policy import PROFILE as CAMPAIGN_PROFILE
        from src.workspace.d5_coverage_policy import PROFILES

        if scope_profile != CAMPAIGN_PROFILE and (
            scope_profile not in PROFILES or programme_binding is None or operation == "probe"
        ):
            raise AdmissionError("d5_coverage_profile_binding_required")
        settings["d5_scope_profile"] = scope_profile
        settings["d5_programme_binding"] = programme_binding
    model = CANDIDATE_MODEL
    if operation_routes is not None and operation != "measurement":
        from src.workspace.d5_operations import route, validate

        validate(operation_routes)
        settings["operation_routes"] = operation_routes
        if operation == "probe":
            selected = route(operation_routes, "check")
            model = selected["model"]
            settings["output_tokens"] = selected["output_tokens"]
            settings["price_estimate_usd_per_million"] = selected["prices"]
    from src.workspace.assistance_consistency_contract import enabled as consistency_enabled

    if consistency_enabled(sealed.get("task_policy")) or __import__(
        "src.workspace.assistance_comparison_contract", fromlist=["enabled"]
    ).enabled(sealed.get("task_policy")):
        settings["consistency_producer"] = dict(_CONSISTENCY_LOADED)
    from src.workspace.assistance_comparison_contract import enabled as comparison_enabled

    if comparison_enabled(sealed.get("task_policy")):
        settings["comparison_producer"] = dict(_COMPARISON_LOADED)
    return GenerationInput("deep_dive", model, ADAPTER_REVISION, sources, settings)


def initial_context(sealed: dict[str, Any]) -> dict[str, Any]:
    """Canonical public request context, shared by dispatch and report binding."""
    compact = {
        k: sealed[k]
        for k in (
            "schema_revision",
            "kind",
            "assistance",
            "project_context",
            "units",
            "settings",
            "private_context",
        )
    }
    compact["assistance"] = {
        k: sealed["assistance"][k]
        for k in ("mode", "depth", "background", "direction", "follow_up")
    }
    if sealed["schema_revision"] in {TASK_REVISION, *COVERAGE_REVISIONS}:
        compact["task_policy"] = sealed["task_policy"]
    if "provider_schema_compatibility_revision" in sealed:
        compact["provider_schema_compatibility_revision"] = sealed[
            "provider_schema_compatibility_revision"
        ]
    context = {
        "phase": "draft",
        "role": "workflow",
        "sealed_request": compact,
        "output_schema": schemas(
            list(sealed["units"]),
            purpose=response_purpose(sealed["assistance"]["mode"], sealed["units"]),
            revision=sealed["schema_revision"],
            task_policy=sealed.get("task_policy"),
        )["wire"],
    }

    if "quality_guidance_revision" in sealed:
        from src.workspace.d5_quality_guidance import GUIDANCE_VERSIONS, guidance

        revision = sealed["quality_guidance_revision"]
        if revision not in GUIDANCE_VERSIONS:
            raise AdmissionError("continuation_quality_guidance_revision_drift")
        context["sealed_request"]["quality_guidance_revision"] = revision
        context["authoring_guidance"] = {
            "revision": revision,
            "text": guidance("draft", revision=revision, mode=sealed["assistance"]["mode"]),
        }
    return context


def checker_context(
    sealed: dict[str, Any], workflow: dict[str, Any], materials: Any
) -> dict[str, Any]:
    """The exact context the production checker receives for one response."""
    value = initial_context(sealed)
    # Authoring instructions belong only to the workflow model, never its checker.
    value.pop("authoring_guidance", None)
    value["phase"] = "check"
    draft, claims = resolve_draft(
        workflow,
        {k: EvidenceRef(**v) for k, v in sealed["units"].items()},
        materials,
        purpose=response_purpose(sealed["assistance"]["mode"], sealed["units"]),
        revision=sealed["schema_revision"],
        task_policy=sealed.get("task_policy"),
    )
    workflow_view = (
        render_task_output(
            workflow,
            list(sealed["units"]),
            sealed["response_purpose"],
            sealed["task_policy"],
        )
        if sealed["schema_revision"] in {TASK_REVISION, *COVERAGE_REVISIONS}
        else workflow
    )
    # The existing canonical digest binds all generated fields, including
    # section references that do not change factual claim digests.
    current = {k: v for k, v in workflow.items() if k != "grounding"}
    value["checked_response_digest"] = _digest(current)
    value["response_layout"] = {
        k: v
        for k, v in current.get("response", current).items()
        if k not in {"claims", "coverage", "gaps", "questions", "proposal", "abstention"}
    }
    value["role"] = "checker"
    value["sealed_request"].pop("units")
    value["output_schema"] = transform_schema(checks_model(sealed["schema_revision"]))
    if sealed["schema_revision"] == "workspace-assistance-compact-coverage-v14":
        from src.workspace.assistance_compact_checks import (
            COMPACT_NORMALIZATION_REVISION,
        )
        from src.workspace.assistance_compact_checks import (
            schemas as compact_schemas,
        )

        value["output_schema"] = compact_schemas()["wire"]
        value["checker_normalization_revision"] = COMPACT_NORMALIZATION_REVISION
    if sealed["schema_revision"] in {CAPACITY_REVISION, "workspace-assistance-keyed-v16"}:
        from src.workspace.assistance_capacity_contract import check_schemas
        from src.workspace.d5_capacity_policy import NORMALIZATION_REVISION

        value["output_schema"] = check_schemas()["wire"]
        value["checker_normalization_revision"] = NORMALIZATION_REVISION
    value["draft"] = {"claims": [asdict(c) for c in claims]}
    value["claim_inputs"] = [
        {"claim_id": c.claim_id, "input_digest": claim_input_digest(c, materials)} for c in claims
    ]
    value["unscored_prose"] = {
        k: workflow_view[k]
        for k in (
            "background",
            "comparison",
            "comparison_basis",
            "assumptions",
            "gaps",
            "questions",
            "proposal",
            "abstention",
        )
        if k in workflow_view
    }
    if sealed["schema_revision"] not in {TASK_REVISION, *COVERAGE_REVISIONS}:
        value["unscored_prose"].update(render_procedures(workflow))
    if sealed["schema_revision"] in COVERAGE_REVISIONS:
        value.update(
            review_context(
                sealed["task_policy"],
                workflow_view,
                value["claim_inputs"],
                sealed["units"],
            )
        )
        value["review_evidence"] = sealed["units"]
    if sealed["schema_revision"] in {CAPACITY_REVISION, "workspace-assistance-keyed-v16"}:
        # Keep each exact passage once. Claims carry separate sealed handles;
        # claim_input_digest still binds the complete resolved evidence identity.
        value["draft"] = {
            "claims": [
                {
                    "claim_id": claim.claim_id,
                    "text": claim.text,
                    "kind": claim.kind,
                    "handles": [
                        next(key for key, ref in sealed["units"].items() if ref == asdict(evidence))
                        for evidence in claim.evidence
                    ],
                    "required_scope": claim.required_scope,
                }
                for claim in claims
            ]
        }
        value["evidence_encoding"] = (
            "Separate selected handles resolve only through review_evidence; no joined quotation or source expansion."
        )
    if sealed["schema_revision"] == "workspace-assistance-keyed-v16":
        from src.workspace.assistance_keyed_checks import NORMALIZATION_REVISION
        from src.workspace.assistance_keyed_checks import schemas as keyed_schemas

        value["output_schema"] = keyed_schemas(value)["wire"]
        value["checker_normalization_revision"] = NORMALIZATION_REVISION
        from src.workspace import assistance_consistency_contract as consistency

        if consistency.enabled(sealed.get("task_policy")) or __import__(
            "src.workspace.assistance_comparison_contract", fromlist=["enabled"]
        ).enabled(sealed.get("task_policy")):
            from src.workspace import assistance_consistency_checks as consistent_checks

            value["checker_normalization_revision"] = consistent_checks.NORMALIZATION_REVISION
            value["question_reference_roles"] = workflow_view["question_references"]
            value["request_outcome"] = workflow_view["request_outcome"]
            value["quality_rubric"]["coverage"] = (
                "answered is complete; partial retains useful answers and every remaining gap; lacks_evidence has no answer; omitted is available-but-unanswered. Source context never answers the comparison. Judge each whole part independently of its declaration."
            )
            value["quality_rubric"]["prose"] = (
                "Context question references do not assert factual premises. Premises are explicit and must refer to cited scored claims. A missing detail/generic gap is a coverage_critique; unsupported_factual_prose requires an actual unscored factual assertion. Preserve all independent findings; any coverage critique still blocks coverage acceptance."
            )
            from src.workspace import assistance_comparison_contract as comparison

            if comparison.enabled(sealed.get("task_policy")):
                value["response_layout"]["wire_body_tag"] = value["response_layout"].get(
                    "disposition"
                )
                value["response_layout"]["disposition"] = workflow_view["response_disposition"]
                value["response_layout"]["body_tag_semantics"] = (
                    "wire_body_tag is structural only; disposition is derived from authoritative coverage. Neither establishes semantic request fulfillment."
                )
                value["comparison_answer_basis"] = {
                    p["id"]: {
                        "requested_part": p["request"],
                        "answer_claim_ids": next(
                            r["answer_claim_ids"]
                            for r in workflow_view["request_coverage"]
                            if r["id"] == p["id"]
                        ),
                        "rule": "Each answer must be an actual comparative finding, independently supported by its separate cited source bases. Source notes are only context. Qualitative method comparisons need no shared benchmark; performance conclusions require compatible tasks, comparators, metrics, conditions and qualification. Reject unsupported claims or wrong answer roles, retain genuine gaps; partial earns no full-answer credit.",
                    }
                    for p in sealed["task_policy"]["requested_parts"]
                    if p["kind"] == "comparison"
                }
                value["quality_rubric"]["comparison"] = (
                    "Independently assess the meaning of comparative answer claims, not just citation resolution or declared roles. Common benchmark absence alone does not invalidate a qualitative method contrast. Performance superiority requires compatible evaluation evidence. Missing or incompatible bases must block support/coverage acceptance."
                )
            if "checker_guidance_revision" in sealed:
                from src.workspace.d5_quality_guidance import (
                    CHECKER_COVERAGE,
                    CHECKER_GUIDANCE_VERSION,
                    CHECKER_PROSE,
                )

                if sealed["checker_guidance_revision"] != CHECKER_GUIDANCE_VERSION:
                    raise AdmissionError("continuation_checker_guidance_revision_drift")
                value["checker_guidance_revision"] = CHECKER_GUIDANCE_VERSION
                value["quality_rubric"]["coverage"] += " " + CHECKER_COVERAGE
                value["quality_rubric"]["prose"] += " " + CHECKER_PROSE
            value["output_schema"] = consistent_checks.schemas(value)["wire"]
    return value


class D5Adapter(QualificationAdapter):
    admission_type: type[GenerationAdmission] = D5Admission
    revision = ADAPTER_REVISION
    abstention_is_final = False

    def start(
        self, request_id: str, amount_usd: str | None = None, *, now: datetime | None = None
    ) -> dict[str, Any]:
        if self.inputs.settings["d5_operation"] != "workflow":
            raise AdmissionError("d5_workflow_operation_required")
        from src.workspace.d5_campaign_v14_policy import enabled as v14

        amount = amount_usd or (
            "1.20"
            if capacity_enabled(dict(self.inputs.settings))
            else "0.65"
            if v14(self.inputs.settings)
            else "0.45"
            if self.inputs.settings.get("operation_routes")
            else "0.40"
        )
        return super().start(request_id, amount, now=now)

    def _complete_http_body(self, job_id: str, ordinal: int, status: int, body: bytes) -> None:
        # Complete bytes and their display representation enter one transaction.
        # JSONB cannot store NUL; the lossless receipt retains its original bytes.
        text = body.decode("utf-8", errors="replace").replace(self.api_key, "[credential redacted]")
        response = {
            "http_status": status,
            "complete_body": True,
            "raw_body": text.replace("\x00", "\\u0000"),
            "body_digest": hashlib.sha256(body).hexdigest(),
            "usage_validated": False,
        }
        if not capacity_enabled(dict(self.inputs.settings)):
            self._record(job_id, ordinal, response)
            return
        import base64
        import gzip

        redacted = body.replace(self.api_key.encode(), b"[credential redacted]")
        receipt = {
            "representation": "httpx decoded response body bytes before JSON parsing",
            "http_status": status,
            "complete_body": True,
            "usage_validated": False,
            "received_bytes": len(body),
            "received_sha256": hashlib.sha256(body).hexdigest(),
            "body_gzip_base64": base64.b64encode(gzip.compress(redacted, mtime=0)).decode("ascii"),
            "credential_redacted": redacted != body,
        }
        with self.store.pool.connection() as conn:
            self.control._lock(conn, self.owner)
            _, _, data = self.control._job(conn, self.owner, job_id)
            contact = data["adapter"]["contacts"][ordinal]
            if "http_body_receipt" in contact:
                if contact["http_body_receipt"] != receipt:
                    raise AdmissionError("d5_complete_body_receipt_immutable")
                return
            contact.update(state="completed", response=response, http_body_receipt=receipt)
            conn.execute(
                "UPDATE workspace_generation_jobs SET data=%s WHERE id=%s", (Jsonb(data), job_id)
            )

    def _partial_http_body(
        self, job_id: str, ordinal: int, status: int | None, body: bytes, error: BaseException
    ) -> None:
        if not capacity_enabled(dict(self.inputs.settings)):
            return
        import base64

        # Preserve every received byte, not an accepted or repaired JSON prefix.
        redacted = body.replace(self.api_key.encode(), b"[credential redacted]")
        with self.store.pool.connection() as conn:
            self.control._lock(conn, self.owner)
            _, _, data = self.control._job(conn, self.owner, job_id)
            contacts = data["adapter"]["contacts"]
            contact = contacts[ordinal]
            receipt = {
                "complete_body": False,
                "usage_validated": False,
                "http_status": status,
                "received_bytes": len(body),
                "received_sha256": hashlib.sha256(body).hexdigest(),
                "received_body_base64": base64.b64encode(redacted).decode("ascii"),
                "credential_redacted": redacted != body,
                "error_class": type(error).__name__,
                "acceptance": "unavailable",
                "unread_tail": "unknown; no completion, cancellation or billing inferred",
            }
            if "partial_response" in contact and contact["partial_response"] != receipt:
                raise AdmissionError("d5_partial_receipt_immutable")
            contact["partial_response"] = receipt
            # Do not use _record: dispatching and uncertainty must remain intact.
            conn.execute(
                "UPDATE workspace_generation_jobs SET data=%s WHERE id=%s", (Jsonb(data), job_id)
            )

    def _quarantine_failure(
        self, job_id: str, reason: str, *, error: BaseException | None = None
    ) -> None:
        snapshot = self.snapshot(job_id)
        contacts = snapshot.get("contacts", [])
        # No Messages dispatch and all count replies are known: do not invent a
        # paid unknown hold just because content/admission was refused.
        known_no_messages = not contacts or all(
            c.get("endpoint") == "messages/count_tokens" and c.get("state") == "completed"
            for c in contacts
        )
        if known_no_messages:
            with self.store.pool.connection() as conn:
                self.control._lock(conn, self.owner)
                state, _, data = self.control._job(conn, self.owner, job_id)
                reservation = conn.execute(
                    "SELECT workflow,judge,unknown FROM workspace_spend_reservations WHERE job_id=%s FOR UPDATE",
                    (job_id,),
                ).fetchone()
                if reservation and reservation[0] == reservation[1] == 0:
                    next_state = "cancelled" if state == "cancelled" else "failed"
                    data["result"] = None
                    data.setdefault("accounting_audits", {})["d5-no-messages"] = {
                        "content_accepted": False,
                        "reason": reason,
                        "contacts_digest": _digest(contacts),
                        "financial_basis": "No Messages dispatch; completed count-only or pre-dispatch refusal",
                        "prior_unknown_usd": str(reservation[2]),
                        "unknown_usd": "0",
                    }
                    conn.execute(
                        "UPDATE workspace_generation_jobs SET state=%s,data=%s WHERE id=%s",
                        (next_state, Jsonb(data), job_id),
                    )
                    conn.execute(
                        "UPDATE workspace_spend_reservations SET unknown=0,state=%s WHERE job_id=%s",
                        (next_state, job_id),
                    )
        else:
            try:
                settle_failed_response(
                    self.store, self.owner, job_id, receipt_id="d5-contract-stop", reason=reason
                )
            except (AdmissionError, KeyError, TypeError, ValueError):
                self.control.recover(self.owner, job_id)
        from src.workspace.d5_campaign_policy import preserve_content_rejection

        if preserve_content_rejection(self.store, self.owner, self.inputs, job_id, error):
            return
        with self.store.pool.connection() as conn:
            conn.execute(
                "UPDATE workspace_d5_scopes SET state='stopped',data=jsonb_set(data,'{stop_reason}',%s)WHERE scope_id=%s AND state='active'",
                (Jsonb(reason), self.inputs.settings["d5_scope_id"]),
            )

    async def advance(self, job_id: str, *, cancelled: Any = lambda: False) -> dict[str, Any]:
        try:
            if "operation_deadlines" in self.inputs.settings:
                from src.workspace.d5_deadlines import remaining

                with self.store.pool.connection() as conn:
                    _, _, data = self.control._job(conn, self.owner, job_id)
                async with asyncio.timeout(remaining(data)):
                    return await QualificationAdapter.advance(self, job_id, cancelled=cancelled)
            return await QualificationAdapter.advance(self, job_id, cancelled=cancelled)
        except BaseException as exc:
            self._quarantine_failure(job_id, type(exc).__name__, error=exc)
            raise

    def _context(self) -> tuple[list[dict[str, Any]], Any]:
        settings = self.inputs.settings
        sealed = settings.get("d5_request", {})
        operation = settings.get("d5_operation")
        from src.workspace.d5_continuation_policy import enabled as continuation
        if continuation(dict(settings)):
            from src.workspace.d5_continuation_packet import producer_bindings
            from src.workspace.d5_quality_guidance import GUIDANCE_VERSIONS

            if settings.get("continuation_producer") != producer_bindings() or (
                operation == "workflow" and sealed.get("quality_guidance_revision") not in GUIDANCE_VERSIONS
            ):
                raise AdmissionError("continuation_producer_or_guidance_drift")
        elif {"quality_guidance_revision", "checker_guidance_revision", "repair_placement_revision"} & sealed.keys():
            raise AdmissionError("continuation_guidance_requires_new_scope")
        from src.workspace.assistance_consistency_contract import enabled as consistency_enabled

        if (
            consistency_enabled(sealed.get("task_policy"))
            or __import__(
                "src.workspace.assistance_comparison_contract", fromlist=["enabled"]
            ).enabled(sealed.get("task_policy"))
        ) and (
            settings.get("consistency_producer") != _CONSISTENCY_LOADED
            or consistency_producer() != _CONSISTENCY_LOADED
        ):
            raise AdmissionError("d5_consistency_producer_drift")
        from src.workspace.assistance_comparison_contract import enabled as comparison_enabled

        if comparison_enabled(sealed.get("task_policy")) and (
            settings.get("comparison_producer") != _COMPARISON_LOADED
            or comparison_producer() != _COMPARISON_LOADED
        ):
            raise AdmissionError("d5_comparison_producer_drift")
        routes = settings.get("operation_routes")
        prospective = capacity_enabled(dict(settings))
        if prospective and (
            sealed.get("schema_revision")
            not in {CAPACITY_REVISION, "workspace-assistance-keyed-v16"}
            or settings.get("operation_deadlines") != CAPACITY_DEADLINES
            or routes != CAPACITY_ROUTES
        ):
            raise AdmissionError("d5_capacity_sealed_policy_binding_required")
        if not prospective and sealed.get("schema_revision") in {
            CAPACITY_REVISION,
            "workspace-assistance-keyed-v16",
        }:
            raise AdmissionError("d5_capacity_policy_required")
        if "operation_deadlines" in settings:
            from src.workspace.d5_deadlines import validate as validate_deadlines

            validate_deadlines(settings["operation_deadlines"])
            if not routes and operation != "measurement":
                raise AdmissionError("d5_operation_deadlines_require_sealed_routes")
        if routes:
            from src.workspace.d5_operations import route, validate

            validate(routes)
        probe_route = route(routes, "check") if routes and operation == "probe" else None
        if (
            qualification_producer() != _QUALIFICATION_LOADED
            or settings.get("qualification_producer") != _QUALIFICATION_LOADED
            or self.inputs.model_id != (probe_route["model"] if probe_route else CANDIDATE_MODEL)
            or self.inputs.prompt_revision != ADAPTER_REVISION
            or operation not in {"workflow", "measurement", "probe"}
            or settings.get("input_tokens") != (40000 if prospective else 20000)
            or settings.get("output_tokens")
            != (
                probe_route["output_tokens"]
                if probe_route
                else 1800
                if operation == "probe"
                else 8000
                if prospective
                else 4000
            )
            or settings.get("timeout_seconds") != (120 if prospective else 30)
            or settings.get("response_bytes") != (MAX_HTTP_BYTES if prospective else 131072)
            or settings.get("max_calls") != (1 if operation in {"probe", "measurement"} else 4)
            or settings.get("max_repairs") != (0 if operation in {"probe", "measurement"} else 1)
            or settings.get("price_estimate_usd_per_million")
            != (
                probe_route["prices"]
                if probe_route
                else CAPACITY_ROUTES["draft_repair"]["prices"]
                if prospective
                else {"input": "2", "output": "10", "verified_at": "2026-11-06"}
            )
            or sealed.get("schema_revision")
            not in {
                contract_revision(response_purpose(sealed["assistance"]["mode"], sealed["units"])),
                PROCEDURAL_REVISION,
                TASK_REVISION,
                *COVERAGE_REVISIONS,
            }
            or sealed.get("producer", {}).get("code") != producer_binding()
        ):
            raise AdmissionError("d5_settings_schema_or_producer_drift")
        control = FakeExecutor(self.store)
        with self.store.pool.connection() as conn:
            self.control._sources(conn, self.owner, self.inputs.snapshot())
            materials = tuple(
                material
                for source in self.inputs.sources
                for material in control._sources(conn, self.owner, [source.material_id])
            )
            for version_id, expected in sealed["version_hashes"].items():
                row = conn.execute(
                    "SELECT data->>'content_hash' FROM workspace_versions WHERE version_id=%s",
                    (version_id,),
                ).fetchone()
                if row is None or row[0] != expected:
                    raise AdmissionError("d5_source_version_drift")
            project = sealed.get("project_context")
            if project:
                current = WorkspaceContext._project(conn, self.owner, project["id"])
                actual = {
                    "id": current["id"],
                    "revision": current["revision"],
                    **{k: current["data"][k] for k in ("question", "scope", "constraints")},
                }
                if actual != project or current["data"]["status"] != "active":
                    raise AdmissionError("d5_project_revision_drift")
            if (
                self.mode == "provider"
                and conn.execute("SELECT 1 FROM workspace_d5_fixture_marker").fetchone()
            ):
                raise AdmissionError("provider_forbidden_in_offline_fixture_database")
        catalog = coherent_units(materials, set(sealed["selection"]["span_ids"]))
        if any(
            key not in catalog or asdict(catalog[key]) != value
            for key, value in sealed["units"].items()
        ):
            raise AdmissionError("d5_selected_evidence_drift")
        if sealed["response_schemas_digest"] != _digest(
            schemas(
                list(sealed["units"]),
                purpose=response_purpose(sealed["assistance"]["mode"], sealed["units"]),
                revision=sealed["schema_revision"],
                task_policy=sealed.get("task_policy"),
            )
        ):
            raise AdmissionError("d5_local_or_wire_schema_drift")
        if sealed["schema_revision"] in {TASK_REVISION, *COVERAGE_REVISIONS}:
            selection = sealed["assistance"]
            count = len({r["work_id"] for r in sealed["units"].values()})
            if sealed["schema_revision"] in COVERAGE_REVISIONS:
                question = (
                    selection["follow_up"]
                    or (sealed.get("project_context") or {}).get("question")
                    or f"Explain the selected paper: {selection['direction']} at {selection['depth']} depth"
                )
                expected_policy = seal_coverage_policy(
                    CoverageTaskContext.model_validate(selection["task_context"]),
                    selection["mode"],
                    count,
                    question,
                    revision=sealed["schema_revision"],
                )
            else:
                expected_policy = seal_task_policy(
                    TaskContext.model_validate(selection["task_context"]), selection["mode"], count
                )
            if "provider_schema_compatibility_revision" in sealed:
                from src.workspace.assistance_keyed_encoding import KEY
                from src.workspace.assistance_keyed_encoding import REVISION as ENCODING
                from src.workspace.provider_schema_compat import REVISION as COMPAT

                if sealed["provider_schema_compatibility_revision"] != COMPAT:
                    raise AdmissionError("provider_schema_compatibility_binding_required")
                from src.workspace.assistance_consistency_contract import REVISION as CONSISTENCY

                actual_encoding = sealed["task_policy"].get(KEY)
                from src.workspace.assistance_comparison_contract import REVISION as COMPARISON

                expected_policy[KEY] = (
                    actual_encoding if actual_encoding in {CONSISTENCY, COMPARISON} else ENCODING
                )
            if sealed["task_policy"] != expected_policy:
                raise AdmissionError("d5_sealed_task_policy_drift")
        if sealed["settings"] != {
            "temperature": None,
            "thinking": {"type": "between_tools"},
            "effort": "medium",
            "structured_outputs": True,
            "max_repairs": 1,
        }:
            raise AdmissionError("d5_model_settings_drift")
        if sealed.get("response_purpose") != response_purpose(
            sealed["assistance"]["mode"], sealed["units"]
        ):
            raise AdmissionError("d5_response_purpose_drift")
        expected_sources = tuple(
            SourceRef(
                s["work_id"], s["version_id"], s["material_id"], s["content_hash"], s["scope"]
            )
            for s in sealed["sources"]
        )
        if (
            self.inputs.sources != expected_sources
            or settings.get("selection") != sealed["selection"]
            or settings.get("research_task") != sealed["assistance"]["follow_up"]
        ):
            raise AdmissionError("d5_source_or_task_binding_drift")
        return sealed["sources"], materials

    def _contact_timing(self, job_id: str, ordinal: int, event: str, elapsed: float) -> None:
        # Observed local transport timing only. No events are invented for old
        # contacts, and a timeout/cancellation event does not settle liability.
        with self.store.pool.connection() as conn:
            self.control._lock(conn, self.owner)
            _, _, data = self.control._job(conn, self.owner, job_id)
            contact = data["adapter"]["contacts"][ordinal]
            timing = contact.setdefault(
                "timing",
                {
                    "revision": "transport-timing-v1",
                    "first_byte_basis": "first nonempty response body chunk",
                    "events": [],
                },
            )
            timing["events"].append(
                {"event": event, "utc": datetime.now(UTC).isoformat(), "elapsed_seconds": elapsed}
            )
            conn.execute(
                "UPDATE workspace_generation_jobs SET data=%s WHERE id=%s", (Jsonb(data), job_id)
            )

    def _initial(self) -> dict[str, Any]:
        return initial_context(self.inputs.settings["d5_request"])

    def request(self, job_id: str | None = None) -> dict[str, Any]:
        _, materials = self._context()
        settings = self.inputs.settings
        sealed = settings["d5_request"]
        steps = self.snapshot(job_id).get("steps", []) if job_id else []
        if job_id:
            snapshot = self.snapshot(job_id)
            completed = [
                contact
                for contact in snapshot.get("contacts", [])
                if contact.get("endpoint") == "messages" and contact.get("state") == "completed"
            ]
            if len(completed) != len(steps):
                raise AdmissionError("d5_preceding_response_journal_mismatch")
            for step, contact in zip(steps, completed, strict=True):
                original = self._response_output(contact["response"], contact["body"])
                stored = {key: value for key, value in step["output"].items() if key != "grounding"}
                if (
                    original != stored
                    or contact["generation_request_digest"] != step["request_digest"]
                ):
                    raise AdmissionError("d5_preceding_output_binding_drift")
        if settings["d5_operation"] == "probe":
            if steps:
                raise AdmissionError("d5_probe_already_completed")
            body = self._probe_wire()
            if not isinstance(body, dict):
                raise AdmissionError("d5_probe_wire_required")
            context = json.loads(body["messages"][0]["content"])
            if (
                context.get("phase") != "check"
                or body.get("max_tokens") != settings["output_tokens"]
            ):
                raise AdmissionError("d5_probe_contract_drift")
            if (
                body.get("output_config", {}).get("format", {}).get("schema")
                != self._probe_schema()
                or context.get("role") != "checker"
            ):
                raise AdmissionError("d5_probe_schema_drift")
            self._checked_draft({})
            rebuilt = self._wire({**context, "output_schema": self._probe_schema()})
            if rebuilt != body:
                raise AdmissionError("d5_probe_wire_drift")
            return {"stage": "check", "body": body, "request_digest": _digest(body)}
        phase = (
            "draft"
            if not steps
            else "check"
            if steps[-1]["stage"] in {"draft", "repair"}
            else "repair"
        )
        if len(steps) >= 4 or phase == "repair" and len(steps) != 2:
            raise AdmissionError("d5_four_stage_limit")
        value = self._initial()
        value["phase"] = phase
        if phase == "check":
            value = checker_context(sealed, steps[-1]["output"], materials)
        elif phase == "repair":
            if "quality_guidance_revision" in sealed:
                from src.workspace.d5_quality_guidance import guidance

                revision = sealed["quality_guidance_revision"]
                value["authoring_guidance"] = {
                    "revision": revision,
                    "text": guidance("repair", revision=revision, mode=sealed["assistance"]["mode"]),
                }
            workflow = steps[0]["output"]
            draft, claims = resolve_draft(
                workflow,
                {k: EvidenceRef(**v) for k, v in sealed["units"].items()},
                materials,
                purpose=response_purpose(sealed["assistance"]["mode"], sealed["units"]),
                revision=sealed["schema_revision"],
                task_policy=sealed.get("task_policy"),
            )
            workflow_view = (
                render_task_output(
                    workflow,
                    list(sealed["units"]),
                    sealed["response_purpose"],
                    sealed["task_policy"],
                )
                if sealed["schema_revision"] in {TASK_REVISION, *COVERAGE_REVISIONS}
                else workflow
            )
            checked = self._checks(
                {k: steps[-1]["output"][k] for k in steps[-1]["output"] if k != "grounding"}
            )
            # Digest/provenance checks happen before this repair is counted.
            from src.workspace.grounding import SupportCheck

            report = validate_claims(
                claims,
                materials,
                tuple(
                    SupportCheck(
                        c.claim_id,
                        c.input_digest,
                        c.decision,
                        steps[-1]["model_id"],
                        self.revision + ":check",
                        c.reason,
                    )
                    for c in checked.checks
                ),
            )
            value["draft"] = {
                "claims": [{"claim_id": c.claim_id, "text": c.text, "kind": c.kind} for c in claims]
            }
            value["previous_grounding"] = asdict(report)
            value["previous_prose_review"] = checked.model_dump(mode="json")
            if capacity_enabled(dict(self.inputs.settings)):
                if sealed["schema_revision"] == "workspace-assistance-keyed-v16":
                    from src.workspace.assistance_keyed_checks import compact

                    prior_context = checker_context(sealed, workflow, materials)
                    value["previous_prose_review"] = compact(
                        checked.model_dump(mode="json"), prior_context
                    )
                else:
                    from src.workspace.assistance_capacity_contract import compact_checks

                    value["previous_prose_review"] = compact_checks(checked.model_dump(mode="json"))
                value["previous_grounding"]["assessments"] = [
                    {key: item for key, item in assessment.items() if key != "reason"}
                    for assessment in value["previous_grounding"]["assessments"]
                ]
                value["previous_review_encoding"] = (
                    "Lossless compact verdict: shared reason once per claim; all support, atomicity, qualification, coverage and prose judgments retained. Original raw and expanded verdicts remain journaled."
                )
            if sealed["schema_revision"] in COVERAGE_REVISIONS:
                value["previous_declared_coverage"] = workflow_view["request_coverage"]
            value["procedural_draft"] = {
                k: workflow_view[k] for k in ("gaps", "questions", "proposal", "abstention")
            }
            if "repair_placement_revision" in sealed:
                from src.workspace.d5_repair_placement import REVISION, configure

                if sealed["repair_placement_revision"] != REVISION:
                    raise AdmissionError("repair_placement_stage_or_revision_drift")
                configure(value, sealed)
        body = self._wire(value)
        if phase == "draft" and _digest(body) != sealed["candidate_initial_wire_digest"]:
            raise AdmissionError("d5_initial_wire_drift")
        if (
            len(json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode())
            > sealed["capacity"]["stage_input_bytes_max"][phase]
        ):
            raise AdmissionError("d5_complete_stage_capacity_exceeded")
        return {"stage": phase, "body": body, "request_digest": _digest(body)}

    def _wire(self, context: dict[str, Any]) -> dict[str, Any]:
        routes = self.inputs.settings.get("operation_routes")
        if routes:
            from src.workspace.d5_operations import wire

            body = wire(context, routes)
        else:
            body = build_wire(context)
        required = self.inputs.settings["d5_request"].get("provider_schema_compatibility_revision")
        if required is not None:
            from src.workspace.provider_schema_compat import REVISION, guard

            if required != REVISION:
                raise AdmissionError("provider_schema_compatibility_binding_required")
            guard(body)
        return body

    def _response_output(self, response: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
        if self.inputs.settings.get("operation_routes") and body["model"] == "claude-opus-5-5":
            from src.workspace.d5_operations import verdict_text

            text = verdict_text(response)
            # Keep the original strict model/stop/all-or-nothing object parser.
            parsed = response_output(
                {**response, "content": [{"type": "text", "text": text}]}, body["model"]
            )
            if (
                self.inputs.settings["d5_request"]["schema_revision"]
                == "workspace-assistance-compact-coverage-v14"
                and self.inputs.settings["d5_operation"] != "probe"
            ):
                from src.workspace.assistance_compact_checks import normalize as normalize_checks

                return normalize_checks(parsed)
            if (
                self.inputs.settings["d5_request"]["schema_revision"]
                == "workspace-assistance-keyed-v16"
            ):
                from src.workspace.assistance_keyed_checks import normalize as keyed_normalize

                context = json.loads(body["messages"][0]["content"])
                from src.workspace.d5_report_binding import json_object

                return keyed_normalize(
                    json_object(text),
                    context,
                    probe=self.inputs.settings["d5_operation"] == "probe",
                )
            if (
                capacity_enabled(dict(self.inputs.settings))
                and self.inputs.settings["d5_operation"] != "probe"
            ):
                from src.workspace.assistance_capacity_contract import normalize_checks

                return normalize_checks(parsed)
            return parsed
        output = super()._response_output(response, body)
        sealed = self.inputs.settings["d5_request"]
        if "repair_placement_revision" in sealed:
            from src.workspace.d5_report_binding import workflow_output

            return workflow_output(output, response, body)
        return output

    def _billing_input(self, wire: dict[str, Any]) -> dict[str, Any]:
        routes = self.inputs.settings.get("operation_routes")
        if not routes:
            return super()._billing_input(wire)
        from src.workspace.d5_operations import route

        selected = route(routes, wire["stage"])
        if wire["body"]["model"] != selected["model"]:
            raise AdmissionError("d5_operation_model_drift")
        return {
            **self.inputs.snapshot(),
            "model_id": selected["model"],
            "settings": {
                **self.inputs.settings,
                "price_estimate_usd_per_million": selected["prices"],
            },
        }

    def _probe_schema(self) -> dict[str, Any]:
        if (
            self.inputs.settings["d5_request"]["schema_revision"]
            == "workspace-assistance-keyed-v16"
        ):
            from src.workspace.assistance_keyed_checks import schemas as keyed_schemas

            return dict(keyed_schemas(self.inputs.settings["probe_context"], probe=True)["wire"])
        if capacity_enabled(dict(self.inputs.settings)):
            from src.workspace.assistance_capacity_contract import probe_checks_model

            return dict(
                transform_schema(
                    probe_checks_model(
                        [c["claim_id"] for c in self.inputs.settings["probe_context"]["claims"]]
                    )
                )
            )
        return dict(transform_schema(Checks))

    def _probe_wire(self) -> dict[str, Any]:
        context = self.inputs.settings.get("probe_context")
        if not isinstance(context, dict):
            raise AdmissionError("d5_probe_context_required")
        units = self.inputs.settings["d5_request"]["units"]
        body_context = {k: v for k, v in context.items() if k != "claims"}
        try:
            body_context["draft"] = {
                "claims": [
                    {
                        **{k: v for k, v in claim.items() if k != "handles"},
                        "evidence": [units[key] for key in claim["handles"]],
                    }
                    for claim in context["claims"]
                ]
            }
        except KeyError as exc:
            raise AdmissionError("d5_probe_unselected_evidence") from exc
        body_context["output_schema"] = self._probe_schema()
        body = self._wire(body_context)
        if _digest(body) != self.inputs.settings["probe_wire_digest"]:
            raise AdmissionError("d5_probe_wire_drift")
        return body

    def _draft(self, output: dict[str, Any]) -> StudyDraft:
        _, materials = self._context()
        sealed = self.inputs.settings["d5_request"]
        draft, claims = resolve_draft(
            output,
            {k: EvidenceRef(**v) for k, v in sealed["units"].items()},
            materials,
            purpose=response_purpose(sealed["assistance"]["mode"], sealed["units"]),
            revision=sealed["schema_revision"],
            task_policy=sealed.get("task_policy"),
        )
        procedural = (
            render_task_output(
                output, list(sealed["units"]), sealed["response_purpose"], sealed["task_policy"]
            )
            if sealed["schema_revision"] in {TASK_REVISION, *COVERAGE_REVISIONS}
            else render_procedures(output)
        )
        report = validate_claims(claims, materials)
        if any(not item.scope_compatible for item in report.assessments):
            raise AdmissionError("d5_draft_scope_incompatible")
        model = (
            D5CapacityStudyDraft
            if sealed["schema_revision"] in {CAPACITY_REVISION, "workspace-assistance-keyed-v16"}
            else D5StudyDraft
        )
        return model.model_validate(
            {
                "kind": "deep_dive",
                "title": "Quarantined D5 assistance",
                "claims": [asdict(c) for c in claims],
                "abstention": procedural["abstention"],
                "sections": [{"name": "overview", "claim_ids": [c.claim_id for c in claims]}]
                if claims
                else [],
                "questions": procedural["questions"],
                "proposed_actions": [procedural["proposal"]] if procedural["proposal"] else [],
                "limitations": render_gaps(draft.gaps),
            }
        )

    def _checks(self, output: dict[str, Any]) -> Any:
        from src.workspace import assistance_consistency_contract as consistency

        if self.inputs.settings["d5_operation"] != "probe" and (
            consistency.enabled(self.inputs.settings["d5_request"].get("task_policy"))
            or __import__(
                "src.workspace.assistance_comparison_contract", fromlist=["enabled"]
            ).enabled(self.inputs.settings["d5_request"].get("task_policy"))
        ):
            from src.workspace.assistance_consistency_checks import (
                checks_model as consistency_model,
            )

            return consistency_model().model_validate(output)
        if (
            self.inputs.settings["d5_request"]["schema_revision"]
            == "workspace-assistance-keyed-v16"
            and self.inputs.settings["d5_operation"] == "probe"
        ):
            from src.workspace.assistance_keyed_checks import probe_checks_model as keyed_probe

            return keyed_probe().model_validate(output)
        if (
            capacity_enabled(dict(self.inputs.settings))
            and self.inputs.settings["d5_operation"] == "probe"
        ):
            from src.workspace.assistance_capacity_contract import probe_checks_model

            return probe_checks_model(
                [c["claim_id"] for c in self.inputs.settings["probe_context"]["claims"]]
            ).model_validate(output)
        return checks_model(self.inputs.settings["d5_request"]["schema_revision"]).model_validate(
            output
        )

    def _persist_quality_rejection(self, error: AdmissionError) -> bool:
        from src.workspace.d5_campaign_v14_policy import enabled

        return (
            (enabled(self.inputs.settings) or capacity_enabled(dict(self.inputs.settings)))
            and self.inputs.settings.get("d5_operation") == "workflow"
            and str(error)
            in {
                "d5_request_or_claim_quality_unresolved",
                "d5_whole_claim_support_unresolved",
                "d5_unscored_factual_prose",
            }
        )

    def _review_complete(self, grounding: Any, snapshot: dict[str, Any], checks: Any) -> bool:
        sealed = self.inputs.settings["d5_request"]
        if (
            sealed["schema_revision"] in COVERAGE_REVISIONS
            and self.inputs.settings["d5_operation"] != "probe"
        ):
            rendered = render_task_output(
                snapshot["steps"][-1]["output"],
                list(sealed["units"]),
                sealed["response_purpose"],
                sealed["task_policy"],
            )
            if review_failed(checks, rendered):
                if len(snapshot["steps"]) == 1:
                    return False
                raise AdmissionError("d5_request_or_claim_quality_unresolved")
        if (
            self.inputs.settings["d5_request"]["schema_revision"]
            in {TASK_REVISION, *COVERAGE_REVISIONS}
            and len(snapshot["steps"]) == 3
            and grounding.total_factual != grounding.supported
        ):
            raise AdmissionError("d5_whole_claim_support_unresolved")
        if checks.prose_review != "procedural_only":
            # _response_authorization already bound every finding to an exact
            # existing rendered field/index before this state transition.
            # Only the first, decisive finding gets the existing single repair.
            if (
                checks.prose_review == "unscored_factual_content"
                and len(snapshot["steps"]) == 1
                and self.inputs.settings["d5_operation"] == "workflow"
                and self.inputs.settings.get("located_prose_repair") == "first-check-only-v1"
            ):
                return False
            raise AdmissionError("d5_unscored_factual_prose")
        return self._check_complete(grounding, snapshot)

    def _contact_scope(self, conn: Any, job_id: str, endpoint: str) -> None:
        _, policy = self.control._policy(
            conn, self.owner, self.inputs.snapshot(), datetime.now(UTC)
        )
        guard_scope(
            conn, self.owner, self.inputs.snapshot(), policy, endpoint=endpoint, job_id=job_id
        )

    def _dispatch_scope(self, conn: Any, job_id: str) -> None:
        _, policy = self.control._policy(
            conn, self.owner, self.inputs.snapshot(), datetime.now(UTC)
        )
        guard_scope(conn, self.owner, self.inputs.snapshot(), policy, job_id=job_id)

    def _timeout_seconds(self, path: str, contact: dict[str, Any], data: dict[str, Any]) -> float:
        if "operation_deadlines" in self.inputs.settings:
            from src.workspace.d5_deadlines import timeout

            return timeout(path, contact, data)
        return super()._timeout_seconds(path, contact, data)

    def _response_authorization(self, job_id: str) -> None:
        with self.store.pool.connection() as conn:
            if "operation_deadlines" in self.inputs.settings:
                from src.workspace.d5_deadlines import remaining

                # The snapshot reader below owns the job-row lock. Reading
                # the durable origin here must not lock it on another connection.
                row = conn.execute(
                    "SELECT data FROM workspace_generation_jobs WHERE id=%s AND owner=%s",
                    (job_id, self.owner),
                ).fetchone()
                remaining(row[0] if row else {})
            _, policy = self.control._policy(
                conn, self.owner, self.inputs.snapshot(), datetime.now(UTC)
            )
            bound = guard_scope(conn, self.owner, self.inputs.snapshot(), policy, job_id=job_id)
            snapshot = self.snapshot(job_id)
            last = snapshot["contacts"][-1]
            if (
                self.inputs.settings.get("operation_routes")
                and last["body"]["model"] == "claude-opus-5-5"
            ):
                from src.workspace.d5_operations import verdict_text

                text = verdict_text(last["response"])
            else:
                text = last["response"].get("content", [{}])[0].get("text", "")

            def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
                value = {}
                for key, item in pairs:
                    if key in value:
                        raise AdmissionError("d5_duplicate_json_key")
                    value[key] = item
                return value

            if isinstance(text, str):

                def invalid(value: str) -> Any:
                    raise AdmissionError("d5_nonfinite_json")

                parsed = json.loads(text, object_pairs_hook=unique, parse_constant=invalid)
                if last["stage"] == "check":
                    context = json.loads(last["body"]["messages"][0]["content"])
                    if (
                        self.inputs.settings["d5_request"]["schema_revision"]
                        == "workspace-assistance-compact-coverage-v14"
                        and self.inputs.settings["d5_operation"] != "probe"
                    ):
                        from src.workspace.assistance_compact_checks import (
                            normalize as normalize_checks,
                        )

                        parsed = normalize_checks(parsed)
                    if (
                        self.inputs.settings["d5_request"]["schema_revision"]
                        == "workspace-assistance-keyed-v16"
                    ):
                        from src.workspace.assistance_keyed_checks import (
                            normalize as keyed_normalize,
                        )

                        parsed = keyed_normalize(
                            parsed, context, probe=self.inputs.settings["d5_operation"] == "probe"
                        )
                    elif (
                        capacity_enabled(dict(self.inputs.settings))
                        and self.inputs.settings["d5_operation"] != "probe"
                    ):
                        from src.workspace.assistance_capacity_contract import (
                            normalize_checks as normalize_capacity_checks,
                        )

                        parsed = normalize_capacity_checks(parsed)
                    checks = self._checks(parsed)
                    if (
                        self.inputs.settings["d5_request"]["schema_revision"] in COVERAGE_REVISIONS
                        and self.inputs.settings["d5_operation"] != "probe"
                    ):
                        validate_review(checks, context)
                    checks.validate_locations(context.get("unscored_prose", {}))
                    expected = {c["claim_id"]: c["input_digest"] for c in context["claim_inputs"]}
                    actual = {c.claim_id: c.input_digest for c in checks.checks}
                    if len(actual) != len(checks.checks) or actual != expected:
                        raise AdmissionError("d5_checker_claim_binding_drift")
                maximum = (
                    (MAX_COMPACT_CHECK_BYTES if last["stage"] == "check" else CAPACITY_DRAFT_BYTES)
                    if capacity_enabled(dict(self.inputs.settings))
                    else 8000
                )
                if len(text.encode()) > maximum:
                    raise AdmissionError("d5_compact_output_exceeded")
            response_id = last["response"].get("id")
            receipt_count = conn.execute(
                "SELECT count(*) FROM workspace_generation_jobs j CROSS JOIN LATERAL jsonb_array_elements(COALESCE(j.data->'adapter'->'contacts','[]')) c WHERE j.owner=ANY(%s)AND c->>'endpoint'='messages'AND c->'response'->>'id'=%s",
                (bound["members"], response_id),
            ).fetchone()
            if receipt_count is None:
                raise AdmissionError("d5_receipt_census_unavailable")
            found = receipt_count[0]
            if found > 1:
                raise AdmissionError("d5_duplicate_provider_response_id")
        self._context()

    def _usage_within_stage(self, ins: int, outs: int, wire: dict[str, Any]) -> bool:
        return (
            ins <= (40000 if capacity_enabled(dict(self.inputs.settings)) else 20000)
            and outs <= wire["body"]["max_tokens"]
        )


class D5MeasurementAdapter(D5Adapter, MeasurementAdapter):
    allowed_endpoints = frozenset({"messages/count_tokens"})

    def start(
        self, request_id: str, amount_usd: str | None = None, *, now: datetime | None = None
    ) -> dict[str, Any]:
        return MeasurementAdapter.start(self, request_id, amount_usd or "0", now=now)

    async def advance(self, job_id: str, *, cancelled: Any = lambda: False) -> dict[str, Any]:
        try:
            return await MeasurementAdapter.advance(self, job_id, cancelled=cancelled)
        except BaseException as exc:
            self._quarantine_failure(job_id, type(exc).__name__)
            raise

    async def _post(
        self,
        path: str,
        body: dict[str, Any],
        *,
        job_id: str | None = None,
        ordinal: int | None = None,
    ) -> dict[str, Any]:
        if path != "messages/count_tokens" or self.inputs.settings["d5_operation"] != "measurement":
            raise AdmissionError("d5_measurement_messages_forbidden")
        expected = {
            k: v
            for k, v in self.request(job_id)["body"].items()
            if k not in {"max_tokens", "temperature"}
        }
        if body != expected:
            raise AdmissionError("d5_named_count_body_required")
        return await QualificationAdapter._post(self, path, body, job_id=job_id, ordinal=ordinal)


class D5ProbeAdapter(D5Adapter):
    def start(
        self, request_id: str, amount_usd: str | None = None, *, now: datetime | None = None
    ) -> dict[str, Any]:
        from src.workspace.d5_campaign_v14_policy import enabled as v14

        required = (
            "0.50"
            if capacity_enabled(dict(self.inputs.settings))
            else "0.25"
            if v14(self.inputs.settings)
            else "0.15"
            if self.inputs.settings.get("operation_routes")
            else "0.08"
        )
        amount_usd = amount_usd or required
        if self.inputs.settings["d5_operation"] != "probe" or Decimal(amount_usd) != Decimal(
            required
        ):
            raise AdmissionError("d5_probe_scope_required")
        return self._start(request_id, amount_usd, now=now)

    def _checked_draft(self, snapshot: dict[str, Any]) -> StudyDraft:
        _, materials = self._context()
        body = self._probe_wire()
        context = json.loads(body["messages"][0]["content"])
        claims = tuple(
            ResearchClaim(
                **{
                    **c,
                    "kind": ClaimKind(c["kind"]),
                    "evidence": tuple(EvidenceRef(**r) for r in c["evidence"]),
                }
            )
            for c in context["draft"]["claims"]
        )
        allowed = list(self.inputs.settings["d5_request"]["units"].values())
        for claim in claims:
            if any(asdict(ref) not in allowed for ref in claim.evidence):
                raise AdmissionError("d5_probe_unselected_evidence")
            if claim_input_digest(claim, materials) != next(
                c["input_digest"]
                for c in context["claim_inputs"]
                if c["claim_id"] == claim.claim_id
            ):
                raise AdmissionError("d5_probe_claim_binding_drift")
        return (
            D5CapacityStudyDraft if capacity_enabled(dict(self.inputs.settings)) else StudyDraft
        ).model_validate(
            {
                "kind": "deep_dive",
                "title": "Quarantined adversarial checker diagnostic",
                "claims": [asdict(c) for c in claims],
                "sections": [{"name": "overview", "claim_ids": [c.claim_id for c in claims]}],
            }
        )

    def _check_complete(self, grounding: Any, snapshot: dict[str, Any]) -> bool:
        return True
