"""Select the private D5 operator credential without modifying the ambient environment."""

from __future__ import annotations

import os
import re
import stat
from pathlib import Path

from src.workspace.admission import AdmissionError


def credential_path() -> Path:
    return Path.home() / "Machine-Learning-Projects/arxiv-workspaces/workspace-d5-v20-window/.env"


def qualification_environment(path: Path | None = None) -> dict[str, str]:
    try:
        fd = os.open(path or credential_path(), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "r", encoding="utf-8") as stream:
            identity = os.fstat(stream.fileno())
            if (
                not stat.S_ISREG(identity.st_mode)
                or stat.S_IMODE(identity.st_mode) != 0o600
                or identity.st_uid != os.getuid()
            ):
                raise AdmissionError("d5_private_credential_file_required")
            contents = stream.read(8193)
    except (OSError, UnicodeError):
        raise AdmissionError("d5_private_credential_file_required") from None
    if len(contents) > 8192:
        raise AdmissionError("d5_invalid_credential_assignment")
    assignments = [
        match.group(1).strip()
        for row in contents.splitlines()
        if (match := re.fullmatch(r"\s*(?:export\s+)?ANTHROPIC_API_KEY\s*=(.*)", row))
    ]
    if len(assignments) != 1:
        raise AdmissionError("d5_single_credential_assignment_required")
    raw = assignments[0]
    if len(raw) >= 2 and raw[0] in {"'", '"'} and raw[0] == raw[-1]:
        raw = raw[1:-1]
    if not raw or raw == "local-preview-disabled" or not re.fullmatch(r"[A-Za-z0-9_-]+", raw):
        raise AdmissionError("d5_invalid_credential_assignment")
    # The caller gives this mapping only to the authorized child process.
    env = dict(os.environ)
    env.update(ANTHROPIC_API_KEY=raw, PYTHONDONTWRITEBYTECODE="1")
    env.pop("WORKSPACE_D5_OFFLINE", None)
    env.pop("ANTHROPIC_LOG", None)
    return env
