"""Compare captured SDK mock request bodies without turning fixtures into measurements."""

from __future__ import annotations

import argparse
import difflib
import json
from copy import deepcopy
from pathlib import Path
from typing import Any

from src.workspace.admission import _digest
from src.workspace.d5_benchmark import read, write
from src.workspace.d5_quality_guidance import (
    CHECKER_COVERAGE,
    CHECKER_GUIDANCE_VERSION,
    CHECKER_PROSE,
    GUIDANCE_VERSION,
    TARGETED_GUIDANCE_VERSION,
    guidance,
)
from src.workspace.d5_repair_placement import PAIR_REVISION, PAIR_RULE
from src.workspace.d5_repair_placement import REVISION as PLACEMENT_REVISION
from src.workspace.d5_repair_placement import RULE as PLACEMENT_RULE


def _pairs(result: dict[str, Any], case: str) -> list[dict[str, Any]]:
    contacts = result["raw_results"][case]["contacts"]
    phases = ("probe",) if len(contacts) == 2 else ("draft", "check", "repair", "recheck")
    assert len(contacts) == 2 * len(phases)
    pairs = []
    for phase, (count, message) in zip(
        phases, zip(contacts[::2], contacts[1::2], strict=True), strict=True
    ):
        assert (count["endpoint"], message["endpoint"]) == ("messages/count_tokens", "messages")
        assert count["body"] == {
            k: v for k, v in message["body"].items() if k not in {"max_tokens", "temperature"}
        }
        assert count["request_digest"] == _digest(count["body"])
        assert message["request_digest"] == _digest(message["body"])
        pairs.append(
            {
                "phase": phase,
                "message": message["body"],
                "paired_count": count["body"],
                "message_digest": message["request_digest"],
                "paired_count_digest": count["request_digest"],
            }
        )
    return pairs


def _display(body: dict[str, Any]) -> dict[str, Any]:
    view = deepcopy(body)
    view["messages"][0]["content"] = json.loads(view["messages"][0]["content"])
    return view


def _compare(old: dict[str, Any], new: dict[str, Any], mode: str, operation: str) -> None:
    old_view, new_view = _display(old), _display(new)
    for body, revision in (
        (old_view, GUIDANCE_VERSION),
        (new_view, TARGETED_GUIDANCE_VERSION),
    ):
        context = body["messages"][0]["content"]
        assert context["sealed_request"].pop("quality_guidance_revision") == revision
        if operation in {"draft", "repair"}:
            assert context.pop("authoring_guidance") == {
                "revision": revision,
                "text": guidance(operation, revision=revision, mode=mode),
            }
        else:
            assert "authoring_guidance" not in context
    assert old_view == new_view, f"unrelated request changes during {operation}"


def _compare_checker_routing(old: dict[str, Any], new: dict[str, Any]) -> None:
    before, after = _display(old), _display(new)
    old_context, new_context = (body["messages"][0]["content"] for body in (before, after))
    assert new_context.pop("checker_guidance_revision") == CHECKER_GUIDANCE_VERSION
    for key, appendix in (("coverage", CHECKER_COVERAGE), ("prose", CHECKER_PROSE)):
        assert new_context["quality_rubric"].pop(key) == (
            old_context["quality_rubric"].pop(key) + " " + appendix
        )
    assert before == after, "unexpected change outside checker rubric"


def _lines(wire: dict[str, Any]) -> list[str]:
    return json.dumps(_display(wire), ensure_ascii=False, sort_keys=True, indent=2).splitlines(
        keepends=True
    ) + ["\n"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", required=True, type=Path)
    parser.add_argument("--after", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    variants = parser.add_mutually_exclusive_group()
    variants.add_argument("--checker-routing", action="store_true")
    variants.add_argument("--repair-placement", action="store_true")
    variants.add_argument("--comparison-pair", action="store_true")
    args = parser.parse_args()
    before = read(args.before / "MOCK-RESULTS.json.gz")
    after = read(args.after / "MOCK-RESULTS.json.gz")
    old_packet = read(args.before / "PACKET.json.gz")
    new_packet = read(args.after / "PACKET.json.gz")
    sources = {c["id"]: c for c in (*new_packet["cases"], *new_packet["probes"])}
    old_order = old_packet["schedule"]
    if args.comparison_pair:
        assert new_packet["schedule"] == old_order[1:]
    elif args.repair_placement:
        assert new_packet["schedule"] == [case for case in old_order if "-probe-" not in case]
    elif args.checker_routing:
        assert new_packet["schedule"] == old_order[6:] + old_order[:6]
    else:
        assert old_order == new_packet["schedule"]
    old_index = read(args.before / "BINDINGS.json")["ordered_requests"]
    new_index = read(args.after / "BINDINGS.json")["ordered_requests"]
    captured_before, captured_after, bindings, diff = {}, {}, {}, []
    for case in new_packet["schedule"]:
        captured_before[case] = _pairs(before, case)
        captured_after[case] = _pairs(after, case)
        rows = []
        for index, (prior, current) in enumerate(
            zip(captured_before[case], captured_after[case], strict=True)
        ):
            phase = current["phase"]
            assert prior["phase"] == phase
            if args.comparison_pair:
                paired = sources[case]["sealed"].get("repair_placement_revision") == PAIR_REVISION
                if paired and phase in {"repair", "recheck"}:
                    assert prior["paired_count_digest"] != current["paired_count_digest"]
                    for name in ("message", "paired_count"):
                        old_ctx, new_ctx = (
                            _display(item[name])["messages"][0]["content"]
                            for item in (prior, current)
                        )
                        assert old_ctx["sealed_request"] == new_ctx["sealed_request"]
                        if phase == "repair":
                            assert old_ctx["repair_placement_revision"] == PLACEMENT_REVISION
                            assert new_ctx["repair_placement_revision"] == PAIR_REVISION
                            assert new_ctx["coverage_wire_rule"] == PAIR_RULE
                else:
                    assert prior == current, f"unrelated SDK request changed: {case}/{phase}"
            elif args.repair_placement:
                if phase == "repair" and "repair_placement_revision" in sources[case]["sealed"]:
                    for name in ("message", "paired_count"):
                        before_view, after_view = _display(prior[name]), _display(current[name])
                        old_ctx, new_ctx = (
                            b["messages"][0]["content"] for b in (before_view, after_view)
                        )
                        assert new_ctx.pop("repair_placement_revision") == PLACEMENT_REVISION
                        assert new_ctx.pop("coverage_wire_rule") == PLACEMENT_RULE
                        old_ctx.pop("coverage_wire_rule")
                        assert new_ctx["authoring_guidance"]["revision"] == PLACEMENT_REVISION
                        for ctx in (old_ctx, new_ctx):
                            for key in (
                                "identity_contract",
                                "authoring_guidance",
                                "comparison_contract",
                                "request_quality_rule",
                            ):
                                ctx.pop(key)
                        assert old_ctx == new_ctx
                        assert (
                            before_view["output_config"]["format"]["schema"]
                            != after_view["output_config"]["format"]["schema"]
                        )
                        assert prior[name] != current[name]
                    assert prior["paired_count_digest"] != current["paired_count_digest"]
                else:
                    assert prior == current, f"unrelated SDK request changed: {case}/{phase}"
            elif args.checker_routing:
                if phase in {"check", "recheck"}:
                    _compare_checker_routing(prior["message"], current["message"])
                    _compare_checker_routing(prior["paired_count"], current["paired_count"])
                    assert prior["message_digest"] != current["message_digest"]
                    assert prior["paired_count_digest"] != current["paired_count_digest"]
                else:
                    assert prior == current
            elif phase == "probe":
                assert prior == current
            else:
                mode = sources[case]["sealed"]["assistance"]["mode"]
                _compare(prior["message"], current["message"], mode, phase)
                _compare(prior["paired_count"], current["paired_count"], mode, phase)
                assert prior["message_digest"] != current["message_digest"]
                assert prior["paired_count_digest"] != current["paired_count_digest"]
            if index == 0:
                for entry, lookup in ((prior, old_index), (current, new_index)):
                    assert entry["message_digest"] == lookup[case]["message_digest"]
                    assert entry["paired_count_digest"] == lookup[case]["count_digest"]
            rows.append(
                {
                    "phase": phase,
                    "sealed_initial": index == 0,
                    "before_message": prior["message_digest"],
                    "after_message": current["message_digest"],
                    "before_count": prior["paired_count_digest"],
                    "after_count": current["paired_count_digest"],
                    "live_input_tokens": None,
                }
            )
            for key in ("message", "paired_count"):
                diff.extend(
                    difflib.unified_diff(
                        _lines(prior[key]),
                        _lines(current[key]),
                        f"before/{case}/{phase}/{key}",
                        f"after/{case}/{phase}/{key}",
                    )
                )
        bindings[case] = rows
    count = 20 if args.comparison_pair else 24 if args.repair_placement else 28
    assert sum(map(len, bindings.values())) == count
    for filename, capture in (
        ("REQUESTS-BEFORE.json.gz", captured_before),
        ("REQUESTS-AFTER.json.gz", captured_after),
    ):
        write(args.out / filename, {"captured": capture, "mock_transport": True})
    write(
        args.out / "PAIRED-COUNT-BINDINGS.json",
        {
            "prior_packet": old_packet["packet_digest"],
            "successor_packet": new_packet["packet_digest"],
            "mock_transport": True,
            "binding_note": (
                "Initial bodies are sealed. Later bodies depend on the actual preceding outputs "
                "and will be paired and measured afresh. No provider token fit was measured."
            ),
            "cases": bindings,
        },
    )
    (args.out / "TRANSMITTED-REQUEST-DIFF.patch").write_text("".join(diff))
    if args.comparison_pair:
        print("PASS: exact SDK request bodies and 20 paired-count bindings; only two paired repairs and their response-bound rechecks changed")
    elif args.repair_placement:
        print(
            "PASS: exact SDK request bodies and 24 paired-count bindings; only four claim-bearing comparison repairs changed"
        )
    else:
        print(
            "PASS: exact SDK request bodies and 28 paired-count bindings; 4 probes byte-equivalent"
        )
    if args.checker_routing:
        print(
            "PASS: 12 check/recheck pairs changed only in the sealed checker rubric; 12 draft/repair pairs unchanged"
        )


if __name__ == "__main__":
    main()
