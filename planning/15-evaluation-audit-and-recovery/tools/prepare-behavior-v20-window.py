"""Seal and replay a prospective v20 window using only disposable storage."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import subprocess
from copy import deepcopy
from pathlib import Path

import src
from src.workspace.admission import _digest
from src.workspace.assistance import capacity
from src.workspace.d5_benchmark import read, write
from src.workspace.d5_campaign import run
from src.workspace.d5_comparison_transport import (
    ComparisonCampaignTransport,
    assert_paired_contacts,
)
from src.workspace.d5_continuation_packet import authorize_fixture, compile_packet, freeze, template
from src.workspace.d5_continuation_policy import CASE_MAP
from src.workspace.d5_continuation_report import markdown
from src.workspace.d5_fixture import install
from src.workspace.d5_quality_guidance import CHECKER_GUIDANCE_VERSION, TARGETED_GUIDANCE_VERSION
from src.workspace.d5_repair_placement import PAIR_REVISION
from src.workspace.d5_repair_placement import REVISION as PLACEMENT_REVISION
from tests.d5_campaign_gate import storage


def _without_authoring(wire: dict) -> dict:
    body = deepcopy(wire)
    context = json.loads(body["messages"][0]["content"])
    context.pop("authoring_guidance")
    context["sealed_request"].pop("quality_guidance_revision")
    body["messages"][0]["content"] = context
    return body


def _confirm_guidance_only(original: dict, current: dict) -> None:
    before, after = deepcopy(original), deepcopy(current)
    candidates = []
    for case in (before, after):
        sealed = case["sealed"]
        measured_fields = {
            "stage_input_bytes_max",
            "input_bytes_reserved",
            "offline_token_estimates",
        }
        assert sealed["capacity"] == capacity(sealed)
        for field in measured_fields:
            sealed["capacity"].pop(field)
        actual_wire = sealed.pop("candidate_initial_wire")
        assert case.pop("wire_digest") == _digest(actual_wire)
        case["sealed"].pop("quality_guidance_revision")
        candidates.append(actual_wire)
    assert before == after, "case or evidence changed beyond authoring guide"
    assert candidates[0] != candidates[1], "draft body must change"
    assert _without_authoring(candidates[0]) == _without_authoring(candidates[1])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    variants = parser.add_mutually_exclusive_group()
    variants.add_argument("--authentication-successor", action="store_true")
    variants.add_argument("--evaluation-successor", action="store_true")
    variants.add_argument("--checker-routing-successor", action="store_true")
    variants.add_argument("--historical-probes", type=Path)
    parser.add_argument("--compare-packet", type=Path)
    parser.add_argument("--pair-successor", action="store_true")
    args = parser.parse_args()
    if (
        os.environ.get("ANTHROPIC_API_KEY") != "local-preview-disabled"
        or os.environ.get("WORKSPACE_D5_OFFLINE") != "1"
        or os.environ.get("WORKSPACE_TEST_POSTGRES_URL")
        or Path(src.__file__).resolve() != Path.cwd() / "src/__init__.py"
    ):
        parser.error(
            "run from checkout root using the sentinel, offline mode and a fresh automatic Postgres"
        )
    dirt = subprocess.check_output(
        ["git", "status", "--porcelain", "--untracked-files=no"], text=True
    )
    if dirt:
        parser.error("tracked files must match the application commit")
    if any(
        args.out.resolve().is_relative_to(Path(prefix))
        for prefix in ("/tmp", "/private/tmp", "/private/var/folders")
    ):
        parser.error("use a new directory under permanent evidence storage")
    args.out.mkdir(mode=0o700)
    historical_probes = read(args.historical_probes) if args.historical_probes else None
    if args.pair_successor and historical_probes is None:
        parser.error("--pair-successor requires --historical-probes")
    successor = (
        args.authentication_successor
        or args.evaluation_successor
        or args.checker_routing_successor
        or historical_probes is not None
    )
    if successor and args.compare_packet is None:
        parser.error("supply the exact stopped predecessor packet as --compare-packet")
    old = read(
        args.compare_packet
        or Path("planning/15-evaluation-audit-and-recovery/evidence/behavior-v20/packet.json.gz")
    )
    snapshot = read(args.snapshot)
    # Historical row hashes include PostgreSQL's rendered UTC timestamps.
    os.environ["PGTZ"] = "UTC"
    with storage() as store:
        install(store, snapshot, fixture=True)
        packet = freeze(
            store,
            snapshot,
            new_window=not successor,
            authentication_successor=args.authentication_successor,
            evaluation_successor=args.evaluation_successor,
            checker_routing_successor=args.checker_routing_successor,
            historical_probe_evidence=historical_probes,
            pair_successor=args.pair_successor,
        )
        compiled = compile_packet(packet)
        old_cases = {case["id"]: case for case in (*old["cases"], *old["probes"])}
        requests = {}
        for case in (*packet["cases"], *packet["probes"]):
            key = case["id"]
            original = old_cases[key]
            if args.pair_successor:
                expected = deepcopy(original)
                if any(p["kind"] == "comparison" for p in expected["sealed"]["task_policy"]["requested_parts"]):
                    expected["sealed"]["repair_placement_revision"] = PAIR_REVISION
                assert case == expected, f"unrelated case binding changed for {key}"
            elif historical_probes is not None:
                comparable = deepcopy(case)
                if "repair_placement_revision" in comparable["sealed"]:
                    assert (
                        comparable["sealed"].pop("repair_placement_revision") == PLACEMENT_REVISION
                    )
                assert comparable == original, f"unrelated case binding changed for {key}"
            elif args.checker_routing_successor and "wire" not in case:
                prior = deepcopy(case)
                assert prior["sealed"].pop("checker_guidance_revision") == CHECKER_GUIDANCE_VERSION
                assert prior == original, f"non-checker request binding changed for {key}"
            elif (
                args.evaluation_successor
                and "wire" not in case
                and original["sealed"]["quality_guidance_revision"] != TARGETED_GUIDANCE_VERSION
            ):
                _confirm_guidance_only(original, case)
            else:
                assert original == case, f"sealed case, source or request drift for {key}"
            wire = case["wire"] if "wire" in case else case["sealed"]["candidate_initial_wire"]
            count = {
                name: value
                for name, value in wire.items()
                if name not in {"max_tokens", "temperature"}
            }
            requests[key] = {
                "message_digest": _digest(wire),
                "count_digest": _digest(count),
                "input_digest": _digest(compiled[key]["input"]),
                "original_case_exact": case == original,
            }
        assert old["scoring"] == packet["scoring"]
        if not successor:
            assert old["history"] == packet["history"]
        packet_path = args.out / "PACKET.json.gz"
        write(packet_path, packet)
        write(args.out / "AUTHORIZATION-TEMPLATE.json", template(packet))
        write(args.out / "WINDOW-PROPOSAL.json", packet["campaign_extension"])
        binding = {
            "application": packet["application_commit"],
            "packet_digest": packet["packet_digest"],
            "packet_file_sha256": hashlib.sha256(packet_path.read_bytes()).hexdigest(),
            "proposal_digest": packet["campaign_extension"]["proposal_digest"],
            "scope": template(packet)["scope_id"],
            "snapshot_digest": packet["snapshot_digest"],
            "archived_predecessor": old["packet_digest"],
            "ordered_requests": requests,
            "transport": "MockTransport",
            "provider_contacts": 0,
            "provider_spend_USD": "0",
            "human_review": None,
        }
        write(args.out / "BINDINGS.json", binding)
        receipt = authorize_fixture(store, packet)
        write(args.out / "SYNTHETIC-ACTIVATION.json", receipt)
        transports: dict[str, ComparisonCampaignTransport] = {}

        def factory(key: str) -> ComparisonCampaignTransport:
            if key in transports:
                raise AssertionError("duplicate dispatch")
            transports[key] = ComparisonCampaignTransport(CASE_MAP[key], repair_all=True)
            return transports[key]

        try:
            report = asyncio.run(
                run(
                    store,
                    packet,
                    offline=True,
                    transport_factory=factory,
                    progress=lambda item: print(item["case_id"], item["state"], flush=True),
                )
            )
            write(args.out / "MOCK-RESULTS.json.gz", report)
            (args.out / "MOCK-REPORT.md").write_text(
                "# Synthetic replay · zero provider contacts\n\n" + markdown(report)
            )
            assert report["stop"] is None, report["stop"]
            assert list(transports) == packet["schedule"]
            assert set(report["outcomes"]) == set(packet["schedule"])
            contacts = 20 if args.pair_successor else 24 if historical_probes is not None else 28
            assert report["accounting"]["new_scope"]["messages"] == contacts
            assert report["accounting"]["new_scope"]["counts"] == contacts
            if historical_probes is not None:
                assert report["probe_bindings"] == {}
                assert (
                    report["historical_probe_evidence"]["bindings"] == historical_probes["bindings"]
                )
                assert report["denominators"]["probes_run_in_scope"] == 0
            with store.pool.connection() as conn:
                for key, handler in transports.items():
                    adapter = conn.execute(
                        "SELECT data->'adapter' FROM workspace_generation_jobs WHERE id=%s",
                        (report["outcomes"][key]["job_id"],),
                    ).fetchone()[0]
                    assert_paired_contacts(
                        adapter, handler, 1 if compiled[key]["stage"] == "D" else 4
                    )
            if (
                args.evaluation_successor
                or args.checker_routing_successor
                or historical_probes is not None
            ):
                from decimal import Decimal

                from src.workspace.admission import AdmissionError
                from src.workspace.d5_continuation_authority import (
                    active,
                    validate_development_stop,
                    validate_placement_stop,
                )
                from src.workspace.qualification_budget import guard

                cap = (
                    70
                    if args.pair_successor
                    else 69
                    if historical_probes is not None
                    else 67
                    if args.checker_routing_successor
                    else 65
                )
                scope = template(packet)["scope_id"]
                owner = next(iter(compiled.values()))["owner"]
                with store.pool.connection() as conn:
                    validate_development_stop(conn)
                    if args.pair_successor:
                        validate_placement_stop(conn)
                    receipt, core = active(conn, packet["program_id"])
                    assert receipt["scope_id"] == scope
                    assert core["limits"]["new_jobs"] == cap
                    policy = conn.execute(
                        "SELECT data FROM workspace_budget_policies WHERE owner=%s", (owner,)
                    ).fetchone()[0]
                    try:
                        guard(conn, owner, policy, reserve_usd=Decimal("0.50"))
                    except AdmissionError as error:
                        assert str(error) == "program_job_cap_exceeded"
                    else:
                        raise AssertionError(f"programme job {cap + 1} was not refused")
                assert report["accounting"]["cumulative"]["funded_programme_jobs"] == cap
                print(f"PASS: job {cap} admitted under the sealed amendment; job {cap + 1} refused")
            again = asyncio.run(run(store, packet, offline=True, transport_factory=factory))
            assert again["outcomes"] == report["outcomes"]
            print(
                f"PASS: {len(transports)} jobs, {contacts} mock Messages, {contacts} exact paired mock counts, no redispatch"
            )
        finally:
            with store.pool.connection() as conn:
                raw = conn.execute(
                    "SELECT r.case_id,to_jsonb(j),to_jsonb(s) FROM workspace_d5_case_runs r "
                    "JOIN workspace_generation_jobs j ON j.id=r.job_id "
                    "JOIN workspace_spend_reservations s ON s.job_id=r.job_id "
                    "WHERE r.scope_id=%s ORDER BY r.case_id",
                    (binding["scope"],),
                ).fetchall()
            write(args.out / "RAW-MOCK-JOURNALS.json.gz", {"jobs": raw, "fixture_only": True})


if __name__ == "__main__":
    main()
