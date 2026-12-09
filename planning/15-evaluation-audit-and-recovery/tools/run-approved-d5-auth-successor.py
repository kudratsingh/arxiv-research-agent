"""Verify the isolated credential locally or launch an already approved sealed successor once."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from psycopg_pool import ConnectionPool

from src.workspace.admission import AdmissionError
from src.workspace.d5_benchmark import database, read
from src.workspace.d5_continuation_authority import (
    AUTHENTICATION_EXTENSION_ID,
    CHECKER_ROUTING_EXTENSION_ID,
    EVALUATION_EXTENSION_ID,
    PAIR_EXTENSION_ID,
    PLACEMENT_EXTENSION_ID,
    active,
)
from src.workspace.d5_continuation_packet import verify_packet
from src.workspace.d5_qualification_secret import qualification_environment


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


def verify_first_dispatch(pool: ConnectionPool, packet: dict, scope: str) -> None:
    proposal = packet["campaign_extension"]["proposal_digest"]
    with pool.connection() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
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
            or receipt["transport_mode"] != "provider"
            or receipt["authorization_kind"] != "owner"
            or core["extension_id"] not in {AUTHENTICATION_EXTENSION_ID, EVALUATION_EXTENSION_ID, CHECKER_ROUTING_EXTENSION_ID, PLACEMENT_EXTENSION_ID, PAIR_EXTENSION_ID}
            or row != ("active",)
            or conn.execute(
                "SELECT 1 FROM workspace_generation_jobs WHERE owner=ANY(%s)",
                (receipt["members"],),
            ).fetchone()
        ):
            raise AdmissionError("d5_successor_active_unused_scope_required")


def run(packet_path: Path, out: Path) -> int:
    packet = read(packet_path)
    verify_packet(packet)
    if packet["campaign_extension"]["core"]["extension_id"] not in {
        AUTHENTICATION_EXTENSION_ID,
        CHECKER_ROUTING_EXTENSION_ID,
        EVALUATION_EXTENSION_ID,
        PLACEMENT_EXTENSION_ID,
    }:
        raise AdmissionError("d5_authentication_successor_packet_required")
    if out.exists() or any(
        out.resolve().is_relative_to(Path(prefix))
        for prefix in ("/tmp", "/private/tmp", "/private/var/folders")
    ):
        raise AdmissionError("d5_new_permanent_run_directory_required")
    scope = "d5-" + packet["packet_digest"][:24]
    url = os.environ["D5_POSTGRES_URL"]
    with database(url) as pool, pool.connection() as lock:
        # Hold the session lock across the sealed CLI. The production admission
        # still independently validates authorization and each contact.
        if not lock.execute(
            "SELECT pg_try_advisory_lock(hashtextextended(%s,0))",
            ("d5-auth-successor-launch:" + scope,),
        ).fetchone()[0]:
            raise AdmissionError("d5_successor_runner_already_active")
        verify_first_dispatch(pool, packet, scope)
        env = qualification_environment()
        key = env["ANTHROPIC_API_KEY"]
        out.mkdir(mode=0o700)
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
    args = parser.parse_args()
    if args.verb == "check-credential":
        check_credential()
    elif args.packet is None or args.out is None:
        parser.error("run requires the approved packet and a new permanent output directory")
    else:
        raise SystemExit(run(args.packet, args.out))


if __name__ == "__main__":
    main()
