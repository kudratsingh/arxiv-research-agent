"""Claim placement is the sole wire mapping for a sealed comparison repair."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from anthropic import transform_schema

from src.workspace.admission import AdmissionError
from src.workspace.assistance_capacity_contract import _bounded, _limits

REVISION = "d5-comparison-repair-claim-placement-v20.4"
RULE = (
    "This repair returns the whole replacement response. In the same object as each "
    "emitted claim's text and evidence, give nonempty placements naming the exact "
    "requested part and its answer or context role. This includes relative edits, "
    "replacements, and any unchanged claims you retain. Example: "
    'placements: [{"part_id":"p1","role":"answer"}]. An excerpt-level contrast '
    "that answers p1 in part may use that placement; separate source notes that "
    "only orient the comparison use context. Keep each genuine gap in its coverage "
    "row and use partial when the comparison leaves gaps. The coverage rows declare "
    "only status and gap reasons; never send a second claim mapping there. The "
    "server derives answer/context claim IDs and requires every claim to be placed. "
    "Drop claims with no relevant part. Full abstention has no claims or placements."
)


PAIR_REVISION = "d5-comparison-repair-paired-finding-v20.5"
PAIR_RULE = (
    "For each comparison part, give a single comparative finding in coverage.<part>.finding "
    "or explicitly abstain with status lacks_evidence and finding null. A finding must "
    "state one supported contrast between the works, using source_a_handle and "
    "source_b_handle from the distinct selected works. Keep remaining gaps under "
    "partial. Qualitative method contrasts need evidence of both methods. Performance "
    "contrasts require comparable evaluation, metrics and conditions. If the evidence "
    "does not support a contrast, preserve the gaps and put single-source notes in "
    "claims with context placements for the comparison. These notes can still answer "
    "other requested parts. Never give a claim in claims an answer placement for the "
    "comparison. The server adds each finding as the next positional claim after "
    "claims and derives its comparison answer reference. No second mapping. Full "
    "abstention keeps its original claim-free form. The fresh recheck independently "
    "judges whether both passages support the same entire finding."
)


def configure(context: dict[str, Any], sealed: dict[str, Any]) -> None:
    from src.workspace.assistance_comparison_contract import schemas

    policy = sealed["task_policy"]
    revision = sealed.get("repair_placement_revision", REVISION)
    if revision not in {REVISION, PAIR_REVISION}:
        raise AdmissionError("repair_placement_stage_or_revision_drift")
    schema = schemas(list(sealed["units"]), sealed["response_purpose"], policy)["local"]
    definitions = schema["$defs"]

    def target(ref: dict[str, Any]) -> dict[str, Any]:
        return dict_ref(definitions, ref)

    # Only the claim-bearing branch needs a mapping. Full abstention is unchanged.
    normal = [
        node["properties"]
        for node in definitions.values()
        if {"claims", "coverage"} <= node.get("properties", {}).keys()
    ]
    if len(normal) != 1:
        raise AdmissionError("repair_placement_schema_binding_drift")
    rows = normal[0]
    claims = rows["claims"]
    parts = target(rows["coverage"])["properties"]
    ids = [part["id"] for part in policy["requested_parts"]]
    if set(parts) != set(ids):
        raise AdmissionError("repair_placement_part_binding_drift")
    claim = target(claims["items"])
    claim["properties"]["placements"] = {
        "description": "At least one requested part and its role for this claim. Never repeat a part.",
        "type": "array",
        "minItems": 1,
        "maxItems": len(ids),
        "items": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "part_id": {"type": "string", "enum": ids},
                "role": {"type": "string", "enum": ["answer", "context"]},
            },
            "required": ["part_id", "role"],
        },
    }
    claim["required"].append("placements")
    claims["description"] = (
        "Only atomic qualified cited claims. The server assigns c1, c2 and later positions. "
        "Give this claim's placements in the same object."
    )
    for name in parts:
        parts[name]["description"] = "One status and all genuine gap reasons for this sealed part."
    for ref in {part["$ref"] for part in parts.values()}:
        coverage = target({"$ref": ref})
        for key in ("answer_claim_ids", "context_claim_ids"):
            del coverage["properties"][key]
            coverage["required"].remove(key)
    if revision == PAIR_REVISION:
        _pair_schema(definitions, parts, claims, claim, policy, sealed["units"])
    context["repair_placement_revision"] = revision
    context["output_schema"] = transform_schema(schema)


def _pair_schema(
    definitions: dict[str, Any],
    parts: dict[str, Any],
    claims: dict[str, Any],
    claim: dict[str, Any],
    policy: dict[str, Any],
    units: dict[str, Any],
) -> None:
    comparison_parts = {p["id"] for p in policy["requested_parts"] if p["kind"] == "comparison"}
    other_parts = sorted(set(parts) - comparison_parts)
    works = sorted({unit["work_id"] for unit in units.values()})
    if len(works) != 2 or len(comparison_parts) != 1:
        raise AdmissionError("repair_pair_requires_two_works_and_one_part")
    # A dedicated slot uses disjoint named enums. No pair of identical/same-work
    # handles can satisfy the SDK schema, even when a work has several passages.
    properties = claim["properties"]
    placement = properties["placements"]["items"]
    alternatives = []
    for ids, roles in (
        (other_parts, ["answer", "context"]),
        (sorted(comparison_parts), ["context"]),
    ):
        if ids:
            branch = deepcopy(placement)
            branch["properties"]["part_id"]["enum"] = ids
            branch["properties"]["role"]["enum"] = roles
            alternatives.append(branch)
    properties["placements"]["items"] = {"anyOf": alternatives}
    claims["minItems"] = 0
    claims["maxItems"] -= 1
    claims["description"] = "Ordinary cited claims. Use context placements for comparison notes."

    finding = {"text": properties["text"], "required_scope": properties["required_scope"]}
    for label, work in zip(("source_a_handle", "source_b_handle"), works, strict=True):
        finding[label] = {
            "type": "string",
            "enum": sorted(h for h, unit in units.items() if unit["work_id"] == work),
            "description": f"A selected passage from {work}.",
        }
    definitions["PairedRepairFinding"] = {
        "type": "object", "additionalProperties": False,
        "properties": finding, "required": list(finding),
        "description": "One supported comparative finding using both passages.",
    }
    part = next(iter(comparison_parts))
    original = dict_ref(definitions, parts[part])
    branches = []
    for name, statuses, pair in (
        ("PairedRepairAnswer", ["answered", "partial"], {"$ref": "#/$defs/PairedRepairFinding"}),
        ("PairedRepairAbstention", ["lacks_evidence"], {"type": "null"}),
    ):
        branch = deepcopy(original)
        branch["properties"]["status"]["enum"] = statuses
        branch["properties"]["finding"] = pair
        branch["required"].append("finding")
        branch["description"] = (
            "One comparative finding with no gaps when answered, or real gaps when partial."
            if len(statuses) > 1
            else "Explicit comparison abstention. Retain evidence gaps and keep source notes as context."
        )
        definitions[name] = branch
        branches.append({"$ref": f"#/$defs/{name}"})
    parts[part] = {"anyOf": branches}


def _pair_claim(
    response: dict[str, Any], context: dict[str, Any]
) -> tuple[str, dict[str, Any] | None]:
    sealed = context["sealed_request"]
    (part,) = [p["id"] for p in sealed["task_policy"]["requested_parts"] if p["kind"] == "comparison"]
    row = response["coverage"].get(part, {})
    if set(row) != {"status", "gap_reasons", "finding"}:
        raise AdmissionError("repair_pair_exact_comparison_row_required")
    finding = row.pop("finding")
    if finding is None:
        if row["status"] != "lacks_evidence":
            raise AdmissionError("repair_pair_abstention_requires_evidence_gap")
        return part, None
    if (
        row["status"] not in {"answered", "partial"}
        or not isinstance(finding, dict)
        or set(finding) != {"text", "required_scope", "source_a_handle", "source_b_handle"}
    ):
        raise AdmissionError("repair_pair_finding_invalid")
    units = sealed["units"]
    handles = [finding["source_a_handle"], finding["source_b_handle"]]
    works = sorted({unit["work_id"] for unit in units.values()})
    if len(works) != 2 or any(
        not isinstance(handle, str) or units.get(handle, {}).get("work_id") != work
        for handle, work in zip(handles, works, strict=True)
    ):
        raise AdmissionError("repair_pair_requires_selected_passage_from_each_work")
    return part, {
        "text": finding["text"], "required_scope": finding["required_scope"], "handles": handles,
    }


def dict_ref(definitions: dict[str, Any], ref: dict[str, Any]) -> dict[str, Any]:
    prefix = "#/$defs/"
    value = ref.get("$ref")
    if not isinstance(value, str) or not value.startswith(prefix):
        raise AdmissionError("repair_placement_schema_binding_drift")
    node = definitions.get(value.removeprefix(prefix))
    if not isinstance(node, dict):
        raise AdmissionError("repair_placement_schema_binding_drift")
    return node


def decode(payload: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    """Convert an explicit repair mapping to the ordinary coverage contract."""
    revision = context.get("repair_placement_revision")
    if context.get("phase") != "repair" or revision not in {REVISION, PAIR_REVISION}:
        raise AdmissionError("repair_placement_stage_or_revision_drift")
    _bounded(payload, _limits()["raw_draft_utf8_bytes"], "capacity_draft_bytes_exceeded")
    value = deepcopy(payload)
    response = value["response"]
    if response["disposition"] == "full_abstention":
        return value  # Existing validator requires the exact claim-free shape.
    comparison, finding = _pair_claim(response, context) if revision == PAIR_REVISION else (None, None)
    coverage = response["coverage"]
    ids = {part["id"] for part in context["sealed_request"]["task_policy"]["requested_parts"]}
    if set(coverage) != ids or any(
        set(row) != {"status", "gap_reasons"} for row in coverage.values()
    ):
        raise AdmissionError("repair_placement_parallel_mapping_or_parts_invalid")
    for row in coverage.values():
        row.update(answer_claim_ids=[], context_claim_ids=[])
    for position, claim in enumerate(response["claims"], 1):
        placements = claim.pop("placements", None)
        if not isinstance(placements, list) or not placements:
            raise AdmissionError("repair_claim_placement_required")
        seen = set()
        for placement in placements:
            if not isinstance(placement, dict) or set(placement) != {"part_id", "role"}:
                raise AdmissionError("repair_claim_placement_invalid")
            part, role = placement["part_id"], placement["role"]
            if (
                not isinstance(part, str)
                or part not in ids
                or part in seen
                or role not in ("answer", "context")
                or (part == comparison and role == "answer")
            ):
                raise AdmissionError("repair_claim_placement_invalid")
            seen.add(part)
            coverage[part][f"{role}_claim_ids"].append(f"c{position}")
    if finding is not None and comparison is not None:
        response["claims"].append(finding)
        coverage[comparison]["answer_claim_ids"] = [f"c{len(response['claims'])}"]
    return value
