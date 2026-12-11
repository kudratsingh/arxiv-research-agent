"""Frozen prospective continuation of only v19's unrun Research/probe identities."""

from __future__ import annotations

import hashlib
import os
import subprocess
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from src.workspace.admission import AdmissionError, _digest
from src.workspace.d5_continuation_policy import (
    CASE_MAP,
    DEADLINES,
    PAIR_EXTENSIONS,
    PERIOD_LIMITS,
    PLACEMENT_EXTENSION_ID,
    PLACEMENT_PROBE_EVIDENCE_DIGEST,
    PROFILE,
    PROGRESSION,
    RESEARCH_REMAINDER_EXTENSION_ID,
    REUSED_DEVELOPMENT_EXTENSIONS,
    REVISION,
    ROUTES,
    selected_limits,
    selected_policy,
    selected_stages,
)

BASE = "00cc2c78e66fcc58c16a5afcf24db3c5177b6a8940ef2638c07a841edeacf48d"
ROOT = Path(__file__).resolve().parents[2]
ARCHIVED_PACKET_DIGEST = "60cf5c83a3553c765993eb8cb2db5aed7bb5e382f9434baf9c893a3c582f4b27"


def producer_bindings() -> dict[str, str]:
    names = (
        "d5_continuation_policy.py",
        "d5_continuation_authority.py",
        "d5_continuation_packet.py",
        "d5_continuation_report.py",
        "d5_case_isolation.py",
        "d5_behavior_scoring.py",
        "d5_quality_guidance.py",
        "d5_qualification_secret.py",
        # Keep the repair-only binding here rather than growing the shared
        # producer in older calibration inputs with fixed size limits.
        "d5_repair_placement.py",
    )
    return {
        n: "sha256:" + hashlib.sha256((ROOT / "src/workspace" / n).read_bytes()).hexdigest()
        for n in names
    }


def predecessor() -> dict[str, Any]:
    from src.workspace.d5_benchmark import read

    value = read(
        ROOT / "planning/15-evaluation-audit-and-recovery/evidence/comparison-v19/packet.json.gz"
    )
    if (
        value.get("packet_digest") != BASE
        or _digest({k: v for k, v in value.items() if k != "packet_digest"}) != BASE
    ):
        raise AdmissionError("continuation_immutable_v19_packet_changed")
    return value


def plan_digest(p: dict[str, Any]) -> str:
    return _digest(
        {
            k: v
            for k, v in p.items()
            if k not in {"packet_digest", "campaign_extension", "created_at", "application_commit"}
        }
    )


def _guidance_revision(extension_id: str) -> str:
    from src.workspace.d5_continuation_authority import (
        CHECKER_ROUTING_EXTENSION_ID,
        EVALUATION_EXTENSION_ID,
    )
    from src.workspace.d5_quality_guidance import GUIDANCE_VERSION, TARGETED_GUIDANCE_VERSION

    return (
        TARGETED_GUIDANCE_VERSION
        if extension_id
        in {EVALUATION_EXTENSION_ID, CHECKER_ROUTING_EXTENSION_ID, PLACEMENT_EXTENSION_ID, *PAIR_EXTENSIONS}
        else GUIDANCE_VERSION
    )


def _upgrade(case: dict[str, Any], *, probe: bool, extension_id: str) -> dict[str, Any]:
    from src.workspace.assistance import capacity, producer_binding
    from src.workspace.d5_adapter import initial_context
    from src.workspace.d5_operations import wire

    value: dict[str, Any] = deepcopy(case["sealed"])
    value["producer"]["code"] = producer_binding()
    if not probe:
        from src.workspace.d5_continuation_authority import CHECKER_ROUTING_EXTENSION_ID
        from src.workspace.d5_quality_guidance import CHECKER_GUIDANCE_VERSION

        value["quality_guidance_revision"] = _guidance_revision(extension_id)
        if extension_id in {CHECKER_ROUTING_EXTENSION_ID, PLACEMENT_EXTENSION_ID, *PAIR_EXTENSIONS}:
            value["checker_guidance_revision"] = CHECKER_GUIDANCE_VERSION
        if (
            extension_id in {PLACEMENT_EXTENSION_ID, *PAIR_EXTENSIONS}
            and value["response_purpose"] == "research_comparison"
            and "answer" in value["task_policy"]["allowed_dispositions"]
        ):
            from src.workspace.d5_repair_placement import PAIR_REVISION
            from src.workspace.d5_repair_placement import REVISION as REPAIR_PLACEMENT

            value["repair_placement_revision"] = (
                PAIR_REVISION if extension_id in PAIR_EXTENSIONS
                and any(p["kind"] == "comparison" for p in value["task_policy"]["requested_parts"])
                else REPAIR_PLACEMENT
            )
        value["candidate_initial_wire"] = wire(initial_context(value), ROUTES)
        value["capacity"] = capacity(value)
    return value


def metadata(extension_id: str = "") -> dict[str, Any]:
    """Fixed interpretation and immutable v19 ancestry, never caller bookkeeping."""
    from src.workspace.d5_continuation_authority import (
        BOUND_COMPARE,
        BOUND_LEARN,
        CHECKER_ROUTING_EXTENSION_ID,
        STOPPED_CHECKER_FIRST,
        STOPPED_CHECKER_FIRST_PACKET,
        STOPPED_LAUNCH_RECOVERY,
        STOPPED_RESEARCH_ONLY,
    )
    from src.workspace.d5_quality_guidance import CHECKER_GUIDANCE_VERSION
    from src.workspace.d5_repair_placement import PAIR_REVISION
    from src.workspace.d5_repair_placement import REVISION as PLACEMENT_REVISION

    research_only = extension_id in REUSED_DEVELOPMENT_EXTENSIONS
    remainder = extension_id == RESEARCH_REMAINDER_EXTENSION_ID
    paired = extension_id in PAIR_EXTENSIONS
    placement = extension_id in {PLACEMENT_EXTENSION_ID, *PAIR_EXTENSIONS}
    checker_routing = extension_id == CHECKER_ROUTING_EXTENSION_ID or placement
    return {
        **({"checker_guidance_revision": CHECKER_GUIDANCE_VERSION} if checker_routing else {}),
        **(
            {
                "repair_placement_revision": PAIR_REVISION if paired else PLACEMENT_REVISION,
                "historical_probe_provenance": {
                    "scope_id": STOPPED_CHECKER_FIRST["scope_id"],
                    "packet_digest": STOPPED_CHECKER_FIRST_PACKET,
                    "artifact_digest": PLACEMENT_PROBE_EVIDENCE_DIGEST,
                    "machine_only": True,
                },
            }
            if placement
            else {}
        ),
        "programme": {
            "extension_id": "research-evaluation-20261105-v1-comparison-v19",
            "authorization_digest": "ae43a8ca9e83991aabe21943d73a67a3d6ab7101382b3389f8d2696feb88f802",
            "programme_expires_at": "2026-11-21T11:03:57+00:00",
            "expires_at": "2026-11-18T00:34:09+00:00",
            "row_digest": "f521d303ec1237c675a6258dcde0eb806963b95b3e49ee053d07a31b5ad0ebff",
        },
        "development_reuse": {
            "use": "development_contract_only",
            "learn": dict(BOUND_LEARN), "compare": dict(BOUND_COMPARE),
        } if research_only else dict(BOUND_LEARN) if paired else {
            "old_packet": (
                STOPPED_CHECKER_FIRST_PACKET
                if placement
                else "8da44481028b77abe528118ae2e29980d70af2e341871c580be898279d7804ff"
                if checker_routing
                else BASE
            ),
            "old_checks_reused": False,
            "reason": (
                "The existing progression gate requires two current-scope development contracts. "
                "Compare has a new repair encoding. Historical Learn cannot be credited as a new scope's contract."
                if placement
                else "Both modes use a new checker and recheck request rubric. "
                "Neither historical verdict is bound to that request. Two fresh development contracts are required."
                if checker_routing
                else "Draft and repair guidance, request contexts and producer hashes change in both modes; old input-bound verdicts remain historical. Two fresh development contracts are required."
            ),
        },
        "continuation_lineage": {
            "preserved_original_evaluation_denominator": 8,
            "original_v19_report_quality": "FAIL",
            "original_v19_attempted_evaluation": 4,
            "unrun_research_references": [CASE_MAP[key] for key in selected_policy(extension_id)[0] if "-research-" in key],
            "new_evaluation_denominator": 2 if remainder else 3 if research_only else 4,
            **(
                {"preceding_scope": STOPPED_LAUNCH_RECOVERY["scope_id"],
                 "preceding_research_denominator": 4, "preceding_memory_result": "unresolved"}
                if research_only else {}
            ),
            **(
                {"preceding_scope": STOPPED_RESEARCH_ONLY["scope_id"],
                 "preceding_research_denominator": 3, "preceding_retrieval_result": "failed"}
                if remainder else {}
            ),
            "fresh_heldout": False,
        },
        "stop_policy": selected_policy(extension_id)[1]["global_stop"],
    }


def freeze(
    store: Any,
    snapshot: dict[str, Any],
    *,
    new_window: bool = False,
    authentication_successor: bool = False,
    evaluation_successor: bool = False,
    checker_routing_successor: bool = False,
    historical_probe_evidence: dict[str, Any] | None = None,
    pair_successor: bool = False,
    launch_recovery: bool = False,
    research_only: bool = False,
    research_remainder: bool = False,
) -> dict[str, Any]:
    from src.workspace.d5_adapter import qualification_producer
    from src.workspace.d5_behavior_scoring import POLICY
    from src.workspace.d5_benchmark import check_storage
    from src.workspace.d5_campaign_v19_packet import public_programme_authority, verify_discovery
    from src.workspace.d5_continuation_authority import (
        baseline_bindings,
        extension_for,
        proposal,
    )
    from src.workspace.d5_freeze import code_bindings

    if (
        os.environ.get("WORKSPACE_D5_OFFLINE") != "1"
        or os.environ.get("ANTHROPIC_API_KEY") != "local-preview-disabled"
    ):
        raise AdmissionError("continuation_freeze_offline_only")
    with store.pool.connection() as conn:
        if not conn.execute("SELECT 1 FROM workspace_d5_fixture_marker").fetchone():
            raise AdmissionError("continuation_freeze_fixture_required")
    extension = extension_for(
        new_window=new_window,
        authentication_successor=authentication_successor,
        evaluation_successor=evaluation_successor,
        checker_routing_successor=checker_routing_successor,
        placement_successor=historical_probe_evidence is not None and not (pair_successor or launch_recovery or research_only or research_remainder),
        pair_successor=pair_successor,
        launch_recovery=launch_recovery,
        research_only=research_only,
        research_remainder=research_remainder,
    )
    snapshot_digest, _, _ = baseline_bindings(extension)
    guidance_revision = _guidance_revision(extension)
    schedule, progression = selected_policy(extension)
    if _digest(snapshot) != snapshot_digest:
        raise AdmissionError("continuation_exact_snapshot_required")
    old = predecessor()
    check_storage(store, old)
    verify_discovery(old)
    originals = {c["id"]: c for c in (*old["cases"], *old["probes"])}
    cases = []
    probes = []
    for key, prior in CASE_MAP.items():
        if key not in schedule:
            continue
        probe = "probe-" in key
        case = deepcopy(originals[prior])
        case.update(
            id=key, reference_case_id=prior, protocol_cohort=REVISION, predecessor_packet=BASE
        )
        case["sealed"] = _upgrade(case, probe=probe, extension_id=extension)
        if not probe:
            case["wire_digest"] = _digest(case["sealed"]["candidate_initial_wire"])
            cases.append(case)
        else:
            probes.append(case)
    parent = next(
        r for r in snapshot["recorded_keyed_continuations"] if r["scope_id"] == "d5-" + BASE[:24]
    )
    value = {
        **deepcopy(old),
        "revision": REVISION,
        "approved": False,
        "application_commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip(),
        "created_at": datetime.now(UTC).isoformat(),
        "predecessor_packet": BASE,
        "programme": public_programme_authority(parent),
        "history": snapshot["history"],
        "snapshot_digest": snapshot_digest,
        "limits": deepcopy(selected_limits(extension)),
        "cases": cases,
        "probes": probes,
        "schedule": schedule,
        "measurement_cases": [],
        "progression": deepcopy(progression),
        "continuation_producer": producer_bindings(),
        "quality_guidance_revision": guidance_revision,
        "code": code_bindings(),
        "adapter": qualification_producer(),
        "scoring": {
            **deepcopy(old["scoring"]),
            "revision": POLICY,
            "evaluation_denominator": sum("-research-" in key for key in schedule),
            "historical_evaluation_denominator": 8,
            "completion_min_ratio": 0.90,
            "interpretation": "Behavior under frozen evidence versus full research-need fulfillment are separate. No pooling of old/development claims into current thresholds.",
        },
        "stop_policy": PROGRESSION["global_stop"],
    }
    value.update(metadata(extension))
    if historical_probe_evidence is not None:
        value["historical_probe_evidence"] = deepcopy(historical_probe_evidence)
    value.pop("packet_digest", None)
    value.pop("campaign_extension", None)
    with store.pool.connection() as conn:
        value["campaign_extension"] = proposal(
            conn,
            value["program_id"],
            plan_digest(value),
            snapshot,
            new_window=new_window,
            authentication_successor=authentication_successor,
            evaluation_successor=evaluation_successor,
            checker_routing_successor=checker_routing_successor,
            placement_successor=historical_probe_evidence is not None and not (pair_successor or launch_recovery or research_only or research_remainder),
            pair_successor=pair_successor,
            launch_recovery=launch_recovery,
            research_only=research_only,
            research_remainder=research_remainder,
        )
    value["packet_digest"] = _digest(value)
    verify_packet(value)
    return value


def verify_packet(p: dict[str, Any]) -> None:
    from src.workspace.assistance_comparison_contract import schemas
    from src.workspace.d5_adapter import initial_context, qualification_producer
    from src.workspace.d5_behavior_scoring import POLICY
    from src.workspace.d5_freeze import code_bindings
    from src.workspace.d5_operations import wire
    from src.workspace.provider_schema_compat import guard

    old = predecessor()
    extension_id = p.get("campaign_extension", {}).get("core", {}).get("extension_id")
    guidance_revision = _guidance_revision(extension_id)
    schedule, progression = selected_policy(extension_id)
    expected_metadata = metadata(extension_id)
    if any(p.get(k) != v for k, v in expected_metadata.items()):
        raise AdmissionError("continuation_interpretation_or_ancestry_drift")
    if (
        p.get("revision") != REVISION
        or p.get("approved") is not False
        or p.get("predecessor_packet") != BASE
        or p.get("packet_digest") != _digest({k: v for k, v in p.items() if k != "packet_digest"})
        or p.get("limits") != selected_limits(extension_id)
        or p.get("schedule") != schedule
        or p.get("operation_routes") != ROUTES
        or p.get("operation_deadlines") != DEADLINES
        or p.get("measurement_cases") != []
        or p.get("progression") != progression
        or p.get("code") != code_bindings()
        or p.get("adapter") != qualification_producer()
        or p.get("continuation_producer") != producer_bindings()
        or p.get("quality_guidance_revision") != guidance_revision
        or p.get("human_qualification") is not False
        or len(p.get("cases", [])) != sum("-probe-" not in key for key in schedule)
        or len(p.get("probes", [])) != sum("-probe-" in key for key in schedule)
    ):
        raise AdmissionError("continuation_frozen_protocol_drift")
    # Every inherited metadata field stays fixed, not merely the obvious text
    # and evidence fields. Rehashing a coordinated mutation is not authority.
    revised = {
        "revision",
        "application_commit",
        "created_at",
        "predecessor_packet",
        "programme",
        "history",
        "snapshot_digest",
        "limits",
        "cases",
        "probes",
        "schedule",
        "measurement_cases",
        "progression",
        "code",
        "adapter",
        "scoring",
        "stop_policy",
        "campaign_extension",
        "packet_digest",
        "continuation_producer",
        "quality_guidance_revision",
        "development_reuse",
        "continuation_lineage",
    }
    if extension_id in {PLACEMENT_EXTENSION_ID, *PAIR_EXTENSIONS}:
        revised.add("historical_probe_evidence")
        if _digest(p.get("historical_probe_evidence")) != PLACEMENT_PROBE_EVIDENCE_DIGEST:
            raise AdmissionError("continuation_original_probe_evidence_drift")
    if set(p) != set(old) | revised | set(expected_metadata) or any(
        p[k] != old[k] for k in old if k not in revised
    ):
        raise AdmissionError("continuation_frozen_sources_ranking_references_changed")
    import re

    try:
        created = datetime.fromisoformat(p["created_at"])
        valid_created = created.tzinfo is not None and created.utcoffset() == timedelta(0)
    except (TypeError, ValueError):
        valid_created = False
    if (
        not isinstance(p["application_commit"], str)
        or not re.fullmatch(r"[a-f0-9]{40}", p["application_commit"])
        or not valid_created
    ):
        raise AdmissionError("continuation_application_or_creation_identity_invalid")
    expected_scoring = {
        **old["scoring"],
        "revision": POLICY,
        "evaluation_denominator": sum("-research-" in key for key in schedule),
        "historical_evaluation_denominator": 8,
        "completion_min_ratio": 0.90,
        "interpretation": "Behavior under frozen evidence versus full research-need fulfillment are separate. No pooling of old/development claims into current thresholds.",
    }
    if p.get("scoring") != expected_scoring:
        raise AdmissionError("continuation_frozen_substantive_threshold_drift")
    original = {c["id"]: c for c in (*old["cases"], *old["probes"])}
    if extension_id in PAIR_EXTENSIONS:
        reuse = expected_metadata["development_reuse"]
        development = (
            (("campaign-dev-learn", reuse["learn"]), ("campaign-dev-compare", reuse["compare"]))
            if extension_id in REUSED_DEVELOPMENT_EXTENSIONS
            else (("campaign-dev-learn", reuse),)
        )
        for old_case_id, receipt in development:
            sealed = _upgrade(original[old_case_id], probe=False, extension_id=extension_id)
            if _digest(sealed["candidate_initial_wire"]) != receipt["draft_request_digest"]:
                raise AdmissionError("continuation_historical_development_request_drift")
    selected = [(k, v) for k, v in CASE_MAP.items() if k in schedule]
    for current, (key, prior_id) in zip((*p["cases"], *p["probes"]), selected, strict=True):
        prior = original[prior_id]
        probe = key.endswith(tuple("probe-" + str(i) for i in range(1, 5)))
        if (
            current.get("id") != key
            or current.get("reference_case_id") != prior_id
            or current.get("protocol_cohort") != REVISION
            or current.get("predecessor_packet") != BASE
            or set(current)
            != set(prior) | {"reference_case_id", "protocol_cohort", "predecessor_packet"}
        ):
            raise AdmissionError("continuation_case_lineage_drift")
        for field in prior:
            if (
                field
                not in (
                    {"id", "sealed", "predecessor_packet"}
                    | ({"wire_digest"} if not probe else set())
                )
                and current.get(field) != prior[field]
            ):
                raise AdmissionError("continuation_question_or_selection_drift")
        sealed = current["sealed"]
        expected = _upgrade(prior, probe=probe, extension_id=extension_id)
        if sealed != expected:
            raise AdmissionError("continuation_sealed_request_or_source_drift")
        if probe:
            if current["wire"] != prior["wire"]:
                raise AdmissionError("continuation_probe_body_or_reference_drift")
            body = current["wire"]
        else:
            schema = schemas(
                list(sealed["units"]), sealed["response_purpose"], sealed["task_policy"]
            )
            body = wire(initial_context(sealed), ROUTES)
            if (
                schema != sealed["response_schemas"]
                or body != sealed["candidate_initial_wire"]
                or current["wire_digest"] != _digest(body)
            ):
                raise AdmissionError("continuation_actual_schema_or_wire_drift")
        guard(body)
        guard({k: v for k, v in body.items() if k not in {"max_tokens", "temperature"}})
    from src.workspace import d5_continuation_authority as authority

    core = p["campaign_extension"]["core"]
    snapshot_digest, members_digest, history_digest = authority.baseline_bindings(
        core.get("extension_id")
    )
    fixed = {
        **authority.window_fields(core.get("extension_id")),
        "revision": authority.AUTHORITY_REVISION,
        "program_id": authority.PROGRAM_ID,
        "parent_v19": {
            "extension_id": metadata()["programme"]["extension_id"],
            "authorization_digest": metadata()["programme"]["authorization_digest"],
            "row_digest": authority.PARENT_ROW,
            "scope_id": authority.PARENT_SCOPE,
            "scope_row_digest": authority.PARENT_SCOPE_ROW,
        },
        "capacity_ancestor": {
            "extension_id": authority.PROGRAM_ID + "-capacity-v15",
            "authorization_digest": "6dfa60a072ea45fbd097e1b26b06d27d489d18afaaf57d06d49c5af2a15c7596",
            "row_digest": "e04732bb950b9a1d173aefe6efec97bf8ae19ab917d5186c8d2d1f1f1605013a",
        },
        "snapshot_digest": snapshot_digest,
        **authority.capacity_fields(core.get("extension_id")),
        "period_limits": PERIOD_LIMITS,
        "campaign_limits": selected_limits(extension_id),
        "plan_digest": plan_digest(p),
        "budget_change": False,
    }
    if (
        set(p["campaign_extension"]) != {"core", "proposal_digest", "approved"}
        or p["campaign_extension"]["approved"] is not False
        or set(core) != set(fixed) | {"basis_members", "basis", "retained_exceptions"}
        or any(core.get(k) != v for k, v in fixed.items())
        or p.get("snapshot_digest") != snapshot_digest
        or _digest(core["basis_members"]) != members_digest
        or _digest(core["basis"]) != history_digest
        or _digest(core["retained_exceptions"]) != authority.HOLDS_DIGEST
        or core["basis"] != p["history"]
        or p["campaign_extension"]["proposal_digest"] != _digest(core)
    ):
        raise AdmissionError("continuation_plan_or_authority_binding_drift")


def owners(p: dict[str, Any]) -> tuple[str, str]:
    owner = "d5-continuation-" + p["packet_digest"][:16] + "-run"
    return owner, owner


def compile_packet(p: dict[str, Any]) -> dict[str, Any]:
    from src.workspace.d5_adapter import prepare_input

    actor = owners(p)[0]
    scope = "d5-" + p["packet_digest"][:24]
    compiled = {}
    extension = p["campaign_extension"]["core"]["extension_id"]
    for c in (*p["cases"], *p["probes"]):
        probe = "-probe-" in c["id"]
        raw = prepare_input(
            c["sealed"],
            scope_id=scope,
            packet_digest=p["packet_digest"],
            case_id=c["id"],
            operation="probe" if probe else "workflow",
            probe_wire=c["wire"] if probe else None,
            programme_amendment_digest=p["campaign_extension"]["proposal_digest"],
            operation_routes=ROUTES,
            scope_profile=PROFILE,
            operation_deadlines=DEADLINES,
            capacity_policy=p["capacity_policy"],
            repair_located_prose=True,
        ).snapshot()
        # Historical input digests use the producer that was sealed then.
        # Live admission independently requires both producers to match current code.
        raw["settings"].update(
            qualification_producer=p["adapter"],
            d5_campaign_revision=REVISION,
            continuation_producer=p["continuation_producer"],
        )
        if "comparison_producer" in raw["settings"]:
            raw["settings"]["comparison_producer"] = {
                name: p["code"][f"src/workspace/{name}"]
                for name in raw["settings"]["comparison_producer"]
            }
        if extension in {PLACEMENT_EXTENSION_ID, *PAIR_EXTENSIONS}:
            raw["settings"]["d5_continuation_variant"] = extension
        compiled[c["id"]] = {
            "owner": actor,
            "stage": "D" if probe else "B" if "-dev-" in c["id"] else "C",
            "input": raw,
        }
    return {case_id: compiled[case_id] for case_id in p["schedule"]}


def archived_template(p: dict[str, Any]) -> dict[str, Any]:
    """Inspect only the immutable November packet. It cannot authorize dispatch."""
    if (
        p.get("packet_digest") != ARCHIVED_PACKET_DIGEST
        or _digest({key: value for key, value in p.items() if key != "packet_digest"})
        != ARCHIVED_PACKET_DIGEST
    ):
        raise AdmissionError("continuation_archived_packet_digest_drift")
    return _template(p)


def template(p: dict[str, Any]) -> dict[str, Any]:
    verify_packet(p)
    return _template(p)


def _template(p: dict[str, Any]) -> dict[str, Any]:
    from src.workspace.d5_authorization import case_bindings

    core = p["campaign_extension"]["core"]
    compiled = compile_packet(p)
    return {
        "approved": False,
        "approved_by": None,
        "approved_at": None,
        "approval_source": None,
        "expires_at": None,
        "authorization_kind": "owner",
        "transport_mode": "provider",
        "campaign_revision": REVISION,
        "packet_digest": p["packet_digest"],
        "scope_id": "d5-" + p["packet_digest"][:24],
        "limits": p["limits"],
        "members": sorted({e["owner"] for e in compiled.values()}),
        "stages": selected_stages(core["extension_id"]),
        "case_order": list(compiled),
        "case_bindings_digest": _digest(case_bindings(compiled)),
        "code_bindings": p["code"],
        "adapter_binding": p["adapter"],
        "source_bindings": p["source_bindings"],
        "campaign_extension": p["campaign_extension"],
        "continuation_producer": p["continuation_producer"],
        "capacity_amendment_approved": False,
        "budget_adjustment_approved": False,
        "historical_uncertainty_exception_approved": False,
        "programme_limits": core["limits"],
        "period_limits": PERIOD_LIMITS,
        "programme_expires_at": core["programme_expiry"],
        **({"learn_recheck_reuse_approved": False} if core["extension_id"] in PAIR_EXTENSIONS else {}),
        **({"compare_recheck_reuse_approved": False} if core["extension_id"] in REUSED_DEVELOPMENT_EXTENSIONS else {}),
        **(
            {"programme_window_approved": False}
            if core["expiry_policy"]["programme_renewal"]
            else {}
        ),
    }


def receipt_matches(p: dict[str, Any], receipt: dict[str, Any]) -> bool:
    expected = template(p)
    mutable = {
        "approved",
        "approved_by",
        "approved_at",
        "approval_source",
        "expires_at",
        "authorization_kind",
        "transport_mode",
        "historical_uncertainty_exception_approved",
    }
    if expected["campaign_extension"]["core"]["capacity_change"]:
        mutable.add("capacity_amendment_approved")
    for flag in ("learn_recheck_reuse_approved", "compare_recheck_reuse_approved"):
        if flag in expected:
            mutable.add(flag)
    if "programme_window_approved" in expected:
        mutable.update(("programme_window_approved", "programme_expires_at"))
    return set(receipt) == set(expected) and all(
        receipt[k] == expected[k] for k in expected if k not in mutable
    )


def record(store: Any, p: dict[str, Any], receipt: dict[str, Any]) -> dict[str, Any]:
    from src.workspace.d5_authorization import record_external as scope_record
    from src.workspace.d5_benchmark import check_storage
    from src.workspace.d5_continuation_authority import record_external
    from src.workspace.d5_fixture import prepare_projects

    if not receipt_matches(p, receipt):
        raise AdmissionError("continuation_exact_owner_receipt_required")
    # Fail-closed two-phase recording: an authority row alone admits nothing.
    # An identical receipt may resume source/project preparation and scope
    # registration without a new identity, changed expiry or provider contact.
    # Different receipts are immutable-rejected by record_external.
    check_storage(store, p)
    activation = record_external(store, receipt, packet=p)
    prepare_projects(store, p)
    scope = scope_record(
        store,
        packet_digest=p["packet_digest"],
        scope_id=receipt["scope_id"],
        program_id=p["program_id"],
        compiled=compile_packet(p),
        receipt=receipt,
        expected_history=p["history"],
    )
    return {
        "activation": activation,
        "scope": scope,
        "provider_contacts": 0,
        "expires_at": receipt["expires_at"],
    }


def authorize_fixture(store: Any, p: dict[str, Any]) -> dict[str, Any]:
    with store.pool.connection() as conn:
        if not conn.execute("SELECT 1 FROM workspace_d5_fixture_marker").fetchone():
            raise AdmissionError("continuation_fixture_database_required")
    if (
        os.environ.get("WORKSPACE_D5_OFFLINE") != "1"
        or os.environ.get("ANTHROPIC_API_KEY") != "local-preview-disabled"
    ):
        raise AdmissionError("continuation_fixture_mock_only")
    value = template(p)
    value["capacity_amendment_approved"] = p["campaign_extension"]["core"]["capacity_change"]
    now = datetime.now(UTC)
    for flag in ("learn_recheck_reuse_approved", "compare_recheck_reuse_approved"):
        if flag in value:
            value[flag] = True
    if "programme_window_approved" in value:
        seconds = p["campaign_extension"]["core"]["expiry_policy"][
            "programme_window_seconds_from_approval"
        ]
        value.update(
            programme_window_approved=True,
            programme_expires_at=(now + timedelta(seconds=seconds)).isoformat(),
        )
    value.update(
        approved=True,
        approved_by="Synthetic disposable fixture, not owner approval",
        approved_at=now.isoformat(),
        approval_source="Offline fixture only",
        expires_at=min(
            now + timedelta(hours=23), datetime.fromisoformat(value["programme_expires_at"])
        ).isoformat(),
        authorization_kind="offline_fixture",
        transport_mode="mock",
        historical_uncertainty_exception_approved=True,
    )
    return record(store, p, value)
