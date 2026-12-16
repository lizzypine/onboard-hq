"""Create private, credential-redacted artifacts without overwriting evidence."""

import json
import os
from pathlib import Path
from typing import Any

from app.telemetry_scrubbing import CredentialRedactor


class ArtifactStore:
    def __init__(self, path: Path, redactor: CredentialRedactor) -> None:
        self.path = path
        self.redactor = redactor
        path.mkdir(mode=0o700, parents=True, exist_ok=False)

    def write_json(self, name: str, value: Any) -> None:
        self.write_text(
            name,
            json.dumps(self.redactor.sanitize(value), indent=2, ensure_ascii=False)
            + "\n",
        )

    def write_text(self, name: str, value: str) -> None:
        relative = Path(name)
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("Artifact paths must remain within the experiment.")
        target = self.path / relative
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w") as handle:
            handle.write(self.redactor.text(value))


def checksum(text: str) -> str:
    import hashlib

    return hashlib.sha256(text.encode()).hexdigest()
