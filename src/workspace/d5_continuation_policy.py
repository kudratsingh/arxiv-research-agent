"""Prospective bounded continuation; no authority, provider I/O or legacy changes."""

from __future__ import annotations

from typing import Any

from src.workspace.d5_capacity_policy import DEADLINES as DEADLINES
from src.workspace.d5_capacity_policy import ROUTES as ROUTES

REVISION = "d5-behavior-continuation-v20"
PROFILE = "consolidated-machine-evaluation-v12"
LIMITS: dict[str, Any] = {
    "jobs": 10,
    "messages": 28,
    "counts": 28,
    "usd": "22",
    "new_usd": "9.20",
    "workflow_usd": "1.20",
    "probe_usd": "0.50",
    "headroom_usd": "2.00",
    "concurrency": 1,
}
PLACEMENT_EXTENSION_ID = "research-evaluation-20261105-v1-behavior-v20-repair-placement-v1"
PAIR_EXTENSION_ID = "research-evaluation-20261105-v1-behavior-v20-comparison-pair-v1"
LAUNCH_RECOVERY_EXTENSION_ID = "research-evaluation-20261105-v1-behavior-v20-comparison-pair-launch-v1"
RESEARCH_ONLY_EXTENSION_ID = "research-evaluation-20261105-v1-behavior-v20-unrun-research-v1"
RESEARCH_REMAINDER_EXTENSION_ID = "research-evaluation-20261105-v1-behavior-v20-research-remainder-v1"
REUSED_DEVELOPMENT_EXTENSIONS = frozenset({RESEARCH_ONLY_EXTENSION_ID, RESEARCH_REMAINDER_EXTENSION_ID})
PAIR_EXTENSIONS = frozenset({PAIR_EXTENSION_ID, LAUNCH_RECOVERY_EXTENSION_ID, *REUSED_DEVELOPMENT_EXTENSIONS})
RESEARCH_REMAINDER_LIMITS = {**LIMITS, "jobs": 2, "messages": 8, "counts": 8, "new_usd": "2.40"}
RESEARCH_ONLY_LIMITS = {**LIMITS, "jobs": 3, "messages": 12, "counts": 12, "new_usd": "3.60"}
PAIR_LIMITS = {**LIMITS, "jobs": 5, "messages": 20, "counts": 20, "new_usd": "6.00"}
PLACEMENT_LIMITS = {**LIMITS, "jobs": 6, "messages": 24, "counts": 24, "new_usd": "7.20"}
PLACEMENT_PROBE_EVIDENCE_DIGEST = "71b09f6444b802235c301324337e458cd97ca5deb19f72bcd45f773a347e4d3a"

PROGRAM_LIMITS = {"new_jobs": 64, "messages": 160, "counts": 200, "usd": "22", "concurrency": 1}
PERIOD_LIMITS = {"day_usd": "22", "month_usd": "22"}
PROGRAMME_EXPIRY = "2026-11-21T11:03:57+00:00"
CASE_MAP = {
    "continuation-v20-dev-learn": "campaign-dev-learn",
    "continuation-v20-dev-compare": "campaign-dev-compare",
    "continuation-v20-research-memory": "campaign-eval-research-memory",
    "continuation-v20-research-retrieval": "campaign-eval-research-retrieval",
    "continuation-v20-research-verification": "campaign-eval-research-verification",
    "continuation-v20-research-insufficient": "campaign-eval-research-insufficient",
    "continuation-v20-probe-1": "campaign-probe-1",
    "continuation-v20-probe-2": "campaign-probe-2",
    "continuation-v20-probe-3": "campaign-probe-3",
    "continuation-v20-probe-4": "campaign-probe-4",
}
PROGRESSION = {
    "revision": "metered-evaluation-content-isolation-v20",
    "development": "Both new development identities require complete current-response final checker contracts. Only fully decisive negative judgments can permit progression after quality rejection, and they grant no acceptance.",
    "evaluation": "A narrowly allowlisted, independently reproduced, fully received end_turn and fully metered semantic content failure fails only that case. No invalid-first-draft repair, salvage or acceptance.",
    "global_stop": "Provider/auth/accounting/binding/capacity errors, missing or malformed judgments, any unresolved terminal judgment including mixed negative and unresolved verdicts, truncation, new uncertainty, expiry, revocation or cancellation stop all dispatch.",
    "retries": 0,
    "maximum_quality_repairs": 1,
    "mandatory_recheck": True,
}


CHECKER_FIRST_PROGRESSION = {
    **PROGRESSION,
    "revision": "checker-first-metered-isolation-v20.3",
    "probes": (
        "Run the four frozen checker batches first, in order, under their own "
        "authorization, binding, metering and complete-response gates. A global stop "
        "still ends all dispatch. Probe outcomes do not satisfy development contracts."
    ),
}


def selected_limits(extension_id: str) -> dict[str, Any]:
    if extension_id == RESEARCH_REMAINDER_EXTENSION_ID:
        return RESEARCH_REMAINDER_LIMITS
    if extension_id == RESEARCH_ONLY_EXTENSION_ID:
        return RESEARCH_ONLY_LIMITS
    if extension_id in PAIR_EXTENSIONS:
        return PAIR_LIMITS
    return PLACEMENT_LIMITS if extension_id == PLACEMENT_EXTENSION_ID else LIMITS


def selected_stages(extension_id: str) -> list[str]:
    if extension_id in REUSED_DEVELOPMENT_EXTENSIONS:
        return ["C"]
    return ["B", "C"] if extension_id in {PLACEMENT_EXTENSION_ID, *PAIR_EXTENSIONS} else ["B", "C", "D"]


def selected_policy(extension_id: str) -> tuple[list[str], dict[str, Any]]:
    from src.workspace.d5_continuation_authority import CHECKER_ROUTING_EXTENSION_ID

    order = list(CASE_MAP)
    if extension_id == CHECKER_ROUTING_EXTENSION_ID:
        return order[6:] + order[:6], CHECKER_FIRST_PROGRESSION
    if extension_id in REUSED_DEVELOPMENT_EXTENSIONS:
        return order[4 if extension_id == RESEARCH_REMAINDER_EXTENSION_ID else 3:6], {
            **PROGRESSION,
            "revision": (
                "remaining-research-with-two-bound-development-contracts-v20.7"
                if extension_id == RESEARCH_REMAINDER_EXTENSION_ID
                else "unrun-research-with-two-bound-development-contracts-v20.6"
            ),
            "development": (
                "Require explicit authorization for both exact, fully metered historical "
                "Learn and Compare final checker contracts. Their failed quality verdicts "
                "remain failed. No development or Memory reruns."
            ),
            "probes": "Preserve 20 historical machine-reference verdicts. No new probes.",
        }
    if extension_id in PAIR_EXTENSIONS:
        return order[1:6], {
            **PROGRESSION,
            "revision": "paired-comparison-repair-with-bound-learn-v20.5",
            "development": (
                "Require the expressly approved, unchanged and fully metered historical Learn "
                "recheck as contract evidence only and a fresh current-scope Compare final checker "
                "contract. The original failed Learn quality verdict remains failed."
            ),
            "probes": "Carry forward the same 20 original machine-reference verdicts. No new probes.",
        }
    if extension_id == PLACEMENT_EXTENSION_ID:
        return order[:6], {
            **PROGRESSION,
            "revision": "comparison-repair-with-historical-probes-v20.4",
            "probes": "Carry forward the 20 frozen machine-reference verdicts from their original stopped scope. No probes authorized here.",
        }
    return order, PROGRESSION


def requires_development(receipt: dict[str, Any], stage: str) -> bool:
    from src.workspace.d5_continuation_authority import CHECKER_ROUTING_EXTENSION_ID

    extension_id = receipt.get("campaign_extension", {}).get("core", {}).get("extension_id")
    return stage != "B" and not (stage == "D" and extension_id == CHECKER_ROUTING_EXTENSION_ID)


def enabled(settings: dict[str, Any]) -> bool:
    return settings.get("d5_campaign_revision") == REVISION


def registration(
    conn: Any, program_id: str, compiled: dict[str, Any], receipt: dict[str, Any]
) -> None:
    from src.workspace.admission import AdmissionError
    from src.workspace.d5_campaign_extension import validate_scope
    from src.workspace.d5_capacity_policy import POLICY

    extension_id = receipt.get("campaign_extension", {}).get("core", {}).get("extension_id")
    order, _ = selected_policy(extension_id)
    if (
        receipt.get("campaign_revision") != REVISION
        or receipt.get("limits") != selected_limits(extension_id)
        or receipt.get("stages") != selected_stages(extension_id)
        or list(compiled) != order
        or receipt.get("case_order") != order
        or [entry["stage"] for entry in compiled.values()]
        != ["D" if "-probe-" in key else "B" if "-dev-" in key else "C" for key in order]
        or any(
            not enabled(e["input"]["settings"])
            or e["input"]["settings"].get("operation_routes") != ROUTES
            or e["input"]["settings"].get("operation_deadlines") != DEADLINES
            or e["input"]["settings"].get("d5_capacity_policy") != POLICY
            for e in compiled.values()
        )
    ):
        raise AdmissionError("continuation_exact_schedule_or_routes_required")
    validate_scope(conn, program_id, receipt)


def guard_order(conn: Any, bound: dict[str, Any], case_id: str) -> None:
    from src.workspace.admission import AdmissionError
    from src.workspace.d5_campaign_policy import audit_outcomes
    from src.workspace.d5_campaign_v19_policy import require_development_contracts
    from src.workspace.d5_case_isolation import require_classified_outcomes

    receipt = bound["authorization_record"]
    extension_id = receipt.get("campaign_extension", {}).get("core", {}).get("extension_id")
    order, _ = selected_policy(extension_id)
    if (
        bound["authorization_record"].get("campaign_revision") != REVISION
        or bound["authorization_record"].get("case_order") != order
        or set(bound["cases"]) != set(order)
        or case_id not in order
    ):
        raise AdmissionError("continuation_schedule_binding_drift")
    done = audit_outcomes(conn, bound["id"])
    if any(key not in done for key in order[: order.index(case_id)]):
        raise AdmissionError("campaign_previous_case_not_terminal")
    require_classified_outcomes(conn, bound["id"], bound["cases"])
    if requires_development(receipt, bound["cases"][case_id]["stage"]):
        require_development_contracts(conn, bound)
