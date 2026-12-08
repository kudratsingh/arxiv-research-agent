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


def configure(context: dict[str, Any], sealed: dict[str, Any]) -> None:
    from src.workspace.assistance_comparison_contract import schemas

    policy = sealed["task_policy"]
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
    context["repair_placement_revision"] = REVISION
    context["output_schema"] = transform_schema(schema)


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
    if context.get("phase") != "repair" or context.get("repair_placement_revision") != REVISION:
        raise AdmissionError("repair_placement_stage_or_revision_drift")
    _bounded(payload, _limits()["raw_draft_utf8_bytes"], "capacity_draft_bytes_exceeded")
    value = deepcopy(payload)
    response = value["response"]
    if response["disposition"] == "full_abstention":
        return value  # Existing validator requires the exact claim-free shape.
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
            ):
                raise AdmissionError("repair_claim_placement_invalid")
            seen.add(part)
            coverage[part][f"{role}_claim_ids"].append(f"c{position}")
    return value
