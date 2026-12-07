"""Verify copied upstream bytes against the local manifest, without network access.

This checks local consistency, not the authenticity of the manifest or correctness
of the extracted program. UPSTREAM.json records the deliberately bounded scope.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import sys


UPSTREAM_COMMIT = "227cc93f06d0f02eb00f4651c9168592a1141ff6"
ROOT = Path(__file__).resolve().parents[1]


def verify(root: Path) -> int:
    root = root.resolve()
    manifest = json.loads((root / "UPSTREAM.json").read_text(encoding="utf-8"))
    if manifest.get("schema_version") != 1 or manifest.get("commit") != UPSTREAM_COMMIT:
        raise ValueError("unexpected manifest schema or upstream commit")
    entries = manifest.get("files")
    if not isinstance(entries, list) or not entries:
        raise ValueError("manifest must contain copied files")

    destinations: set[str] = set()
    for entry in entries:
        if entry.get("commit") != UPSTREAM_COMMIT or entry.get("modified") is not False:
            raise ValueError("copied-file provenance differs from the frozen upstream")
        for field in ("source_path", "destination"):
            value = entry.get(field)
            if not isinstance(value, str) or not value:
                raise ValueError(f"missing {field}")
            path = PurePosixPath(value)
            if path.is_absolute() or ".." in path.parts or "\\" in value or ":" in value:
                raise ValueError(f"invalid relative {field}: {value}")
        destination = entry["destination"]
        if destination in destinations:
            raise ValueError(f"duplicate destination: {destination}")
        destinations.add(destination)
        expected = entry.get("sha256")
        if not isinstance(expected, str) or re.fullmatch(r"[0-9a-f]{64}", expected) is None:
            raise ValueError(f"invalid SHA-256 for {destination}")
        target = (root / destination).resolve()
        if not target.is_relative_to(root) or not target.is_file():
            raise ValueError(f"missing or escaped copied file: {destination}")
        actual = hashlib.sha256(target.read_bytes()).hexdigest()
        if actual != expected:
            raise ValueError(f"SHA-256 mismatch: {destination}")

    required = {"LICENSE", "src/veritrail/__init__.py"}
    required.update(f"src/veritrail/acceptance_{name}.py" for name in ("plan", "evaluation", "reporting"))
    if not required.issubset(destinations):
        raise ValueError("manifest omits a required extraction root or license")
    for subtree in ("src/veritrail", "tests/upstream"):
        for target in (root / subtree).rglob("*"):
            if not target.is_file() or "__pycache__" in target.parts:
                continue
            relative = target.relative_to(root).as_posix()
            if relative not in destinations:
                raise ValueError(f"unlisted file in copied upstream tree: {relative}")
    return len(entries)


def main() -> int:
    try:
        count = verify(ROOT)
    except (OSError, ValueError, TypeError, KeyError) as error:
        print(f"Upstream verification failed: {error}", file=sys.stderr)
        return 1
    print(f"Verified {count} unchanged upstream files from {UPSTREAM_COMMIT} (local manifest).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
