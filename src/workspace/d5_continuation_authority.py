"""Append-only, unapproved v20 continuation on the unchanged programme envelope.

Historical grants are audited as immutable ancestors, never renewed. Only the
operator with an exact externally approved packet may insert a new scope receipt.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from typing import Any

from psycopg.types.json import Jsonb

from src.workspace.admission import AdmissionError, _digest
from src.workspace.d5_continuation_policy import (
    LAUNCH_RECOVERY_EXTENSION_ID,
    PAIR_EXTENSION_ID,
    PAIR_EXTENSIONS,
    PERIOD_LIMITS,
    PLACEMENT_EXTENSION_ID,
    PROGRAM_LIMITS,
    PROGRAMME_EXPIRY,
    RESEARCH_ONLY_EXTENSION_ID,
    RESEARCH_REMAINDER_EXTENSION_ID,
    REUSED_DEVELOPMENT_EXTENSIONS,
    REVISION,
    selected_limits,
    selected_policy,
    selected_stages,
)
from src.workspace.qualification_budget import census

PROGRAM_ID = "research-evaluation-20261105-v1"
EXTENSION_ID = PROGRAM_ID + "-behavior-v20"
WINDOW_EXTENSION_ID = EXTENSION_ID + "-window-v1"
AUTHENTICATION_EXTENSION_ID = EXTENSION_ID + "-401-successor-v1"
EVALUATION_EXTENSION_ID = EXTENSION_ID + "-post-development-v1"
CHECKER_ROUTING_EXTENSION_ID = EXTENSION_ID + "-checker-routing-v1"
EXTENSION_IDS = (
    EXTENSION_ID,
    WINDOW_EXTENSION_ID,
    AUTHENTICATION_EXTENSION_ID,
    EVALUATION_EXTENSION_ID,
    CHECKER_ROUTING_EXTENSION_ID,
    PLACEMENT_EXTENSION_ID,
    PAIR_EXTENSION_ID,
    LAUNCH_RECOVERY_EXTENSION_ID,
    RESEARCH_ONLY_EXTENSION_ID,
    RESEARCH_REMAINDER_EXTENSION_ID,
)
RESEARCH_SNAPSHOT = "8e18138b560bf782b4fc06aa065b8630e0c42d88c70fd9c05294f1fdf87014da"
RESEARCH_MEMBERS = "abe0a00578e245d0b6f8a8c7b194c5adfa6c6276ed9d81562dba4fc085f06387"
RESEARCH_HISTORY = "d1a1f01f8b0ebbf949efc0139868b3383f38c23e83cd0c65d4fb67e8ea523f24"
REMAINDER_SNAPSHOT = "2d4a8bf4321a722b7b7752797d9331b242bef90e1ad0e78f2d5f35d40bed6b62"
REMAINDER_MEMBERS = "fe6bb6148558dd659c8896863abbea147d12305459aa3c2e2ab74d94d9ba1c4d"
REMAINDER_HISTORY = "4cf2568a3d06100ff851380bed51d7f88b480feb03e0b002c62bc0e06ea07eee"
STOPPED_RESEARCH_ONLY = {
    "scope_id": "d5-a3a6a19efa600b4fd308d751",
    "authorization_digest": "7b966e02ddf336ee16cd6819eee3f1f94f56945606fb8c86c15fd2603eecf63a",
    "authority_row": "e4e8c4bd88bf8eb125dd4414db190cbef1ebc306e6c74f26d070df1040a3a149",
    "scope_row": "1e987918a30f167ddb9dd8702a3fdb7efb69ebf1b08eaafacb0ad573ef65f32b",
    "case_job_reservation_rows": "ec1d9b7083ecbd4b22a5b029dd86c8f16b6abc69c95c3171ec28ca6b0bace000",
}
STOPPED_LAUNCH_RECOVERY = {
    "scope_id": "d5-e55aacd17a059b1623211cae",
    "authorization_digest": "93529eb1b0e5197d2a8441d0243cf72caea1976e2e70de48424728d3012ddfa5",
    "authority_row": "8bfdcac01613c1a279a90f09afcd5d9275d57c8d1bd9f2fbb2791332348a6311",
    "scope_row": "d72a35bb08175e0ae220f1bc97852e27f3e5ad35f857a4e9d26a7f1972293eae",
    "case_job_reservation_rows": "9eea92455fe6f331235c15a8df4e02bd5669f753aa5f29b0f4eaa30eeea43d0e",
}
BOUND_COMPARE: dict[str, Any] = {
    "scope_id": STOPPED_LAUNCH_RECOVERY["scope_id"],
    "packet_digest": "e55aacd17a059b1623211caed0213a81d38b81dc62c42c8affd8a9356692e317",
    "case_id": "continuation-v20-dev-compare",
    "contract_digest": "50117ab01341f10f4ef86f23e5a2b4fca85d3c49d5585a8f5fd9ca4f3beea4b3",
    "draft_request_digest": "4fde2c49ac32a3acb418d9df3f45b19986d1369c08a9112668268304a95bae61",
    "quality_accepted": False,
    "use": "development_contract_only",
}
PAIR_CLOSEOUT_DIGEST = "4844903bea3afc3943916f7a9ba1e6d139b8a48035d5c0e5a9bab6d0eef910ee"
LAUNCH_RECOVERY_SNAPSHOT = "7242fdef19021beed86cb980761d9776704efeb15bc176d7c8940b3ac87e7be8"
LAUNCH_RECOVERY_MEMBERS = "bea11b9918e7801b17cbd774c6a120838004d6835ec93041df2cd42ec4604edd"
UNUSED_PAIR_GRANT = {
    "scope_id": "d5-4227263def1c3ff5946eb678",
    "packet_digest": "4227263def1c3ff5946eb67825e5301dc9e46c9300a457f8186b78a62d928eab",
    "authorization_digest": "dfc82d3995445a17a72d793c64f08831f6f3f73deef4792fee1a39351bee3699",
    "proposal_digest": "4a2f0bcbb8d00040fde43a184798eb69e1a44e938e90f06f64faa9486385ca36",
    "authority_row": "7b2d5cade492d1774780281c36dd2e35e4cf317ea103e83174d50e5e95b89cf8",
    "scope_row": "1fad65d21b743680cee00af4c97583b44eb8adf8fe091c6009907c2e9b147a04",
}
LAUNCHER_PATH = Path(__file__).resolve().parents[2] / (
    "planning/15-evaluation-audit-and-recovery/tools/run-approved-d5-auth-successor.py"
)
PAIR_SNAPSHOT = "f8ac716102a2514b74311a5a0e563ed6cf67778edb7426319d306fc4c206d416"
PAIR_MEMBERS = "a74759dd2c09a9629cba6a3cff81518552ad8cf602df04b0e4cdc32515f80106"
PAIR_HISTORY = "10b3f763f2d2c67d9f90107e8fe1f02e97e32d1a2f976eaee9ca7b6f12dcb3fa"
STOPPED_PLACEMENT_PACKET = "fb92e3c0e97445e5588513a83fb99e6b8a7eaf073d842551de2543ea91e17fdf"
STOPPED_PLACEMENT = {
    "scope_id": "d5-fb92e3c0e97445e5588513a8",
    "authorization_digest": "c5b4fb900f6f0f2e6c711220b6a9ec35c6f66aa9ef8f12edb7f9704f27c52c00",
    "authority_row": "f513cd09a128e514eb141869606e0a81432766499c9012ffbe72643c09f3dae9",
    "scope_row": "6b87eff0a2eeadf893bc875aa09f9765fa7d2556f36c3a9e7b2d81dfa8a9df45",
    "case_job_reservation_rows": "942516b0969b866a6379aeb467142aec396edbb9ed7f88c923bda7ca3b43259e",
}
BOUND_LEARN: dict[str, Any] = {
    "scope_id": STOPPED_PLACEMENT["scope_id"],
    "packet_digest": STOPPED_PLACEMENT_PACKET,
    "case_id": "continuation-v20-dev-learn",
    "contract_digest": "2348bff4098d20f10c79f492a054b0340d8894b45e3adc7500ac87f81a63e811",
    "draft_request_digest": "5d9a3dd2b3584e017f8dccb8ff0042a45bf05dde01032727243334cdaa862391",
    "quality_accepted": False,
    "use": "development_contract_only",
}
PLACEMENT_SNAPSHOT = "dde853df308247f8adc7ec689a308bb6b15ba86d9d45f9a010fab89296fb7d2d"
PLACEMENT_MEMBERS = "dd1d7e16417785134a120d04111ca0b8336b86f25d2610b174c33909d5eeb358"
PLACEMENT_HISTORY = "6e48068b89c197834c609ca9edfd320e92bf576a1ab41d6125f2e23fef777d3b"
STOPPED_CHECKER_FIRST_PACKET = "f2395a6e37898a0635512670ee78f0958c85f21734ff9ffae9a3667a01cf91c7"
STOPPED_CHECKER_FIRST = {
    "scope_id": "d5-f2395a6e37898a0635512670",
    "authorization_digest": "352635cca66e4667fff7ade5b7223c0a7918eb27b292dd6d158851ab04e81189",
    "authority_row": "2d9375ab9b15bbfcc8c4290f50d3dbf88e50ca4df784d7926e23f851b9534a70",
    "scope_row": "e158338d7118b031ccda07666ee0bdf3c31fa8f57149bd919294a957154541ea",
    "case_job_reservation_rows": "20264bcf0ec96b93192e619cc4920a6d8aede0ee5bd0a341ea6094b06db2f51c",
}
CHECKER_ROUTING_SNAPSHOT = "174e8c22e5941596d0f9516edd3b1ac49747a95e5c3dfc3cd1d44a69b3ba5d79"
CHECKER_ROUTING_MEMBERS = "1bc0b8247c95a57370d39240c336e78e1abe1c4072674b583084f50a82a9e728"
CHECKER_ROUTING_HISTORY = "b0b5a870c94ace2b1c524330668dccf782a8943a9cbe090d69854953e93618f8"
STOPPED_GUIDED = {
    "scope_id": "d5-8da44481028b77abe528118a",
    "authorization_digest": "0054755632300811270ea789f43db04ee861c59bbec3c3ab89947991c24a1ca0",
    "authority_row": "35cd2ddb4624494184a81fa945918bcc93e07aea7819f125bb4985f4d07a37f9",
    "scope_row": "6852d264b7cf62a79f2345e079a16efbb3b069f5de58eee5f80e26d004b25be3",
    "case_job_reservation_rows": "89d47529229a8aafb3bf409819669b4f404a82b2ee4f894c7b24a752731c3abb",
}
EVALUATION_SNAPSHOT = "dbcca44051c946cf31eccb9e03c611ca9fd427aaf15a48dfc6b590f0db5927f9"
EVALUATION_MEMBERS = "c6bcd6f30ef176b77ca596756827da46bfa195456512c8b701bafa2bf19d15bf"
EVALUATION_HISTORY = "54f3aa4062298f341f29bd864899fc332b2b7c926629d69b56ed3f20296b38c3"
STOPPED_DEVELOPMENT = {
    "scope_id": "d5-b0691459a4501307d9f65745",
    "authorization_digest": "1820966d27db12715fa09e196fe166e720b94363a032be1531c67b88e9b5ec8c",
    "authority_row": "3a8c7eb5e98b1893ce85ac3fe18ce85984315d47b96a7965242df45f9e8ac00a",
    "scope_row": "f65e85c6fe0fa33713fbcfd031d9ff041e6e1b01dd3d66c994b7da90c43c9345",
    "case_job_reservation_rows": "c34616718534e9371cc212151017bd63d6495f1a5acf54fd0412c582c158d07a",
}
AUTHENTICATION_PROGRAMME_EXPIRY = "2026-12-13T06:35:20+00:00"
AUTHENTICATION_SNAPSHOT = "bfb4ab2d672d8abe061e2165c51be2304c3a781fbc6ab31d15aa125daafe38c7"
AUTHENTICATION_MEMBERS = "4effa10cdbe5871168f44153dd815e7c3a65bf874ec4ef9dbb2c8821ef9bd0f0"
AUTHENTICATION_HISTORY = "509d8334cc0202065968301dcfad14b32ae1e5896e4c513ce0a178e730f1988c"
STOPPED_AUTHENTICATION = {
    "scope_id": "d5-bed7cf3d595d6839ff0c6679",
    "authorization_digest": "ab068a5d51247402fac8e28b436e5cbc56fcfb897b9afd7708d451dfc808a712",
    "authority_row": "da9bdde89756c435d4eb1015abc97a744b541afa8f56bf35f320deb432f25106",
    "scope_row": "cc89c90039e5c05c44d221f8196fcdce1726d8b57c8d8144b91964e6ae676d9a",
    "job_row": "353f84b5f9bc258c6abcc93912c96e62daffe0d2aa7ead1afd59a4d65b79f60b",
    "case_row": "359de8571b7789d797cab5c75e6618c133523150a00e2a6df06e98636c15dae5",
    "reservation_row": "b0167745cc731c8c48606eba623dc7402af1627a9544677088589f96f601a998",
}
WINDOW_SECONDS = 7 * 24 * 60 * 60
CAMPAIGN_SECONDS = 24 * 60 * 60
AUTHORITY_REVISION = "programme-behavior-continuation-v20"
SNAPSHOT_DIGEST = "c6469eb57e44aec05237225198e0da266df15e3e187ce6cc4e8292d0535a776e"
PARENT_SCOPE = "d5-00cc2c78e66fcc58c16a5afc"
PARENT_ROW = "f521d303ec1237c675a6258dcde0eb806963b95b3e49ee053d07a31b5ad0ebff"
PARENT_SCOPE_ROW = "1d9317ff9d151c798dcf826bc37f5f384b24e46446a7b2bd9d6851d26fe48936"
HISTORY_DIGEST = "6d9d84152c62f465b86dd3c239583563e22db5c7d12a9aadef755225035ffe34"
MEMBERS_DIGEST = "d082b73cc6a0f55c47cf55bd9b3d87ac643cbe633e320dad80a585814b06ac3e"
HOLDS_DIGEST = "a0b28c5adb2a224a499af5a69d984b8a8bd2bbd057d51c2a4b729c4851f799bd"


def window_fields(extension_id: str) -> dict[str, Any]:
    policy: dict[str, Any] = {
        "campaign_max_seconds_from_approval": CAMPAIGN_SECONDS,
        "programme_renewal": extension_id == WINDOW_EXTENSION_ID,
    }
    if extension_id == WINDOW_EXTENSION_ID:
        policy.update(
            programme_window_seconds_from_approval=WINDOW_SECONDS,
            predecessor_expiry=PROGRAMME_EXPIRY,
        )
    elif extension_id in {
        EVALUATION_EXTENSION_ID,
        CHECKER_ROUTING_EXTENSION_ID,
        PLACEMENT_EXTENSION_ID,
        *PAIR_EXTENSIONS,
    }:
        return {
            "extension_id": extension_id,
            "programme_expiry": AUTHENTICATION_PROGRAMME_EXPIRY,
            "expiry_policy": policy,
            "stopped_development": dict(STOPPED_DEVELOPMENT),
            "stopped_authentication": dict(STOPPED_AUTHENTICATION),
            **(
                {"stopped_guided": dict(STOPPED_GUIDED)}
                if extension_id in {CHECKER_ROUTING_EXTENSION_ID, PLACEMENT_EXTENSION_ID, *PAIR_EXTENSIONS}
                else {}
            ),
            **(
                {"stopped_checker_first": dict(STOPPED_CHECKER_FIRST)}
                if extension_id in {PLACEMENT_EXTENSION_ID, *PAIR_EXTENSIONS}
                else {}
            ),
            **(
                {"stopped_placement": dict(STOPPED_PLACEMENT), "learn_recheck_reuse": dict(BOUND_LEARN)}
                if extension_id in PAIR_EXTENSIONS
                else {}
            ),
            **(
                {
                    "superseded_unused_grant": dict(UNUSED_PAIR_GRANT),
                    "launcher_sha256": sha256(LAUNCHER_PATH.read_bytes()).hexdigest(),
                }
                if extension_id in {LAUNCH_RECOVERY_EXTENSION_ID, *REUSED_DEVELOPMENT_EXTENSIONS}
                else {}
            ),
            **(
                {
                    "stopped_launcher_recovery": dict(STOPPED_LAUNCH_RECOVERY),
                    "compare_recheck_reuse": dict(BOUND_COMPARE),
                    "prior_pair_closeout_digest": PAIR_CLOSEOUT_DIGEST,
                }
                if extension_id in REUSED_DEVELOPMENT_EXTENSIONS
                else {}
            ),
            **(
                {"stopped_retrieval": dict(STOPPED_RESEARCH_ONLY)}
                if extension_id == RESEARCH_REMAINDER_EXTENSION_ID else {}
            ),
        }
    elif extension_id == AUTHENTICATION_EXTENSION_ID:
        return {
            "extension_id": extension_id,
            "programme_expiry": AUTHENTICATION_PROGRAMME_EXPIRY,
            "expiry_policy": policy,
            "stopped_authentication": dict(STOPPED_AUTHENTICATION),
        }
    elif extension_id != EXTENSION_ID:
        raise AdmissionError("continuation_proposal_policy_or_digest_drift")
    return {
        "extension_id": extension_id,
        "programme_expiry": None if extension_id == WINDOW_EXTENSION_ID else PROGRAMME_EXPIRY,
        "expiry_policy": policy,
    }


def capacity_fields(extension_id: str) -> dict[str, Any]:
    if extension_id in {LAUNCH_RECOVERY_EXTENSION_ID, *REUSED_DEVELOPMENT_EXTENSIONS}:
        return {"limits": {**PROGRAM_LIMITS, "new_jobs": 70}, "capacity_change": False}
    if extension_id == PAIR_EXTENSION_ID:
        return {
            "limits": {**PROGRAM_LIMITS, "new_jobs": 70},
            "capacity_change": True,
            "job_cap_amendment": {"predecessor": 69, "successor": 70},
        }
    if extension_id == PLACEMENT_EXTENSION_ID:
        return {
            "limits": {**PROGRAM_LIMITS, "new_jobs": 69},
            "capacity_change": True,
            "job_cap_amendment": {"predecessor": 67, "successor": 69},
        }
    if extension_id == CHECKER_ROUTING_EXTENSION_ID:
        return {
            "limits": {**PROGRAM_LIMITS, "new_jobs": 67},
            "capacity_change": True,
            "job_cap_amendment": {"predecessor": 65, "successor": 67},
        }
    if extension_id == EVALUATION_EXTENSION_ID:
        return {
            "limits": {**PROGRAM_LIMITS, "new_jobs": 65},
            "capacity_change": True,
            "job_cap_amendment": {"predecessor": 64, "successor": 65},
        }
    return {"limits": PROGRAM_LIMITS, "capacity_change": False}


def extension_for(
    *,
    new_window: bool,
    authentication_successor: bool,
    evaluation_successor: bool,
    checker_routing_successor: bool = False,
    placement_successor: bool = False,
    pair_successor: bool = False,
    launch_recovery: bool = False,
    research_only: bool = False,
    research_remainder: bool = False,
) -> str:
    selected = [
        extension
        for enabled, extension in (
            (new_window, WINDOW_EXTENSION_ID),
            (authentication_successor, AUTHENTICATION_EXTENSION_ID),
            (evaluation_successor, EVALUATION_EXTENSION_ID),
            (checker_routing_successor, CHECKER_ROUTING_EXTENSION_ID),
            (placement_successor, PLACEMENT_EXTENSION_ID),
            (pair_successor, PAIR_EXTENSION_ID),
            (launch_recovery, LAUNCH_RECOVERY_EXTENSION_ID),
            (research_only, RESEARCH_ONLY_EXTENSION_ID),
            (research_remainder, RESEARCH_REMAINDER_EXTENSION_ID),
        )
        if enabled
    ]
    if len(selected) > 1:
        raise AdmissionError("continuation_conflicting_window")
    return selected[0] if selected else EXTENSION_ID


def baseline_bindings(extension_id: str) -> tuple[str, str, str]:
    if extension_id == RESEARCH_REMAINDER_EXTENSION_ID:
        return REMAINDER_SNAPSHOT, REMAINDER_MEMBERS, REMAINDER_HISTORY
    if extension_id == RESEARCH_ONLY_EXTENSION_ID:
        return RESEARCH_SNAPSHOT, RESEARCH_MEMBERS, RESEARCH_HISTORY
    if extension_id == LAUNCH_RECOVERY_EXTENSION_ID:
        return LAUNCH_RECOVERY_SNAPSHOT, LAUNCH_RECOVERY_MEMBERS, PAIR_HISTORY
    if extension_id == PAIR_EXTENSION_ID:
        return PAIR_SNAPSHOT, PAIR_MEMBERS, PAIR_HISTORY
    if extension_id == PLACEMENT_EXTENSION_ID:
        return PLACEMENT_SNAPSHOT, PLACEMENT_MEMBERS, PLACEMENT_HISTORY
    if extension_id == CHECKER_ROUTING_EXTENSION_ID:
        return CHECKER_ROUTING_SNAPSHOT, CHECKER_ROUTING_MEMBERS, CHECKER_ROUTING_HISTORY
    if extension_id == EVALUATION_EXTENSION_ID:
        return EVALUATION_SNAPSHOT, EVALUATION_MEMBERS, EVALUATION_HISTORY
    if extension_id == AUTHENTICATION_EXTENSION_ID:
        return AUTHENTICATION_SNAPSHOT, AUTHENTICATION_MEMBERS, AUTHENTICATION_HISTORY
    return SNAPSHOT_DIGEST, MEMBERS_DIGEST, HISTORY_DIGEST


def validate_authentication_stop(conn: Any) -> None:
    """Bind the exact stopped scope and its single fully received count rejection."""
    binding = STOPPED_AUTHENTICATION
    rows = conn.execute(
        "SELECT to_jsonb(a),to_jsonb(s),to_jsonb(j),to_jsonb(c),"
        "to_jsonb(r)||jsonb_build_object('amount',r.amount::text,'workflow',r.workflow::text,"
        "'judge',r.judge::text,'unknown',r.unknown::text) "
        "FROM workspace_d5_keyed_continuations a JOIN workspace_d5_scopes s USING (scope_id) "
        "JOIN workspace_d5_case_runs c USING (scope_id) "
        "JOIN workspace_generation_jobs j ON j.id=c.job_id "
        "JOIN workspace_spend_reservations r ON r.job_id=j.id "
        "WHERE a.extension_id=%s AND a.scope_id=%s AND s.state='stopped' "
        "AND a.authorization_digest=%s AND NOT EXISTS "
        "(SELECT 1 FROM workspace_d5_keyed_continuation_revocations v "
        "WHERE v.extension_id=a.extension_id)",
        (WINDOW_EXTENSION_ID, binding["scope_id"], binding["authorization_digest"]),
    ).fetchall()
    keys = ("authority_row", "scope_row", "job_row", "case_row", "reservation_row")
    if len(rows) != 1 or tuple(map(_digest, rows[0])) != tuple(binding[k] for k in keys):
        raise AdmissionError("continuation_stopped_authentication_receipt_drift")


def validate_development_stop(conn: Any) -> None:
    _validate_stopped_run(
        conn,
        STOPPED_DEVELOPMENT,
        AUTHENTICATION_EXTENSION_ID,
        "continuation_stopped_development_receipt_drift",
    )


def validate_guided_stop(conn: Any) -> None:
    _validate_stopped_run(
        conn,
        STOPPED_GUIDED,
        EVALUATION_EXTENSION_ID,
        "continuation_stopped_guided_receipt_drift",
    )


def validate_checker_first_stop(conn: Any) -> None:
    _validate_stopped_run(
        conn,
        STOPPED_CHECKER_FIRST,
        CHECKER_ROUTING_EXTENSION_ID,
        "continuation_stopped_checker_first_receipt_drift",
        jobs=6,
    )


def validate_placement_stop(conn: Any) -> None:
    _validate_stopped_run(
        conn,
        STOPPED_PLACEMENT,
        PLACEMENT_EXTENSION_ID,
        "continuation_stopped_placement_receipt_drift",
    )


def validate_unused_pair(conn: Any, *, revocation_required: bool = False) -> None:
    """Prove the exact superseded grant has no activity and retain its 70-job ceiling."""
    b = UNUSED_PAIR_GRANT
    row = conn.execute(
        "SELECT to_jsonb(a),to_jsonb(s) FROM workspace_d5_keyed_continuations a "
        "JOIN workspace_d5_scopes s USING(scope_id) WHERE a.extension_id=%s AND a.scope_id=%s",
        (PAIR_EXTENSION_ID, b["scope_id"]),
    ).fetchone()
    if (
        not row
        or _digest(row[0]) != b["authority_row"]
        or _digest(row[1]) != b["scope_row"]
        or row[0]["record"]["programme_limits"] != {**PROGRAM_LIMITS, "new_jobs": 70}
        or conn.execute(
            "SELECT 1 FROM workspace_generation_jobs WHERE owner=ANY(%s)",
            (row[0]["record"]["members"],),
        ).fetchone()
        or conn.execute(
            "SELECT 1 FROM workspace_d5_case_runs WHERE scope_id=%s UNION ALL "
            "SELECT 1 FROM workspace_d5_campaign_outcomes WHERE scope_id=%s",
            (b["scope_id"], b["scope_id"]),
        ).fetchone()
    ):
        raise AdmissionError("continuation_unused_pair_grant_drift")
    revocation = conn.execute(
        "SELECT record FROM workspace_d5_keyed_continuation_revocations WHERE extension_id=%s",
        (PAIR_EXTENSION_ID,),
    ).fetchone()
    if not revocation:
        if revocation_required:
            raise AdmissionError("continuation_prior_unused_pair_revocation_required")
        return
    if any(revocation[0].get(key) != b[key] for key in (
        "scope_id", "packet_digest", "authorization_digest", "proposal_digest",
    )) or not revocation[0].get("revoked_by"):
        raise AdmissionError("continuation_unused_pair_revocation_drift")


def validate_stopped_launcher_recovery(conn: Any) -> None:
    _validate_stopped_run(
        conn, STOPPED_LAUNCH_RECOVERY, LAUNCH_RECOVERY_EXTENSION_ID,
        "continuation_stopped_launcher_recovery_drift",
    )
    validate_unused_pair(conn, revocation_required=True)
    revoked, = conn.execute(
        "SELECT record FROM workspace_d5_keyed_continuation_revocations WHERE extension_id=%s",
        (PAIR_EXTENSION_ID,),
    ).fetchone()
    if _digest(revoked) != PAIR_CLOSEOUT_DIGEST:
        raise AdmissionError("continuation_prior_pair_closeout_digest_drift")


def validate_stopped_retrieval(conn: Any) -> None:
    _validate_stopped_run(
        conn, STOPPED_RESEARCH_ONLY, RESEARCH_ONLY_EXTENSION_ID,
        "continuation_stopped_retrieval_receipt_drift", jobs=1,
    )


def bound_compare_contract(conn: Any, authorization: dict[str, Any]) -> dict[str, Any]:
    if (
        authorization.get("approved") is not True
        or authorization.get("compare_recheck_reuse_approved") is not True
        or authorization.get("campaign_extension", {}).get("core", {}).get("compare_recheck_reuse")
        != BOUND_COMPARE
    ):
        raise AdmissionError("continuation_explicit_compare_recheck_approval_required")
    validate_stopped_launcher_recovery(conn)
    return _bound_negative_contract(conn, BOUND_COMPARE)


def bound_learn_contract(conn: Any, authorization: dict[str, Any]) -> dict[str, Any]:
    """Only this settled historical negative can supply the Learn contract gate."""
    if (
        authorization.get("approved") is not True
        or authorization.get("learn_recheck_reuse_approved") is not True
        or authorization.get("campaign_extension", {}).get("core", {}).get("learn_recheck_reuse")
        != BOUND_LEARN
    ):
        raise AdmissionError("continuation_explicit_learn_recheck_approval_required")
    validate_placement_stop(conn)
    return _bound_negative_contract(conn, BOUND_LEARN)


def _bound_negative_contract(conn: Any, binding: dict[str, Any]) -> dict[str, Any]:
    from src.workspace.d5_campaign_v19_policy import development_contract
    from src.workspace.d5_case_isolation import NEGATIVE_VERDICT, require_classified_outcomes

    scope, case = binding["scope_id"], binding["case_id"]
    entry, outcome = conn.execute(
        "SELECT s.data->'cases'->%s,o.record FROM workspace_d5_scopes s "
        "JOIN workspace_d5_campaign_outcomes o USING(scope_id) "
        "WHERE s.scope_id=%s AND o.case_id=%s",
        (case, scope, case),
    ).fetchone() or (None, None)
    if (
        not entry
        or not outcome
        or outcome.get("content_rejection", {}).get("classification") != NEGATIVE_VERDICT
        or outcome.get("state") != "failed"
    ):
        raise AdmissionError("continuation_historical_negative_receipt_required")
    require_classified_outcomes(conn, scope, {case: entry})
    contract = development_contract(conn, scope, case)
    if _digest(contract) != binding["contract_digest"]:
        raise AdmissionError("continuation_historical_development_contract_drift")
    return contract


def _validate_stopped_run(
    conn: Any, binding: dict[str, str], parent: str, error: str, *, jobs: int = 2
) -> None:
    row = conn.execute(
        "SELECT to_jsonb(a),to_jsonb(s) FROM workspace_d5_keyed_continuations a "
        "JOIN workspace_d5_scopes s USING (scope_id) "
        "WHERE a.extension_id=%s AND a.scope_id=%s AND s.state='stopped' "
        "AND a.authorization_digest=%s AND NOT EXISTS "
        "(SELECT 1 FROM workspace_d5_keyed_continuation_revocations v "
        "WHERE v.extension_id=a.extension_id)",
        (parent, binding["scope_id"], binding["authorization_digest"]),
    ).fetchone()
    rows = conn.execute(
        "SELECT c.case_id,to_jsonb(j),to_jsonb(r)||jsonb_build_object("
        "'amount',r.amount::text,'workflow',r.workflow::text,'judge',r.judge::text,'unknown',r.unknown::text),"
        "to_jsonb(c) FROM workspace_d5_case_runs c "
        "JOIN workspace_generation_jobs j ON c.job_id=j.id "
        "JOIN workspace_spend_reservations r ON j.id=r.job_id "
        "WHERE c.scope_id=%s ORDER BY c.case_id",
        (binding["scope_id"],),
    ).fetchall()
    if (
        not row
        or _digest(row[0]) != binding["authority_row"]
        or _digest(row[1]) != binding["scope_row"]
        or len(rows) != jobs
        or _digest(rows) != binding["case_job_reservation_rows"]
    ):
        raise AdmissionError(error)


def proposal(
    conn: Any,
    program_id: str,
    plan_digest: str,
    snapshot: dict[str, Any],
    *,
    new_window: bool = False,
    authentication_successor: bool = False,
    evaluation_successor: bool = False,
    checker_routing_successor: bool = False,
    placement_successor: bool = False,
    pair_successor: bool = False,
    launch_recovery: bool = False,
    research_only: bool = False,
    research_remainder: bool = False,
) -> dict[str, Any]:
    extension_id = extension_for(
        new_window=new_window,
        authentication_successor=authentication_successor,
        evaluation_successor=evaluation_successor,
        checker_routing_successor=checker_routing_successor,
        placement_successor=placement_successor,
        pair_successor=pair_successor,
        launch_recovery=launch_recovery,
        research_only=research_only,
        research_remainder=research_remainder,
    )
    snapshot_digest, _, _ = baseline_bindings(extension_id)
    if program_id != PROGRAM_ID or _digest(snapshot) != snapshot_digest:
        raise AdmissionError(
            "continuation_exact_post_retrieval_snapshot_required"
            if research_remainder
            else "continuation_exact_post_memory_snapshot_required"
            if research_only
            else "continuation_exact_unused_launcher_snapshot_required"
            if launch_recovery
            else "continuation_exact_65_132_158_snapshot_required"
            if pair_successor
            else "continuation_exact_63_125_151_snapshot_required"
            if placement_successor
            else "continuation_exact_57_114_140_snapshot_required"
            if checker_routing_successor
            else "continuation_exact_55_106_132_snapshot_required"
            if evaluation_successor
            else "continuation_exact_53_101_127_snapshot_required"
            if authentication_successor
            else "continuation_exact_52_101_126_snapshot_required"
        )
    parent = next(
        (r for r in snapshot["recorded_keyed_continuations"] if r["scope_id"] == PARENT_SCOPE), None
    )
    if not parent or _digest(parent) != PARENT_ROW:
        raise AdmissionError("continuation_exact_stopped_v19_parent_required")
    core = {
        "revision": AUTHORITY_REVISION,
        **window_fields(extension_id),
        "program_id": program_id,
        "parent_v19": {
            "extension_id": parent["extension_id"],
            "authorization_digest": parent["authorization_digest"],
            "row_digest": PARENT_ROW,
            "scope_id": PARENT_SCOPE,
            "scope_row_digest": PARENT_SCOPE_ROW,
        },
        "capacity_ancestor": {
            "extension_id": snapshot["programme"]["extension_id"],
            "authorization_digest": snapshot["programme"]["authorization_digest"],
            "row_digest": _digest(snapshot["programme"]),
        },
        "snapshot_digest": snapshot_digest,
        "basis_members": snapshot["members"],
        "basis": snapshot["history"],
        "retained_exceptions": snapshot["retained_liabilities"],
        **capacity_fields(extension_id),
        "period_limits": PERIOD_LIMITS,
        "campaign_limits": selected_limits(extension_id),
        "plan_digest": plan_digest,
        "budget_change": False,
    }
    value = {"core": core, "proposal_digest": _digest(core), "approved": False}
    validate_proposal(conn, value, fresh=True)
    return value


def validate_proposal(conn: Any, value: dict[str, Any], *, fresh: bool) -> dict[str, Any]:
    """Audit the frozen ancestry and baseline before checking registered activity."""
    core = value.get("core", {})
    extension_id = core.get("extension_id")
    snapshot_digest, members_digest, history_digest = baseline_bindings(extension_id)
    if (
        value.get("approved") is not False
        or value.get("proposal_digest") != _digest(core)
        or core.get("revision") != AUTHORITY_REVISION
        or any(core.get(k) != v for k, v in window_fields(extension_id).items())
        or core.get("program_id") != PROGRAM_ID
        or core.get("snapshot_digest") != snapshot_digest
        or any(core.get(k) != v for k, v in capacity_fields(extension_id).items())
        or core.get("period_limits") != PERIOD_LIMITS
        or core.get("campaign_limits") != selected_limits(extension_id)
        or core.get("budget_change") is not False
        or not isinstance(core.get("plan_digest"), str)
        or len(core["plan_digest"]) != 64
    ):
        raise AdmissionError("continuation_proposal_policy_or_digest_drift")
    row = conn.execute(
        "SELECT to_jsonb(t) FROM workspace_d5_keyed_continuations t WHERE scope_id=%s",
        (PARENT_SCOPE,),
    ).fetchone()
    scope = conn.execute(
        "SELECT to_jsonb(t) FROM workspace_d5_scopes t WHERE scope_id=%s", (PARENT_SCOPE,)
    ).fetchone()
    if (
        not row
        or _digest(row[0]) != PARENT_ROW
        or not scope
        or _digest(scope[0]) != PARENT_SCOPE_ROW
        or scope[0]["state"] != "stopped"
    ):
        raise AdmissionError("continuation_stopped_v19_receipt_drift")
    parent = row[0]
    if (
        _digest(parent["record"]) != parent["authorization_digest"]
        or core.get("parent_v19")
        != {
            "extension_id": parent["extension_id"],
            "authorization_digest": parent["authorization_digest"],
            "row_digest": PARENT_ROW,
            "scope_id": PARENT_SCOPE,
            "scope_row_digest": PARENT_SCOPE_ROW,
        }
        or conn.execute(
            "SELECT 1 FROM workspace_d5_keyed_continuation_revocations WHERE extension_id=%s",
            (parent["extension_id"],),
        ).fetchone()
    ):
        raise AdmissionError("continuation_parent_revoked_or_unbound")
    # Audit the original 46-contact prefix, all ancestors and four holds without
    # invoking or renewing the now-stopped parent's time-limited execution grant.
    from src.workspace.d5_campaign_v19_extension import validate_proposal as prior_validate

    prior_validate(conn, parent["record"]["campaign_extension"], fresh=False)
    ancestor = conn.execute(
        "SELECT to_jsonb(t) FROM workspace_d5_capacity_revisions t WHERE extension_id=%s",
        (parent["predecessor_extension_id"],),
    ).fetchone()
    if not ancestor or core.get("capacity_ancestor") != {
        "extension_id": ancestor[0]["extension_id"],
        "authorization_digest": ancestor[0]["authorization_digest"],
        "row_digest": _digest(ancestor[0]),
    }:
        raise AdmissionError("continuation_programme_ancestor_drift")
    if extension_id in {
        AUTHENTICATION_EXTENSION_ID,
        EVALUATION_EXTENSION_ID,
        CHECKER_ROUTING_EXTENSION_ID,
        PLACEMENT_EXTENSION_ID,
        *PAIR_EXTENSIONS,
    }:
        validate_authentication_stop(conn)
    if extension_id in {
        EVALUATION_EXTENSION_ID,
        CHECKER_ROUTING_EXTENSION_ID,
        PLACEMENT_EXTENSION_ID,
        *PAIR_EXTENSIONS,
    }:
        validate_development_stop(conn)
    if extension_id in {CHECKER_ROUTING_EXTENSION_ID, PLACEMENT_EXTENSION_ID, *PAIR_EXTENSIONS}:
        validate_guided_stop(conn)
    if extension_id in {PLACEMENT_EXTENSION_ID, *PAIR_EXTENSIONS}:
        validate_checker_first_stop(conn)
    if extension_id in PAIR_EXTENSIONS:
        validate_placement_stop(conn)
    if extension_id == LAUNCH_RECOVERY_EXTENSION_ID:
        validate_unused_pair(conn)
    if extension_id in REUSED_DEVELOPMENT_EXTENSIONS:
        validate_stopped_launcher_recovery(conn)
    if extension_id == RESEARCH_REMAINDER_EXTENSION_ID:
        validate_stopped_retrieval(conn)
    prior_members = core.get("basis_members", [])
    basis = core.get("basis", {})
    if (
        _digest(prior_members) != members_digest
        or _digest(basis) != history_digest
        or _digest(core.get("retained_exceptions")) != HOLDS_DIGEST
    ):
        raise AdmissionError("continuation_historical_prefix_or_holds_drift")
    members = sorted(
        r[0]
        for r in conn.execute(
            "SELECT owner FROM workspace_evaluation_members WHERE program_id=%s", (PROGRAM_ID,)
        )
    )
    if not set(prior_members).issubset(members) or fresh and members != prior_members:
        raise AdmissionError("continuation_member_baseline_drift")
    actual = census(
        conn,
        prior_members[0],
        members=prior_members,
        job_ids=None if fresh else sorted(basis["contact_checkpoints"]),
    )
    if actual != basis:
        raise AdmissionError("continuation_historical_financial_drift")
    return dict(core)


def valid_window(
    receipt: dict[str, Any], new_window: bool, now: datetime, *, fixed_end: str = PROGRAMME_EXPIRY
) -> bool:
    try:
        start, end, programme_end = (
            datetime.fromisoformat(receipt[key])
            for key in ("approved_at", "expires_at", "programme_expires_at")
        )
        if any(value.utcoffset() != timedelta(0) for value in (start, end, programme_end)):
            return False
        predecessor_end = datetime.fromisoformat(PROGRAMME_EXPIRY)
        if new_window:
            if (
                receipt.get("programme_window_approved") is not True
                or start < predecessor_end
                or programme_end != start + timedelta(seconds=WINDOW_SECONDS)
            ):
                return False
        elif "programme_window_approved" in receipt or programme_end != datetime.fromisoformat(
            fixed_end
        ):
            return False
        return start <= now < end <= min(start + timedelta(seconds=CAMPAIGN_SECONDS), programme_end)
    except (KeyError, TypeError, ValueError, OverflowError):
        return False


def _validate_receipt(conn: Any, receipt: dict[str, Any], *, fresh: bool) -> dict[str, Any]:
    from src.workspace.d5_adapter import qualification_producer
    from src.workspace.d5_continuation_packet import producer_bindings
    from src.workspace.d5_freeze import code_bindings

    core = validate_proposal(conn, receipt.get("campaign_extension", {}), fresh=fresh)
    fixture = bool(conn.execute("SELECT 1 FROM workspace_d5_fixture_marker").fetchone())
    import os

    transport_ok = (
        not fixture
        and receipt.get("authorization_kind") == "owner"
        and receipt.get("transport_mode") == "provider"
    ) or (
        fixture
        and receipt.get("authorization_kind") == "offline_fixture"
        and receipt.get("transport_mode") == "mock"
        and os.environ.get("WORKSPACE_D5_OFFLINE") == "1"
        and os.environ.get("ANTHROPIC_API_KEY") == "local-preview-disabled"
    )
    digest = receipt.get("packet_digest")
    if (
        receipt.get("approved") is not True
        or not isinstance(receipt.get("approved_by"), str)
        or not receipt["approved_by"].strip()
        or not isinstance(receipt.get("approval_source"), str)
        or not receipt["approval_source"].strip()
        or receipt.get("campaign_revision") != REVISION
        or receipt.get("limits") != selected_limits(core["extension_id"])
        or receipt.get("programme_limits") != core["limits"]
        or receipt.get("period_limits") != PERIOD_LIMITS
        or receipt.get("capacity_amendment_approved") is not core["capacity_change"]
        or (core["extension_id"] in PAIR_EXTENSIONS and receipt.get("learn_recheck_reuse_approved") is not True)
        or receipt.get("budget_adjustment_approved") is not False
        or receipt.get("historical_uncertainty_exception_approved") is not True
        or receipt.get("code_bindings") != code_bindings()
        or receipt.get("adapter_binding") != qualification_producer()
        or receipt.get("continuation_producer") != producer_bindings()
        or receipt.get("case_order") != selected_policy(core["extension_id"])[0]
        or receipt.get("stages") != selected_stages(core["extension_id"])
        or not isinstance(digest, str)
        or len(digest) != 64
        or receipt.get("scope_id") != "d5-" + digest[:24]
        or receipt.get("members") != ["d5-continuation-" + digest[:16] + "-run"]
        or not transport_ok
        or not valid_window(
            receipt,
            core["extension_id"] == WINDOW_EXTENSION_ID,
            datetime.now(UTC),
            fixed_end=core["programme_expiry"] or PROGRAMME_EXPIRY,
        )
    ):
        raise AdmissionError("continuation_exact_external_authorization_required")
    if core["extension_id"] in PAIR_EXTENSIONS:
        bound_learn_contract(conn, receipt)
    if core["extension_id"] == LAUNCH_RECOVERY_EXTENSION_ID:
        validate_unused_pair(conn, revocation_required=True)
    if core["extension_id"] in REUSED_DEVELOPMENT_EXTENSIONS:
        bound_compare_contract(conn, receipt)
    expected = receipt.get("source_bindings", {})
    actual = {
        label: {
            r[0]: _digest(r[1])
            for r in conn.execute(
                f"SELECT {key},data FROM {table} WHERE {key}=ANY(%s)",
                (list(expected.get(label, {})),),
            )
        }
        for label, table, key in (
            ("versions", "workspace_versions", "version_id"),
            ("materials", "workspace_material", "material_id"),
        )
    }
    if not expected.get("versions") or not expected.get("materials") or actual != expected:
        raise AdmissionError("continuation_source_bindings_drift")
    return core


def record_external(
    store: Any, receipt: dict[str, Any], *, packet: dict[str, Any]
) -> dict[str, Any]:
    from src.workspace.d5_continuation_packet import receipt_matches

    if not receipt_matches(packet, receipt):
        raise AdmissionError("continuation_exact_verified_packet_required")
    extension_id = packet["campaign_extension"]["core"]["extension_id"]
    with store.pool.connection() as conn:
        conn.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", ("evaluation:" + PROGRAM_ID,)
        )
        prior = conn.execute(
            "SELECT extension_id,authorization_digest FROM workspace_d5_keyed_continuations "
            "WHERE extension_id=ANY(%s)",
            (list(EXTENSION_IDS),),
        ).fetchall()
        digest = _digest(receipt)
        # Only the exact stopped authentication parent may coexist. The
        # validation below rechecks its journal, scope and original window.
        if extension_id in {LAUNCH_RECOVERY_EXTENSION_ID, *REUSED_DEVELOPMENT_EXTENSIONS}:
            prior = [row for row in prior if row[0] == extension_id or row[0] == EXTENSION_ID]
        elif extension_id == PAIR_EXTENSION_ID:
            prior = [row for row in prior if row[0] not in {
                WINDOW_EXTENSION_ID, AUTHENTICATION_EXTENSION_ID, EVALUATION_EXTENSION_ID,
                CHECKER_ROUTING_EXTENSION_ID, PLACEMENT_EXTENSION_ID,
            }]
        elif extension_id == PLACEMENT_EXTENSION_ID:
            prior = [
                row
                for row in prior
                if row[0]
                not in {
                    WINDOW_EXTENSION_ID,
                    AUTHENTICATION_EXTENSION_ID,
                    EVALUATION_EXTENSION_ID,
                    CHECKER_ROUTING_EXTENSION_ID,
                }
            ]
        elif extension_id == CHECKER_ROUTING_EXTENSION_ID:
            prior = [
                row
                for row in prior
                if row[0]
                not in {WINDOW_EXTENSION_ID, AUTHENTICATION_EXTENSION_ID, EVALUATION_EXTENSION_ID}
            ]
        elif extension_id == EVALUATION_EXTENSION_ID:
            prior = [
                row
                for row in prior
                if row[0] not in {WINDOW_EXTENSION_ID, AUTHENTICATION_EXTENSION_ID}
            ]
        elif extension_id == AUTHENTICATION_EXTENSION_ID:
            prior = [row for row in prior if row[0] != WINDOW_EXTENSION_ID]
        if prior:
            if prior != [(extension_id, digest)]:
                raise AdmissionError("continuation_immutable_no_renewal")
            found = active(conn, PROGRAM_ID, receipt["campaign_extension"]["proposal_digest"])
            if found is None or found[0] != receipt:
                raise AdmissionError("continuation_immutable_no_renewal")
            return {"authorization_digest": digest, "duplicate": True, "provider_contacts": 0}
        core = _validate_receipt(conn, receipt, fresh=True)
        ancestor = core["capacity_ancestor"]
        conn.execute(
            "INSERT INTO workspace_d5_keyed_continuations(program_id,revision,extension_id,predecessor_extension_id,predecessor_authorization_digest,proposal_digest,authorization_digest,packet_digest,scope_id,record,expires_at,programme_expires_at) VALUES(%s,8,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                PROGRAM_ID,
                extension_id,
                ancestor["extension_id"],
                ancestor["authorization_digest"],
                receipt["campaign_extension"]["proposal_digest"],
                digest,
                receipt["packet_digest"],
                receipt["scope_id"],
                Jsonb(receipt),
                datetime.fromisoformat(receipt["expires_at"]),
                datetime.fromisoformat(receipt["programme_expires_at"]),
            ),
        )
    return {
        "authorization_digest": digest,
        "duplicate": False,
        "provider_contacts": 0,
        "limits_unchanged": not core["capacity_change"],
        "historical_holds_retained_USD": "2.275066",
    }


def _bound_scope(
    conn: Any,
    receipt: dict[str, Any],
    authorization_digest: str,
) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT packet_digest,authorization_digest,data,expires_at "
        "FROM workspace_d5_scopes WHERE scope_id=%s",
        (receipt["scope_id"],),
    ).fetchone()
    if not row:
        return None
    packet_digest, digest, data, expires_at = row
    if (
        packet_digest != receipt["packet_digest"]
        or digest != authorization_digest
        or not isinstance(data, dict)
        or data.get("program_id") != PROGRAM_ID
        or data.get("authorization_record") != receipt
        or data.get("members") != receipt["members"]
        or data.get("limits") != receipt["limits"]
        or data.get("stages") != receipt["stages"]
        or data.get("baseline") != receipt["campaign_extension"]["core"]["basis"]
        or data.get("program_amendment_proposal_digest")
        != receipt["campaign_extension"]["proposal_digest"]
        or not isinstance(data.get("cases"), dict)
        or set(data["cases"])
        != set(selected_policy(receipt["campaign_extension"]["core"]["extension_id"])[0])
        or _digest(data["cases"]) != receipt["case_bindings_digest"]
        or expires_at != datetime.fromisoformat(receipt["expires_at"])
    ):
        raise AdmissionError("continuation_registered_scope_binding_drift")
    return data


def _validate_activity(
    conn: Any,
    receipt: dict[str, Any],
    core: dict[str, Any],
    authorization_digest: str,
) -> None:
    scope = _bound_scope(conn, receipt, authorization_digest)
    expected_members = {*core["basis_members"], *(receipt["members"] if scope else ())}
    members = sorted(
        row[0]
        for row in conn.execute(
            "SELECT owner FROM workspace_evaluation_members WHERE program_id=%s", (PROGRAM_ID,)
        )
    )
    if members != sorted(expected_members):
        raise AdmissionError("continuation_active_membership_drift")

    historical = set(core["basis"]["contact_checkpoints"])
    cases = scope["cases"] if scope else {}
    (run_owner,) = receipt["members"]
    scope_id = receipt["scope_id"]
    # Include every post-baseline programme job and every row registered in
    # this scope. This catches missing reservations and foreign or historical
    # jobs attached to an approved case, even when a census join omits them.
    for (
        job_id,
        owner,
        input_digest,
        inputs,
        case_id,
        packet_digest,
        run_input,
        run_actor,
        reserve_actor,
    ) in conn.execute(
        "SELECT j.id,j.owner,j.input_digest,j.data->'sealed_input',c.case_id,"
        "c.packet_digest,c.input_digest,c.owner,r.owner "
        "FROM workspace_generation_jobs j "
        "LEFT JOIN workspace_d5_case_runs c ON c.job_id=j.id AND c.scope_id=%s "
        "LEFT JOIN workspace_spend_reservations r ON r.job_id=j.id "
        "WHERE (j.owner=ANY(%s) AND NOT(j.id=ANY(%s))) OR c.scope_id=%s",
        (scope_id, members, sorted(historical), scope_id),
    ):
        case = cases.get(case_id)
        if (
            not case
            or job_id in historical
            or owner != run_owner
            or owner != run_actor
            or owner != reserve_actor
            or case.get("owner") != owner
            or packet_digest != receipt["packet_digest"]
            or input_digest != run_input
            or input_digest != case.get("input_digest")
            or _digest(inputs) != input_digest
            or job_id != "gen-" + _digest([owner, scope_id + "-" + case_id])[:40]
        ):
            raise AdmissionError("continuation_post_baseline_activity_drift")


def revoke_external(
    store: Any,
    packet: dict[str, Any],
    authorization: dict[str, Any],
    *,
    unused_pair_only: bool = False,
) -> dict[str, Any]:
    """Withdraw the stored v20 grant, including expired or partially recorded grants."""
    approved_by = authorization.get("approved_by")
    packet_digest = packet.get("packet_digest")
    if (
        not isinstance(approved_by, str)
        or not approved_by.strip()
        or not isinstance(packet_digest, str)
        or authorization.get("packet_digest") != packet_digest
    ):
        raise AdmissionError("campaign_revocation_attribution_required")

    scope_id = "d5-" + packet_digest[:24]
    if authorization.get("scope_id") != scope_id:
        raise AdmissionError("campaign_revocation_scope_binding_required")
    extension = packet.get("campaign_extension")
    if not isinstance(extension, dict):
        raise AdmissionError("continuation_revocation_packet_binding_drift")
    core = extension.get("core")
    if (
        packet.get("revision") != REVISION
        or packet.get("program_id") != PROGRAM_ID
        or _digest({k: v for k, v in packet.items() if k != "packet_digest"}) != packet_digest
        or not isinstance(core, dict)
        or core.get("revision") != AUTHORITY_REVISION
        or core.get("program_id") != PROGRAM_ID
        or core.get("extension_id") not in EXTENSION_IDS
        or extension.get("proposal_digest") != _digest(core)
    ):
        raise AdmissionError("continuation_revocation_packet_binding_drift")

    extension_id = core["extension_id"]
    with store.pool.connection() as conn:
        # Match admission's lock order if a scope already exists. The scope
        # lock can also be acquired before phase two registers the row.
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", ("d5:" + scope_id,))
        conn.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", ("evaluation:" + PROGRAM_ID,)
        )
        if unused_pair_only:
            if extension_id != PAIR_EXTENSION_ID or scope_id != UNUSED_PAIR_GRANT["scope_id"]:
                raise AdmissionError("continuation_unused_pair_closeout_scope_mismatch")
            validate_unused_pair(conn)
        row = conn.execute(
            "SELECT program_id,record,authorization_digest,proposal_digest,packet_digest,scope_id,"
            "expires_at,programme_expires_at,predecessor_extension_id,predecessor_authorization_digest "
            "FROM workspace_d5_keyed_continuations WHERE extension_id=%s FOR UPDATE",
            (extension_id,),
        ).fetchone()
        if not row:
            raise AdmissionError("continuation_revocation_recorded_grant_required")
        (
            program,
            receipt,
            digest,
            proposal_digest,
            stored_packet,
            stored_scope,
            expiry,
            end,
            ancestor,
            ancestor_digest,
        ) = row
        try:
            if (
                program != PROGRAM_ID
                or stored_packet != packet_digest
                or stored_scope != scope_id
                or proposal_digest != extension["proposal_digest"]
                or _digest(receipt) != digest
                or receipt.get("approved") is not True
                or receipt.get("campaign_revision") != REVISION
                or receipt.get("packet_digest") != stored_packet
                or receipt.get("scope_id") != stored_scope
                or receipt.get("campaign_extension") != extension
                or datetime.fromisoformat(receipt["expires_at"]) != expiry
                or datetime.fromisoformat(receipt["programme_expires_at"]) != end
                or core["capacity_ancestor"]["extension_id"] != ancestor
                or core["capacity_ancestor"]["authorization_digest"] != ancestor_digest
            ):
                raise ValueError("recorded grant fields disagree")
            _bound_scope(conn, receipt, digest)
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise AdmissionError("continuation_revocation_recorded_grant_drift") from exc
        conn.execute(
            "INSERT INTO workspace_d5_keyed_continuation_revocations "
            "VALUES(%s,%s,clock_timestamp()) ON CONFLICT DO NOTHING",
            (
                extension_id,
                Jsonb(
                    {
                        "revoked_by": approved_by.strip(),
                        "at": datetime.now(UTC).isoformat(),
                        "scope_id": stored_scope,
                        "packet_digest": stored_packet,
                        "authorization_digest": digest,
                        "proposal_digest": proposal_digest,
                    }
                ),
            ),
        )
    return {"revoked": True, "provider_contacts": 0}


def active(
    conn: Any, program_id: str, required: str | None = None
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    if (
        program_id != PROGRAM_ID
        or not conn.execute("SELECT to_regclass('workspace_d5_keyed_continuations')").fetchone()[0]
    ):
        return None
    rows = conn.execute(
        "SELECT extension_id,record,authorization_digest,proposal_digest,packet_digest,scope_id,"
        "expires_at,programme_expires_at,predecessor_extension_id,predecessor_authorization_digest "
        "FROM workspace_d5_keyed_continuations WHERE extension_id=ANY(%s)",
        (list(EXTENSION_IDS),),
    ).fetchall()
    recorded = {row[0] for row in rows}
    ancestry = {WINDOW_EXTENSION_ID, AUTHENTICATION_EXTENSION_ID, EVALUATION_EXTENSION_ID}
    paired_ancestry = ancestry | {CHECKER_ROUTING_EXTENSION_ID, PLACEMENT_EXTENSION_ID, PAIR_EXTENSION_ID}
    if recorded == paired_ancestry | {LAUNCH_RECOVERY_EXTENSION_ID, *REUSED_DEVELOPMENT_EXTENSIONS}:
        rows = [row for row in rows if row[0] == RESEARCH_REMAINDER_EXTENSION_ID]
    elif recorded == paired_ancestry | {LAUNCH_RECOVERY_EXTENSION_ID, RESEARCH_ONLY_EXTENSION_ID}:
        rows = [row for row in rows if row[0] == RESEARCH_ONLY_EXTENSION_ID]
    elif recorded == paired_ancestry | {LAUNCH_RECOVERY_EXTENSION_ID}:
        rows = [row for row in rows if row[0] == LAUNCH_RECOVERY_EXTENSION_ID]
    elif recorded == ancestry | {CHECKER_ROUTING_EXTENSION_ID, PLACEMENT_EXTENSION_ID, PAIR_EXTENSION_ID}:
        rows = [row for row in rows if row[0] == PAIR_EXTENSION_ID]
    elif recorded == ancestry | {CHECKER_ROUTING_EXTENSION_ID, PLACEMENT_EXTENSION_ID}:
        rows = [row for row in rows if row[0] == PLACEMENT_EXTENSION_ID]
    elif recorded == ancestry | {CHECKER_ROUTING_EXTENSION_ID}:
        rows = [row for row in rows if row[0] == CHECKER_ROUTING_EXTENSION_ID]
    elif recorded == ancestry:
        rows = [row for row in rows if row[0] == EVALUATION_EXTENSION_ID]
    elif recorded == {WINDOW_EXTENSION_ID, AUTHENTICATION_EXTENSION_ID}:
        rows = [row for row in rows if row[0] == AUTHENTICATION_EXTENSION_ID]
    if len(rows) > 1:
        raise AdmissionError("continuation_multiple_authorities")
    if not rows:
        return None
    (
        extension_id,
        receipt,
        digest,
        pdigest,
        packet,
        scope,
        expiry,
        end,
        ancestor_id,
        ancestor_digest,
    ) = rows[0]
    if required is not None and required != pdigest:
        return None
    core = _validate_receipt(conn, receipt, fresh=False)
    if (
        _digest(receipt) != digest
        or receipt["campaign_extension"]["proposal_digest"] != pdigest
        or receipt["packet_digest"] != packet
        or receipt["scope_id"] != scope
        or datetime.fromisoformat(receipt["expires_at"]) != expiry
        or core["extension_id"] != extension_id
        or datetime.fromisoformat(receipt["programme_expires_at"]) != end
        or ancestor_id != core["capacity_ancestor"]["extension_id"]
        or ancestor_digest != core["capacity_ancestor"]["authorization_digest"]
        or conn.execute(
            "SELECT 1 FROM workspace_d5_keyed_continuation_revocations WHERE extension_id=%s",
            (extension_id,),
        ).fetchone()
    ):
        raise AdmissionError("continuation_revoked_or_receipt_corrupt")
    _validate_activity(conn, receipt, core, digest)
    return receipt, core


def guard_exception(
    conn: Any,
    policy: dict[str, Any],
    found: tuple[dict[str, Any], dict[str, Any]],
    current_job: str | None,
) -> dict[str, Any]:
    from src.workspace.d5_campaign_v19_extension import guard_exception as inherited_guard

    return inherited_guard(conn, policy, found, current_job)
