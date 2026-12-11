"""Verify the isolated credential locally or launch an already approved sealed successor once."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

from psycopg_pool import ConnectionPool

from src.workspace.admission import AdmissionError
from src.workspace.d5_benchmark import database, read, write
from src.workspace.d5_continuation_authority import (
    AUTHENTICATION_EXTENSION_ID,
    CHECKER_ROUTING_EXTENSION_ID,
    EVALUATION_EXTENSION_ID,
    PAIR_EXTENSIONS,
    PLACEMENT_EXTENSION_ID,
    RESEARCH_REMAINDER_EXTENSION_ID,
    active,
)
from src.workspace.d5_continuation_packet import verify_packet
from src.workspace.d5_qualification_secret import qualification_environment
from src.workspace.store import WorkspaceStore

SUCCESSOR_EXTENSIONS = frozenset({
    AUTHENTICATION_EXTENSION_ID,
    CHECKER_ROUTING_EXTENSION_ID,
    EVALUATION_EXTENSION_ID,
    PLACEMENT_EXTENSION_ID,
    *PAIR_EXTENSIONS,
})


def successor_extension(packet: dict) -> str:
    extension = packet["campaign_extension"]["core"]["extension_id"]
    if extension not in SUCCESSOR_EXTENSIONS:
        raise AdmissionError("d5_authentication_successor_packet_required")
    return extension


def fixture_database(url: str) -> ConnectionPool:
    parsed = urlsplit(url)
    if (
        os.environ.get("WORKSPACE_D5_OFFLINE") != "1"
        or os.environ.get("ANTHROPIC_API_KEY") != "local-preview-disabled"
        or parsed.hostname not in {"127.0.0.1", "localhost"}
        or parsed.port == 15488
        or parsed.path != "/workspace_d5_tests"
    ):
        raise AdmissionError("d5_successor_disposable_fixture_required")
    return ConnectionPool(url, min_size=1, max_size=3)


def check_credential() -> None:
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import os; v=os.environ.get('ANTHROPIC_API_KEY'); "
            "raise SystemExit(0 if v and v != 'local-preview-disabled' else 1)",
        ],
        env=qualification_environment(),
        capture_output=True,
        timeout=15,
        check=False,
    )
    if result.returncode or result.stdout or result.stderr:
        raise AdmissionError("d5_offline_credential_handoff_failed")
    print(
        "Private .env selected and replacement loaded into a child process; zero provider contacts."
    )


def verify_first_dispatch(
    pool: ConnectionPool, packet: dict, scope: str, *, offline_fixture: bool = False
) -> None:
    extension = successor_extension(packet)
    proposal = packet["campaign_extension"]["proposal_digest"]
    with pool.connection() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        fixture = bool(conn.execute("SELECT 1 FROM workspace_d5_fixture_marker").fetchone())
        if fixture != offline_fixture or (
            offline_fixture and not conn.execute("SELECT current_schema()").fetchone()[0].startswith("ws_test_campaign_")
        ):
            raise AdmissionError("d5_successor_disposable_fixture_required")
        found = active(conn, packet["program_id"], proposal)
        if not found:
            raise AdmissionError("d5_successor_external_approval_required")
        receipt, core = found
        row = conn.execute(
            "SELECT state FROM workspace_d5_scopes WHERE scope_id=%s AND packet_digest=%s",
            (scope, packet["packet_digest"]),
        ).fetchone()
        if (
            receipt["scope_id"] != scope
            or receipt["packet_digest"] != packet["packet_digest"]
            or receipt["transport_mode"] != ("mock" if offline_fixture else "provider")
            or receipt["authorization_kind"] != ("offline_fixture" if offline_fixture else "owner")
            or core["extension_id"] != extension
            or row != ("active",)
            or conn.execute(
                "SELECT 1 FROM workspace_generation_jobs WHERE owner=ANY(%s)",
                (receipt["members"],),
            ).fetchone()
        ):
            raise AdmissionError("d5_successor_active_unused_scope_required")


def verify_child_imports(environment: dict[str, str]) -> dict:
    """Use the exact campaign interpreter and environment without any network I/O."""
    try:
        result = subprocess.run(
            [sys.executable, "-c", '''
import json, sys
from importlib.metadata import version
from pathlib import Path

def offline(event, args):
    if event.startswith("socket.") or event in {"os.exec", "os.system", "subprocess.Popen"}:
        raise RuntimeError("d5_import_check_network_and_process_guard")

sys.addaudithook(offline)
from src.workspace.d5_campaign import main
from src.workspace.d5_comparison_transport import ComparisonCampaignTransport

module = Path(sys.modules[main.__module__].__file__).resolve()
if module != Path.cwd() / "src/workspace/d5_campaign.py":
    raise RuntimeError("d5_import_check_wrong_worktree")
lock = Path("requirements-lock.txt").read_text().splitlines()
names = ("anthropic", "jsonschema", "jsonschema-specifications", "referencing", "rpds-py")
pins = {name: version(name) for name in names}
if any(f"{name}=={pin}" not in lock for name, pin in pins.items()):
    raise RuntimeError("d5_import_check_unpinned_dependency")
print(json.dumps({"pins": pins, "interpreter": sys.executable, "network_blocked": True,
                  "jsonschema_module": sys.modules["jsonschema"].__file__}))
'''],
            env=environment,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if result.returncode != 0 or result.stderr:
            raise AdmissionError("d5_exact_child_import_check_failed")
        pins = json.loads(result.stdout)
        if pins.get("interpreter") != sys.executable or pins.get("network_blocked") is not True:
            raise AdmissionError("d5_exact_child_import_receipt_mismatch")
    except (OSError, subprocess.TimeoutExpired, ValueError):
        raise AdmissionError("d5_exact_child_import_check_failed") from None
    return pins


def run(packet_path: Path, out: Path, *, offline_fixture: bool = False) -> int:
    packet = read(packet_path)
    verify_packet(packet)
    extension = successor_extension(packet)
    if out.exists() or (
        not offline_fixture and any(
            out.resolve().is_relative_to(Path(prefix))
            for prefix in ("/tmp", "/private/tmp", "/private/var/folders")
        )
    ):
        raise AdmissionError("d5_new_permanent_run_directory_required")
    scope = "d5-" + packet["packet_digest"][:24]
    url = os.environ["D5_POSTGRES_URL"]
    connect = fixture_database if offline_fixture else database
    with connect(url) as pool, pool.connection() as lock:
        # Hold the session lock across the sealed CLI. The production admission
        # still independently validates authorization and each contact.
        if not lock.execute(
            "SELECT pg_try_advisory_lock(hashtextextended(%s,0))",
            ("d5-auth-successor-launch:" + scope,),
        ).fetchone()[0]:
            raise AdmissionError("d5_successor_runner_already_active")
        verify_first_dispatch(pool, packet, scope, offline_fixture=offline_fixture)
        if offline_fixture:
            imports = verify_child_imports(dict(os.environ)) if extension == RESEARCH_REMAINDER_EXTENSION_ID else None
            from src.workspace.d5_campaign import run as campaign_run
            from src.workspace.d5_comparison_transport import ComparisonCampaignTransport

            report = asyncio.run(campaign_run(
                WorkspaceStore(pool), packet, offline=True,
                transport_factory=lambda case: ComparisonCampaignTransport(case, repair_all=True),
            ))
            out.mkdir(mode=0o700)
            write(out / "results.json", report)
            if imports is not None:
                write(out / "CHILD-IMPORT-PREFLIGHT.json", imports)
            return int(report["stop"] is not None)
        env = qualification_environment()
        imports = verify_child_imports(env) if extension == RESEARCH_REMAINDER_EXTENSION_ID else None
        key = env["ANTHROPIC_API_KEY"]
        out.mkdir(mode=0o700)
        if imports is not None:
            write(out / "CHILD-IMPORT-PREFLIGHT.json", imports)
        with (
            subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "src.workspace.d5_campaign",
                    "run",
                    "--packet",
                    str(packet_path),
                    "--out",
                    str(out),
                ],
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="backslashreplace",
            ) as process,
            (out / "RUN-CONSOLE.log").open("x") as log,
        ):
            assert process.stdout is not None
            for line in process.stdout:
                safe = line.replace(key, "[credential redacted]").replace(
                    url, "[connection redacted]"
                )
                log.write(safe)
                log.flush()
                print(safe, end="", flush=True)
            return process.wait()


def main() -> None:
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("verb", choices=("check-credential", "run"))
    parser.add_argument("--packet", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--offline-fixture", action="store_true", help="Use only registered mock authority and disposable storage.")
    args = parser.parse_args()
    if args.verb == "check-credential":
        if args.offline_fixture:
            parser.error("--offline-fixture applies only to run")
        check_credential()
    elif args.packet is None or args.out is None:
        parser.error("run requires the approved packet and a new permanent output directory")
    else:
        raise SystemExit(run(args.packet, args.out, offline_fixture=args.offline_fixture))


if __name__ == "__main__":
    main()
