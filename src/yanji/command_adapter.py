"""Run the external checking tools selected and saved by the operator.

The host trusts these tools and runs them separately from the submitted code.
This does not sandbox either program. Each reported fact needs a validity flag;
the tool's own pass/fail claim does not decide acceptance.
"""
from __future__ import annotations

import copy
import hashlib
from pathlib import Path, PurePosixPath, PureWindowsPath

from veritrail.canonical import sha256_json
from veritrail.errors import VeriTrailError

from . import artifacts, exchange, processes
from .agents import verify_command_input
from .contract import validate_command_shape


def _hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _overlap(left: Path, right: Path) -> bool:
    return artifacts.paths_overlap(left, right)


def freeze(spec: dict, destination: Path) -> dict:
    validate_command_shape(spec)
    argv = processes.validate_argv(spec["argv"])
    processes.validate_timeout(spec["timeout_seconds"])
    source = Path(spec["pack"])
    if not source.is_absolute():
        raise ValueError("operator pack must be an absolute directory")
    source = artifacts.checked_path(source)
    destination = artifacts.checked_path(destination, exists=False)
    if _overlap(source, destination):
        raise ValueError("pack source and snapshot destination must be separate trees")
    if not any("{pack}" in argument for argument in argv):
        raise ValueError("observer argv must reference the frozen pack with {pack}; original pack paths are not execution inputs")
    for argument in argv:
        if "{pack}" not in argument and Path(argument).is_absolute():
            reference = artifacts.checked_path(Path(argument), exists=False)
            if reference == source or source in reference.parents:
                raise ValueError("replace original pack paths in argv with {pack} so the frozen copy is executed")
    if any(token in argv[0] for token in ("{candidate}", "{output}", "{request}", "{response}")):
        raise ValueError("observer executable cannot be selected by candidate or run output")
    destination.mkdir(parents=True, exist_ok=False)
    pack = artifacts.snapshot_tree(source, destination / "pack")
    python = processes.base_python()
    selected = processes.expand_argv([argv[0]], {"python": python, "pack": pack["root"]})[0]
    executable = processes.resolve_executable(selected)
    frozen = {"kind": "command", "spec": copy.deepcopy(spec), "pack": pack,
              "executable": {"path": executable, "sha256": _hash(Path(executable))},
              "python": {"path": python, "sha256": _hash(Path(python))}}
    frozen["sha256"] = sha256_json(frozen)
    processes.write_json(destination / "frozen.json", frozen)
    return frozen


def verify(frozen: dict) -> bool:
    """Check that the saved tool selection and the tool files still match."""
    try:
        if set(frozen) != {"kind", "spec", "pack", "executable", "python", "sha256"}:
            return False
        if frozen["kind"] != "command" or sha256_json({key: value for key, value in frozen.items()
                                                       if key != "sha256"}) != frozen["sha256"]:
            return False
        if artifacts.verify_snapshot(frozen["pack"]) is False:
            return False
        for field in ("executable", "python"):
            entry = frozen[field]
            path = Path(entry["path"])
            if not path.is_absolute() or path.is_symlink() or not path.is_file() \
                    or getattr(path.lstat(), "st_file_attributes", 0) & 0x400 \
                    or _hash(path) != entry["sha256"]:
                return False
        expected = processes.expand_argv([frozen["spec"]["argv"][0]],
                                         {"python": frozen["python"]["path"],
                                          "pack": frozen["pack"]["root"]})[0]
        return processes.resolve_executable(expected) == frozen["executable"]["path"]
    except (KeyError, OSError, ValueError, TypeError):
        return False


def _raw_evidence(value: object, output: Path) -> list[dict]:
    if not isinstance(value, list):
        raise ValueError("raw_evidence must be a list of relative file paths")
    result = []
    for name in value:
        if not isinstance(name, str) or not name or "\\" in name or "\x00" in name \
                or PurePosixPath(name).is_absolute() or PureWindowsPath(name).drive \
                or any(part in ("", ".", "..") for part in name.split("/")):
            raise ValueError("raw evidence must remain within the observation output")
        path = output.joinpath(*name.split("/"))
        for segment in (path, *path.parents):
            if segment == output:
                break
            if segment.is_symlink() or getattr(segment.lstat(), "st_file_attributes", 0) & 0x400:
                raise ValueError("raw evidence cannot traverse symlinks or reparse points")
        if not path.is_file() or output not in path.resolve(strict=True).parents:
            raise ValueError("raw evidence is not a retained output file")
        result.append({"path": name, "sha256": _hash(path), "bytes": path.stat().st_size})
    return result


def _check_request(message, request, version, check_id):
    exchange.validate(message, event="check_request")
    expected = {"check_id": check_id, "tools_sha256": request["tools_sha256"], "created_at": request["created_at"]}
    if (message["task_id"] != request["task_id"] or message["run_id"] != request["attempt_id"]
            or message["contract_sha256"] != request["contract_sha256"]
            or message["version"] != request["candidate_sha256"] or message["version"] != version
            or message["data"] != expected or message["missing"]):
        raise ValueError("The checker request does not match this run")


def _check_files(response, files):
    """Compare claimed evidence with the files the host actually retained."""
    paths = response["data"]["raw_evidence"]
    for path in paths:
        if path not in files or path in {"request.json", "response.json"} or path.startswith("process/"):
            raise ValueError("Expected a checker output file: " + path)
    for item in response["evidence"]:
        if files[item["path"]] != item["sha256"]:
            raise ValueError("Evidence digest differs: " + item["path"])


def observe(frozen: dict, candidate: Path, request: dict, output: Path, *, message=None) -> dict:
    candidate = artifacts.checked_path(candidate)
    output = artifacts.checked_path(output, exists=False)
    if _overlap(candidate, output):
        raise ValueError("candidate and observation output must be separate trees")
    output.mkdir(parents=True, exist_ok=False)
    output = artifacts.checked_path(output)
    result = {"facts": {}, "fact_validity": {}, "execution_complete": False,
              "process": None, "raw_evidence": []}
    try:
        if not verify(frozen):
            raise ValueError("frozen observer selection, pack or executable changed")
        pack = artifacts.checked_path(Path(frozen["pack"]["root"]))
        source_pack = artifacts.checked_path(Path(frozen["spec"]["pack"]), exists=False)
        if _overlap(candidate, pack) or _overlap(candidate, source_pack):
            raise ValueError("operator verifier pack and candidate must be separate trees")
        if _overlap(output, pack):
            raise ValueError("observer pack and output must be separate trees")
        # Reject linked candidate contents even when observe is used without TaskStore.
        version = artifacts.tree_identity(candidate)["sha256"]
        validate_command_shape(frozen["spec"])
        if "protocol" in frozen["spec"]:
            _check_request(message, request, version, output.name)
        elif message is not None:
            raise ValueError("The selected checker did not opt in to messages")
        command_input = message if message is not None else request
        request_path, response_path = output / "request.json", output / "response.json"
        processes.write_json(request_path, command_input)
        command = processes.expand_argv(frozen["spec"]["argv"], {
            "python": frozen["python"]["path"], "pack": str(pack), "candidate": str(candidate),
            "output": str(output), "request": str(request_path), "response": str(response_path)})
        command[0] = frozen["executable"]["path"]
        process = processes.run(command, output, command_input, frozen["spec"]["timeout_seconds"],
                                output / "process")
        result["process"] = process
        if not verify(frozen):
            raise ValueError("observer authority changed during execution")
        files = artifacts.tree_identity(output)["files"]  # Reject any symlink in retained raw output.
        if process["status"] != "COMPLETED":
            raise ValueError("observer execution " + process["status"])
        response = processes.read_json_object(response_path)
        if message is not None:
            verify_command_input(output, message)
            if artifacts.tree_identity(candidate)["sha256"] != version:
                raise ValueError("The checked files changed during execution")
            exchange.validate(response, event="observation", parent=message)
            _check_files(response, files)
            response = response["data"]
        facts, validity = response.get("facts"), response.get("fact_validity")
        if not isinstance(facts, dict) or not isinstance(validity, dict) \
                or type(response.get("execution_complete")) is not bool:
            raise ValueError("observation requires facts, fact_validity and Boolean execution_complete")
        raw = _raw_evidence(response.get("raw_evidence", []), output)
        # Only an explicit True allows a fact to be used, regardless of its type.
        declared_validity = {name: validity.get(name) is True for name in facts}
        result.update(facts=facts, fact_validity=declared_validity, raw_evidence=raw,
                      execution_complete=response["execution_complete"] and all(declared_validity.values()))
        if any(type(value) is not bool for value in validity.values()) or set(validity) - set(facts):
            result["execution_complete"] = False
            result["error"] = "invalid fact_validity entry"
    except (OSError, ValueError, TypeError, KeyError, RecursionError, VeriTrailError) as exc:
        result.update(facts={}, fact_validity={}, execution_complete=False, error=str(exc))
    processes.write_json(output / "observation.json", result)
    return result
